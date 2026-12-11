---
title: Building an Event-Driven Architecture with Go and NATS JetStream
description: Learn how to build a scalable, resilient event-driven architecture using
  Go and NATS JetStream, complete with stream creation, durable consumers, and dead-letter
  handling.
category: tech-tutorials
date: '2026-12-11'
tags:
- Go
- NATS JetStream
- Event-Driven Architecture
- Microservices
- Distributed Systems
---

# Building an Event-Driven Architecture with Go and NATS JetStream

Event-driven architectures (EDA) enable microservices to remain decoupled, scalable, and resilient against unexpected traffic surges. While platforms like Apache Kafka and RabbitMQ are popular choices, **NATS JetStream** has emerged as a lightweight, high-performance streaming layer embedded directly into the core NATS engine.

In this practical guide, you will learn how to set up a local NATS JetStream cluster, configure streams and subjects, write a production-ready publisher in Go, and build a durable consumer with automatic retries and dead-letter queue (DLQ) capabilities.

---

## Why NATS JetStream?

Unlike traditional message brokers that require complex orchestration, NATS JetStream provides:

- **Zero External Dependencies**: Single binary server deployment under 20MB.
- **Low Latency & High Throughput**: Native support for in-memory and file-based persistence.
- **Flexible Delivery Semantics**: Supports pub/sub, request-reply, work queues, and key-value storage out of the box.
- **Simplified Stream Topology**: Stream deduplication, retention policies, and subject wildcards natively built-in.

---

## System Architecture Overview

Here is the architecture of the event pipeline we will build:

```
[ Producer Service (Go) ] 
       │
       ▼ Publish: order.created
[ NATS JetStream Engine ] ──── (Stream: ORDERS_STREAM)
       │
       ├───────────────► [ Payment Service (Durable Consumer) ]
       │
       └───────────────► [ Inventory Service (Durable Consumer) ]
```

---

## Step 1: Spin Up NATS JetStream with Docker

To begin, run a local NATS server with JetStream enabled using Docker:

```bash
docker run -d \
  --name nats-jetstream \
  -p 4222:4222 \
  -p 8222:8222 \
  nats:latest -js -m 8222
```

Verify that NATS is running by querying the monitoring endpoint:

```bash
curl http://localhost:8222/varz
```

--- 

## Step 2: Initialize the Go Project and NATS Client

Create a new Go module and install the official NATS Go library:

```bash
mkdir nats-eda-go && cd nats-eda-go
go mod init nats-eda-go
go get github.com/nats-io/nats.go
```

Create a shared package `config/nats.go` to establish a thread-safe connection to NATS JetStream context:

```go
package config

import (
	"fmt"
	"log"
	"time"

	"github.com/nats-io/nats.go"
)

func ConnectJetStream(url string) (nats.JetStreamContext, *nats.Conn, error) {
	nc, err := nats.Connect(url, nats.Timeout(5*time.Second))
	if err != nil {
		return nil, nil, fmt.Errorf("failed to connect to NATS: %w", err)
	}

	js, err := nc.JetStream()
	if err != nil {
		nc.Close()
		return nil, nil, fmt.Errorf("failed to initialize JetStream context: %w", err)
	}

	log.Println("Successfully connected to NATS JetStream")
	return js, nc, nil
}
```

---

## Step 3: Define Stream Topologies Programmatically

Streams capture and store messages published to specific subject patterns. We will configure a stream named `ORDERS` that listens to subjects matching `orders.*`.

Create `setup/stream.go`:

```go
package main

import (
	"log"
	"nats-eda-go/config"

	"github.com/nats-io/nats.go"
)

func main() {
	js, nc, err := config.ConnectJetStream(nats.DefaultURL)
	if err != nil {
		log.Fatalf("Connection error: %v", err)
	}
	defer nc.Close()

	cfg := &nats.StreamConfig{
		Name:     "ORDERS",
		Subjects: []string{"orders.*"},
		Storage:  nats.FileStorage,
		MaxAge:   24 * 7 * 3600 * 1e9, // Retain events for 7 days
		Replicas: 1,
	}

	_, err = js.AddStream(cfg)
	if err != nil {
		log.Fatalf("Failed to create stream: %v", err)
	}

	log.Println("Stream 'ORDERS' created or updated successfully.")
}
```

Run the setup script:

```bash
go run setup/stream.go
```

---

## Step 4: Write the Event Publisher

Create `publisher/main.go` to simulate an order creation service. The publisher uses message IDs to achieve **idempotent message deduplication** automatically supported by JetStream.

```go
package main

import (
	"encoding/json"
	"fmt"
	"log"
	"nats-eda-go/config"
	"time"

	"github.com/nats-io/nats.go"
)

type OrderCreatedEvent struct {
	OrderID   string    `json:"order_id"`
	CustomerID string    `json:"customer_id"`
	Amount    float64   `json:"amount"`
	CreatedAt time.Time `json:"created_at"`
}

func main() {
	js, nc, err := config.ConnectJetStream(nats.DefaultURL)
	if err != nil {
		log.Fatalf("Connection error: %v", err)
	}
	defer nc.Close()

	order := OrderCreatedEvent{
		OrderID:    "ord_102938",
		CustomerID: "cust_5541",
		Amount:     149.99,
		CreatedAt:  time.Now(),
	}

	payload, err := json.Marshal(order)
	if err != nil {
		log.Fatalf("JSON marshal failed: %v", err)
	}

	subject := "orders.created"
	// Use MsgId to prevent duplicate event writes during network retries
	pubAck, err := js.Publish(subject, payload, nats.MsgId(order.OrderID))
	if err != nil {
		log.Fatalf("Failed to publish event: %v", err)
	}

	fmt.Printf("Published event to %s | Stream: %s | Sequence: %d\n",
		subject, pubAck.Stream, pubAck.Sequence)
}
```

