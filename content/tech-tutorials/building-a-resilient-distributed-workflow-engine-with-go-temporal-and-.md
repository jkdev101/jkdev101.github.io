---
title: Building a Resilient Distributed Workflow Engine with Go, Temporal, and PostgreSQL
description: A comprehensive, step-by-step guide to executing fault-tolerant, long-running
  background tasks and sagas in Go using Temporal and PostgreSQL.
category: tech-tutorials
date: '2026-12-20'
tags:
- Go
- Temporal
- Distributed Systems
- Backend Architecture
- PostgreSQL
---

# Building a Resilient Distributed Workflow Engine with Go, Temporal, and PostgreSQL

Traditional task queues like Celery, BullMQ, or RabbitMQ work well for simple, asynchronous background jobs. However, when building multi-step business transactions—such as user onboarding sequences, order fulfillment sagas, or multi-cloud infrastructure provisioning—traditional queues force developers to write custom state machines, complex retry logic, and fragile polling mechanisms.

**Durable execution** solves this paradigm shift. Instead of managing job states manually across database tables and queues, durable execution platform engines persist the precise execution state of your code. If a service crashes, restarts, or deploys mid-execution, the system resumes automatically from the exact point of failure.

In this guide, you will build a production-ready, fault-tolerant order processing workflow engine in **Go**, powered by **Temporal** and backed by **PostgreSQL** persistence.

---

## Architecture Overview

Before writing code, let's clarify how Temporal decouples execution logic from orchestration state:

```
+-----------------------------------------------------------------+
|                       Temporal Cluster                          |
|  +-------------------+  +------------------+  +--------------+  |
|  | Frontend Service  |  | History Service  |  | Matching Svc |  |
|  +-------------------+  +------------------+  +--------------+  |
|                           |                                     |
|                           v                                     |
|                     +------------+                              |
|                     | PostgreSQL |                              |
|                     +------------+                              |
+-----------------------------------------------------------------+
                                ^
                                | gRPC (Task Queues)
                                v
+-----------------------------------------------------------------+
|                        Go Worker Host                           |
|  +----------------------+             +----------------------+  |
|  | Order Processing     |             | Payment & Inventory  |  |
|  | Workflow Execution   |             | Activity Handlers    |  |
|  +----------------------+             +----------------------+  |
+-----------------------------------------------------------------+
```

Key Concepts:
- **Workflow**: Deterministic Go code defining the orchestration sequence and state logic.
- **Activity**: Non-deterministic operations that interact with external services (APIs, databases, third-party SDKs).
- **Worker Host**: A Go binary executing your workflows and activities by polling task queues on the Temporal Cluster.
- **Temporal Server**: Manages execution state, queues, event histories, and timers without hosting your business logic.

---

## Prerequisites

To follow along with this tutorial, ensure you have:
- **Go 1.21** or later installed.
- **Docker** and **Docker Compose** installed.
- Basic familiarity with Go concurrency models and interfaces.

---

## Step 1: Spin Up the Temporal Server with PostgreSQL Persistence

Create a `docker-compose.yml` file to run Temporal alongside PostgreSQL for local development:

```yaml
version: '3.5'

services:
  postgres:
    image: postgres:15-alpine
    environment:
      POSTGRES_USER: temporal
      POSTGRES_PASSWORD: temporal_secret
      POSTGRES_DB: temporal
    ports:
      - "5432:5432"
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U temporal -d temporal"]
      interval: 5s
      timeout: 5s
      retries: 5

  temporal:
    image: temporalio/auto-setup:1.22.4
    ports:
      - "7233:7233"
      - "8233:8233"
    environment:
      - DB=postgresql
      - DB_PORT=5432
      - POSTGRES_USER=temporal
      - POSTGRES_PWD=temporal_secret
      - POSTGRES_SEEDS=postgres
      - DYNAMIC_CONFIG_FILE_PATH=config/dynamicconfig/development-sql.yaml
    depends_on:
      postgres:
        condition: service_healthy

  temporal-ui:
    image: temporalio/ui:2.21.3
    ports:
      - "8080:8080"
    environment:
      - TEMPORAL_ADDRESS=temporal:7233
      - TEMPORAL_AUTH_ENABLED=false
    depends_on:
      - temporal
```

Start the stack:
```bash
docker compose up -d
```

Verify that the Temporal UI is accessible at `http://localhost:8080`.

---

## Step 2: Initialize the Go Module & Define Shared Types

Create a new project directory and initialize your Go module:

```bash
mkdir go-temporal-order-engine
cd go-temporal-order-engine
go mod init go-temporal-order-engine
go get go.temporal.io/sdk@v1.25.1
```

Create a shared domain file `shared/types.go`:

