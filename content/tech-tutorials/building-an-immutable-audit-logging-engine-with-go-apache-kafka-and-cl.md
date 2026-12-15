---
title: Building an Immutable Audit Logging Engine with Go, Apache Kafka, and ClickHouse
description: A step-by-step developer guide to designing, streaming, and querying
  immutable audit logs using Go, Kafka message buffers, and ClickHouse column-store
  database.
category: tech-tutorials
date: '2026-12-15'
tags:
- Go
- Kafka
- ClickHouse
- Backend Engineering
- System Design
---

# Building an Immutable Audit Logging Engine with Go, Apache Kafka, and ClickHouse

Audit logging is a critical security and compliance requirement for modern SaaS platforms. Unlike application operational logs, audit logs record user actions (e.g., "User A changed organization billing details at timestamp T") and require **immutability**, **zero data loss**, **high write throughput**, and **fast analytical query capabilities** over billions of records.

In this guide, you will learn how to design and implement a production-grade audit logging pipeline using **Go**, **Apache Kafka** (as a resilient buffer), and **ClickHouse** (an ultra-fast columnar analytical database).

---

## System Architecture Overview

The pipeline decouples application services from log storage to prevent audit tracking from blocking user requests:

```
[ Application Services ] 
        │ (Async HTTP / gRPC)
        ▼
[ Go Ingestion Service ] 
        │ (Publish Audit Events)
        ▼
[ Apache Kafka Topic: audit-events ]
        │ (Consume Consumer Group)
        ▼
[ Go Worker / Consumer ] 
        │ (Batch Insert - 10k rows or 5s buffer)
        ▼
[ ClickHouse Columnar Store ]
```

### Key Principles
1. **Asynchronous Publishing**: Application endpoints push events to Kafka without blocking response times.
2. **Batch Ingestion**: ClickHouse performs best with large batch inserts (5,000–100,000 records per batch) rather than single-row writes.
3. **Columnar Efficiency**: ClickHouse compresses structured log data by up to 90%, reducing storage costs drastically compared to traditional relational databases or Elasticsearch.

---

## Prerequisites

- **Go** 1.21+ installed
- **Docker** and **Docker Compose**
- Basic knowledge of SQL and Go concurrency primitives

---

## Step 1: Environment Setup with Docker Compose

Create a `docker-compose.yml` file to run Kafka, Zookeeper, and ClickHouse locally:

```yaml
version: '3.8'
services:
  zookeeper:
    image: bitnami/zookeeper:3.9
    ports:
      - "2181:2181"
    environment:
      - ALLOW_ANONYMOUS_LOGIN=yes

  kafka:
    image: bitnami/kafka:3.6
    ports:
      - "9092:9092"
    environment:
      - KAFKA_CFG_ZOOKEEPER_CONNECT=zookeeper:2181
      - KAFKA_CFG_LISTENERS=PLAINTEXT://0.0.0.0:9092
      - KAFKA_CFG_ADVERTISED_LISTENERS=PLAINTEXT://127.0.0.1:9092
      - ALLOW_PLAINTEXT_LISTENER=yes
    depends_on:
      - zookeeper

  clickhouse:
    image: clickhouse/clickhouse-server:23.11
    ports:
      - "8123:8123" # HTTP interface
      - "9000:9000" # Native interface
    ulimits:
      nofile:
        soft: 262144
        hard: 262144
```

Run `docker-compose up -d` to spin up the infrastructure.

---

## Step 2: Define the ClickHouse Schema

Connect to ClickHouse using `curl` or the `clickhouse-client` CLI and execute the DDL to create the database and log table.

```sql
CREATE DATABASE IF NOT EXISTS audit_logs;

CREATE TABLE IF NOT EXISTS audit_logs.events
(
    event_id UUID DEFAULT generateUUIDv4(),
    tenant_id UUID,
    actor_id UUID,
    actor_type Enum8('user' = 1, 'system' = 2, 'api_key' = 3),
    action LowCardinality(String),
    resource_type LowCardinality(String),
    resource_id String,
    ip_address String,
    user_agent String,
    metadata String, -- JSON string containing contextual payload
    timestamp DateTime64(3, 'UTC') DEFAULT now64()
)
ENGINE = MergeTree()
PARTITION BY toYYYYMM(timestamp)
ORDER BY (tenant_id, action, timestamp)
TTL timestamp + INTERVAL 2 YEAR;
```