---

## Step 5: Implement a Resilient Durable Consumer

Durable consumers track message acknowledgments and pull sequence progress on the NATS broker, ensuring no events are lost if the consumer service restarts.

Create `consumer/main.go`:

```go
package main

import (
	"context"
	"encoding/json"
	"log"
	"nats-eda-go/config"
	"time"

	"github.com/nats-io/nats.go"
)

type OrderCreatedEvent struct {
	OrderID   string    `json:"order_id"`
	CustomerID string    `json:"customer_id"`
	Amount    float64   `json:"amount"`
	CreatedAt time.Time `json:"created_at"`
}

func main() {
	js, nc, err := config.ConnectJetStream(nats.DefaultURL)
	if err != nil {
		log.Fatalf("Connection error: %v", err)
	}
	defer nc.Close()

	// Create Pull Subscription with Durable Name
	sub, err := js.PullSubscribe("orders.created", "payment-processor-group",
		nats.Durable("payment-processor-group"),
		nats.ManualAck(),
	)
	if err != nil {
		log.Fatalf("Subscription failed: %v", err)
	}

	log.Println("Consumer listening for 'orders.created' events...")

	for {
		ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
		msgs, err := sub.Fetch(5, nats.Context(ctx))
		cancel()

		if err != nil {
			if err == context.DeadlineExceeded {
				continue // Timeout waiting for new messages, loop back
			}
			log.Printf("Fetch error: %v", err)
			time.Sleep(2 * time.Second)
			continue
		}

		for _, msg := range msgs {
			processMessage(js, msg)
		}
	}
}

func processMessage(js nats.JetStreamContext, msg *nats.Msg) {
	var event OrderCreatedEvent
	if err := json.Unmarshal(msg.Data, &event); err != nil {
		log.Printf("Malformed payload: %v. Sending to DLQ.", err)
		// Publish to DLQ subject and terminate delivery
		js.Publish("orders.dlq", msg.Data)
		msg.Term()
		return
	}

	meta, err := msg.Metadata()
	if err != nil {
		log.Printf("Metadata error: %v", err)
		msg.Nak()
		return
	}

	log.Printf("Processing Order: %s | Delivery Attempt: %d", event.OrderID, meta.NumDelivered)

	// Simulate processing logic
	if meta.NumDelivered > 3 {
		log.Printf("Max retries exceeded for Order %s. Terminating.", event.OrderID)
		js.Publish("orders.dlq", msg.Data)
		msg.Term()
		return
	}

	// Successfully processed
	if err := msg.Ack(); err != nil {
		log.Printf("Failed to ACK message: %v", err)
	}
}
```

---

## Comparison: NATS JetStream vs. Kafka vs. RabbitMQ

| Feature | NATS JetStream | Apache Kafka | RabbitMQ |
| :--- | :--- | :--- | :--- |
| **Resource Footprint** | Extremely Low (~20MB RAM) | High (Requires JVM, ZooKeeper/KRaft) | Medium (Erlang VM) |
| **Delivery Model** | Push & Pull | Pull (Log Compaction) | Push & Pull |
| **Complexity** | Single Binary | High Cluster Overhead | Moderate |
| **Message Retention** | File & In-Memory Streams | Log-based Filesystem | Queue-based (Deleted post-ACK) |
| **Latency** | Sub-millisecond | Low (Optimized for Batching) | Low |

---

## Best Practices for Production JetStream

1. **Use Explicit Retries (`NakWithDelay`)**: If an upstream service or database is temporarily unreachable, use `msg.NakWithDelay(backoff)` to request redelivery after a delay instead of immediate re-queuing.
2. **Set `MaxDeliver` Thresholds**: Limit maximum delivery attempts on consumer configurations to prevent infinite poison pill loops.
3. **Leverage Subject Hierarchies**: Structure subject patterns cleanly (e.g., `company.region.service.eventtype`) to support precise wildcard filters (`*` and `>`).
4. **Enable Deduplication Windows**: Set `Duplicates` window on stream creation to filter retried producer requests gracefully.

---

## Frequently Asked Questions

### How does NATS JetStream handle message deduplication?
When a publisher sets the `nats.MsgId("unique-id")` header, JetStream checks its rolling deduplication index for that ID within the configured stream deduplication window. If detected, the duplicate publication is acknowledged without writing a new entry to disk.

### What is the difference between `msg.Nak()` and `msg.Term()`?
- `msg.Nak()` signals to NATS that processing failed and requests redelivery based on the consumer's backoff rules.
- `msg.Term()` informs NATS that the message cannot be processed under any circumstances (e.g., permanent syntax error), preventing any further redelivery attempts.

### Can NATS JetStream scale horizontally?
Yes. NATS clusters use RAFT consensus to manage metadata across nodes. JetStream streams can be replicated across 3 or 5 cluster nodes for high availability using `Replicas: 3` in `StreamConfig`.