```go
package shared

type OrderRequest struct {
	OrderID    string  `json:"order_id"`
	CustomerID string  `json:"customer_id"`
	Amount     float64 `json:"amount"`
	ItemSKU    string  `json:"item_sku"`
}

type PaymentResult struct {
	TransactionID string `json:"transaction_id"`
	Status        string `json:"status"`
}

type OrderResult struct {
	OrderID       string `json:"order_id"`
	TransactionID string `json:"transaction_id"`
	Status        string `json:"status"`
}
```

---

## Step 3: Implement Non-Deterministic Activities

Activities wrap side effects like HTTP calls or SQL operations. Create `activities/order_activities.go`:

```go
package activities

import (
	"context"
	"fmt"
	"log"
	"time"

	"go-temporal-order-engine/shared"
)

type OrderActivities struct{}

func (a *OrderActivities) ReserveInventory(ctx context.Context, req shared.OrderRequest) error {
	log.Printf("[Activity] Reserving inventory for item %s (Order: %s)", req.ItemSKU, req.OrderID)
	// Simulate external stock check and reservation
	time.Sleep(500 * time.Millisecond)
	return nil
}

func (a *OrderActivities) ProcessPayment(ctx context.Context, req shared.OrderRequest) (*shared.PaymentResult, error) {
	log.Printf("[Activity] Processing payment of $%.2f for Order %s", req.Amount, req.OrderID)
	
	// Simulate transient error handling logic
	if req.Amount > 10000 {
		return nil, fmt.Errorf("payment declined: amount exceeds limit")
	}

	return &shared.PaymentResult{
		TransactionID: fmt.Sprintf("txn_%d", time.Now().UnixNano()),
		Status:        "SUCCESS",
	}, nil
}

func (a *OrderActivities) DispatchShipment(ctx context.Context, req shared.OrderRequest) error {
	log.Printf("[Activity] Dispatching shipment for Order: %s", req.OrderID)
	return nil
}

func (a *OrderActivities) ReleaseInventory(ctx context.Context, req shared.OrderRequest) error {
	log.Printf("[Compensating Activity] Releasing inventory for Order: %s", req.OrderID)
	return nil
}
```

---

## Step 4: Write the Workflow (Deterministic Execution Path)

Workflows in Temporal **must be strictly deterministic**. Never perform random number generation, global variable updates, file system I/O, or raw system time calls inside a workflow function. Use `workflow.Now(ctx)` instead.

Create `workflows/order_workflow.go` implementing the Saga Pattern for automatic rollback on failure:

```go
package workflows

import (
	"fmt"
	"time"

	"go.temporal.io/sdk/temporal"
	"go.temporal.io/sdk/workflow"

	"go-temporal-order-engine/activities"
	"go-temporal-order-engine/shared"
)

func ProcessOrderWorkflow(ctx workflow.Context, req shared.OrderRequest) (*shared.OrderResult, error) {
	// Activity execution options with exponential backoff retry policy
	activityOpts := workflow.ActivityOptions{
		StartToCloseTimeout: 10 * time.Second,
		RetryPolicy: &temporal.RetryPolicy{
			InitialInterval:    1 * time.Second,
			BackoffCoefficient: 2.0,
			MaximumInterval:    30 * time.Second,
			MaximumAttempts:    3,
		},
	}
	ctx = workflow.WithActivityOptions(ctx, activityOpts)

	var acts *activities.OrderActivities

	// Step 1: Reserve Inventory
	err := workflow.ExecuteActivity(ctx, acts.ReserveInventory, req).Get(ctx, nil)
	if err != nil {
		return nil, fmt.Errorf("failed to reserve inventory: %w", err)
	}

	// Step 2: Process Payment
	var paymentRes shared.PaymentResult
	paymentErr := workflow.ExecuteActivity(ctx, acts.ProcessPayment, req).Get(ctx, &paymentRes)
	
	// Saga Compensation Logic if Payment Fails
	if paymentErr != nil {
		// Detach context to ensure compensation runs even if the workflow context is canceled
		compCtx, _ := workflow.NewDisconnectedContext(ctx)
		_ = workflow.ExecuteActivity(compCtx, acts.ReleaseInventory, req).Get(compCtx, nil)
		return nil, fmt.Errorf("workflow aborted due to payment failure: %w", paymentErr)
	}

	// Step 3: Dispatch Shipment
	err = workflow.ExecuteActivity(ctx, acts.DispatchShipment, req).Get(ctx, nil)
	if err != nil {
		return nil, fmt.Errorf("shipment dispatch failed: %w", err)
	}

	return &shared.OrderResult{
		OrderID:       req.OrderID,
		TransactionID: paymentRes.TransactionID,
		Status:        "COMPLETED",
	}, nil
}
```

---

## Step 5: Construct the Worker Engine

Create `cmd/worker/main.go`. This binary connects to the Temporal cluster, registers activity and workflow implementations, and polls the task queue.