### Why these choices?
- **`MergeTree` Engine**: ClickHouse's foundational engine, supporting high insert rates and background data merging.
- **`LowCardinality(String)`**: Replaces string dictionaries with integer keys under the hood, significantly accelerating filter speeds for values with low unique counts (e.g., action types like `user.login`, `document.delete`).
- **`ORDER BY (tenant_id, action, timestamp)`**: Primary key ordering optimizes queries filtering by tenant and action type.
- **`TTL`**: Automatically purges log data after 2 years for compliance retention compliance.

---

## Step 3: Define the Event Contract in Go

Create a project structure:
```text
├── main.go
├── go.mod
└── models/audit.go
```

In `models/audit.go`, define the event struct:

```go
package models

import (
	"time"
)

type AuditEvent struct {
	EventID      string    `json:"event_id"`
	TenantID     string    `json:"tenant_id"`
	ActorID      string    `json:"actor_id"`
	ActorType    string    `json:"actor_type"` // "user", "system", "api_key"
	Action       string    `json:"action"`     // e.g., "organization.update"
	ResourceType string    `json:"resource_type"`
	ResourceID   string    `json:"resource_id"`
	IPAddress    string    `json:"ip_address"`
	UserAgent    string    `json:"user_agent"`
	Metadata     string    `json:"metadata"`   // JSON stringified context
	Timestamp    time.Time `json:"timestamp"`
}
```

---

## Step 4: Implement the Kafka Consumer & Batch Writer

Now write `main.go` using `github.com/segmentio/kafka-go` and `github.com/ClickHouse/clickhouse-go/v2`.

Initialize dependencies:
```bash
go mod init audit-engine
go get github.com/segmentio/kafka-go
go get github.com/ClickHouse/clickhouse-go/v2
```

`main.go` implementation:

```go
package main

import (
	"context"
	"database/sql"
	"encoding/json"
	"fmt"
	"log"
	"os"
	"os/signal"
	"syscall"
	"time"

	"audit-engine/models"
	_ "github.com/ClickHouse/clickhouse-go/v2"
	"github.com/segmentio/kafka-go"
)

const (
	batchSize    = 5000
	flushTimeout = 3 * time.Second
)

func main() {
	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancel()

	// Initialize ClickHouse Connection
	chConn, err := sql.Open("clickhouse", "clickhouse://127.0.0.1:9000?database=audit_logs&dial_timeout=10s")
	if err != nil {
		log.Fatalf("Failed to connect to ClickHouse: %v", err)
	}
	defer chConn.Close()

	// Initialize Kafka Reader
	r := kafka.NewReader(kafka.ReaderConfig{
		Brokers:  []string{"localhost:9092"},
		Topic:    "audit-events",
		GroupID:  "audit-ch-ingestor",
		MinBytes: 10KB,
		MaxBytes: 10MB,
	})
	defer r.Close()

	log.Println("Audit Pipeline initialized. Starting consumer loop...")

	buffer := make([]models.AuditEvent, 0, batchSize)
	ticker := time.NewTicker(flushTimeout)
	defer ticker.Stop()

	for {
		select {
		case <-ctx.Done():
			if len(buffer) > 0 {
				flushBatch(chConn, buffer)
			}
			log.Println("Shutting down cleanly.")
			return

		case <-ticker.C:
			if len(buffer) > 0 {
				err := flushBatch(chConn, buffer)
				if err == nil {
					buffer = buffer[:0]
				}
			}

		default:
			// Fetch message with timeout context
			fetchCtx, fetchCancel := context.WithTimeout(ctx, 500*time.Millisecond)
			msg, err := r.FetchMessage(fetchCtx)
			fetchCancel()

			if err != nil {
				continue
			}

			var event models.AuditEvent
			if err := json.Unmarshal(msg.Value, &event); err != nil {
				log.Printf("Malformed message skipped: %v", err)
				continue
			}

			buffer = append(buffer, event)

			// Commit Kafka offset and flush if batch size threshold is met
			if len(buffer) >= batchSize {
				err := flushBatch(chConn, buffer)
				if err == nil {
					r.CommitMessages(ctx, msg)
					buffer = buffer[:0]
				}
			}
		}
	}
}

func flushBatch(db *sql.DB, events []models.AuditEvent) error {
	txn, err := db.Begin()
	if err != nil {
		log.Printf("Failed to begin ClickHouse transaction: %v", err)
		return err
	}

	stmt, err := txn.Prepare(`
		INSERT INTO audit_logs.events (
			event_id, tenant_id, actor_id, actor_type, action, 
			resource_type, resource_id, ip_address, user_agent, metadata, timestamp
		) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
	`)
	if err != nil {
		log.Printf("Failed to prepare statement: %v", err)
		return err
	}
	defer stmt.Close()

	for _, e := range events {
		_, err := stmt.Exec(
			e.EventID, e.TenantID, e.ActorID, e.ActorType, e.Action,
			e.ResourceType, e.ResourceID, e.IPAddress, e.UserAgent, e.Metadata, e.Timestamp,
		)
		if err != nil {
			log.Printf("Failed to append to batch statement: %v", err)
			txn.Rollback()
			return err
		}
	}

	if err := txn.Commit(); err != nil {
		log.Printf("Failed to commit batch to ClickHouse: %v", err)
		return err
	}

	log.Printf("Successfully flushed %d audit events to ClickHouse.", len(events))
	return nil
}
```