```go
package main

import (
	"log"

	"go.temporal.io/sdk/client"
	"go.temporal.io/sdk/worker"

	"go-temporal-order-engine/activities"
	"go-temporal-order-engine/workflows"
)

const TaskQueueName = "ORDER_PROCESSING_QUEUE"

func main() {
	c, err := client.Dial(client.Options{
		HostPort: client.DefaultHostPort,
	})
	if err != nil {
		log.Fatalf("Unable to create Temporal client: %v", err)
	}
	defer c.Close()

	w := worker.New(c, TaskQueueName, worker.Options{})

	// Register Workflows and Activities
	w.RegisterWorkflow(workflows.ProcessOrderWorkflow)
	
	orderActs := &activities.OrderActivities{}
	w.RegisterActivity(orderActs)

	log.Printf("Worker starting on task queue: %s", TaskQueueName)
	err = w.Run(worker.InterruptCh())
	if err != nil {
		log.Fatalf("Unable to start worker: %v", err)
	}
}
```

---

## Step 6: Create the Execution Trigger Client

Create `cmd/trigger/main.go` to trigger a workflow execution dynamically:

```go
package main

import (
	"context"
	"log"
	"time"

	"github.com/google/uuid"
	"go.temporal.io/sdk/client"

	"go-temporal-order-engine/shared"
	"go-temporal-order-engine/workflows"
)

func main() {
	c, err := client.Dial(client.Options{
		HostPort: client.DefaultHostPort,
	})
	if err != nil {
		log.Fatalf("Unable to create Temporal client: %v", err)
	}
	defer c.Close()

	orderID := "ord_" + uuid.New().String()[:8]
	req := shared.OrderRequest{
		OrderID:    orderID,
		CustomerID: "cust_9981",
		Amount:     249.99,
		ItemSKU:    "LAPTOP-M3-PRO",
	}

	options := client.StartWorkflowOptions{
		ID:        "order_wf_" + orderID,
		TaskQueue: "ORDER_PROCESSING_QUEUE",
	}

	log.Printf("Starting workflow for Order ID: %s", orderID)
	we, err := c.ExecuteWorkflow(context.Background(), options, workflows.ProcessOrderWorkflow, req)
	if err != nil {
		log.Fatalf("Error executing workflow: %v", err)
	}

	log.Printf("Started Workflow ID: %s, Run ID: %s", we.GetID(), we.GetRunID())

	// Wait for result
	var result shared.OrderResult
	err = we.Get(context.Background(), &result)
	if err != nil {
		log.Fatalf("Workflow execution failed: %v", err)
	}

	log.Printf("Workflow finished successfully! Transaction ID: %s, Status: %s", result.TransactionID, result.Status)
}
```

---

## Step 7: Running and Testing Execution Resilience

1. Launch the Worker binary:
   ```bash
   go run cmd/worker/main.go
   ```

2. Open a separate terminal tab and trigger the workflow:
   ```bash
   go run cmd/trigger/main.go
   ```

3. Test Mid-Execution Failure Tolerance:
   - Modify `ProcessPayment` in `activities/order_activities.go` to add a `time.Sleep(10 * time.Second)` call.
   - Trigger a new workflow run.
   - **Kill the worker binary (`Ctrl+C`) while the payment activity is executing.**
   - Restart the worker binary (`go run cmd/worker/main.go`).
   - Observe the Temporal UI at `http://localhost:8080`. The worker picks up execution right where it was interrupted without re-executing already completed workflow steps.

---

## Architecture Comparison

| Feature | Standard Queues (BullMQ / Celery) | Stateful Workflows (Temporal / Go) |
| :--- | :--- | :--- |
| **State Persistence** | Relies on external DB state updates | Automatic event sourcing per instruction |
| **Saga Rollbacks** | Manual logic in every consumer | Native programmatic compensation contexts |
| **Retry Granularity** | Re-enqueues entire payload | Retries individual step with custom exponential backoff |
| **Max Execution Duration** | Seconds to Minutes (Timeout limited) | Months to Years (Timer-safe durable sleeps) |
| **Traceability** | Requires distributed tracing tools | Full execution timeline & history out-of-the-box |

---

## FAQ

### How does Temporal handle Go code updates during active workflows?
Temporal uses built-in versioning (`workflow.GetVersion`). If you change workflow branches or add new activities while older execution state histories are still pending in PostgreSQL, developers mark execution paths with explicit versions to prevent non-determinism panics.

### Is Temporal suitable for high-throughput, low-latency APIs (<50ms)?
No. Temporal introduces network round-trips for state event recording to DB stores. It is optimized for durability, complex orchestration, multi-step sagas, and enterprise reliability rather than ultra-low-latency real-time stream ingestion.

### Can PostgreSQL handle production Temporal scale?
PostgreSQL is ideal for small to medium-large loads (millions of daily workflows). For massive internet-scale traffic (tens of thousands of concurrent active steps per second), Temporal natively supports Cassandra or MySQL as underlying persistent stores.