---

## Step 5: Querying Audit Trail Data Efficiently

ClickHouse allows executing analytical SQL queries across hundreds of millions of events in milliseconds.

### Example 1: Aggregate activity count per action for a tenant
```sql
SELECT 
    action,
    count() AS total_events
FROM audit_logs.events
WHERE tenant_id = 'a3b8c910-1111-2222-3333-444455556666'
  AND timestamp >= now() - INTERVAL 30 DAY
GROUP BY action
ORDER BY total_events DESC;
```

### Example 2: Extract nested JSON attributes using `JSONExtractString`
```sql
SELECT 
    timestamp, 
    actor_id, 
    JSONExtractString(metadata, 'reason') AS change_reason
FROM audit_logs.events
WHERE action = 'user.permission_change'
  AND JSONExtractString(metadata, 'severity') = 'CRITICAL'
ORDER BY timestamp DESC
LIMIT 100;
```

---

## Storage Engine Comparison for Audit Logs

| Criteria | PostgreSQL | Elasticsearch | ClickHouse |
| :--- | :--- | :--- | :--- |
| **Storage Efficiency** | Low (Heavy index overhead) | Moderate (Inverted index growth) | **High** (Columnar compression, up to 10x smaller) |
| **Ingestion Speed** | Moderate (~5k rows/sec) | Moderate (~20k rows/sec) | **Extreme** (100k+ rows/sec per node) |
| **Full-Text Search** | Basic | **Best** | Good (with Token BF indexes) |
| **Analytical Queries**| Slow at scale | Medium | **Lightning Fast** |
| **Immutability** | Requires triggers / append-only | Native append | Native append (MergeTree) |

---

## Frequently Asked Questions

### 1. How do you prevent log tampering in ClickHouse?
To guarantee true immutability:
- Restrict database user privileges to `INSERT` and `SELECT` only (disable `ALTER TABLE`, `DELETE`, and `DROP`).
- Implement a cryptographic hashing mechanism (e.g., HMAC-SHA256 of the previous event hash + current event data) to chain events together sequentially.

### 2. What happens if ClickHouse goes down temporarily?
Kafka acts as a persistent message buffer. If ClickHouse becomes unavailable, the Go consumer service will repeatedly retry writing batches without losing events. Kafka will retain uncommitted messages according to your topic's retention policy (e.g., 7 days).

### 3. Why shouldn't we insert rows into ClickHouse individually?
ClickHouse creates internal data parts for every insert block. Inserting single rows creates millions of tiny files, leading to heavy I/O overhead and `Too many parts` errors. Always batch writes using size thresholds (e.g., 5,000 to 50,000 rows) or time thresholds (e.g., every 3 to 5 seconds).
