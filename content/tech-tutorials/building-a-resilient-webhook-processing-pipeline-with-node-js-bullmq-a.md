---
title: Building a Resilient Webhook Processing Pipeline with Node.js, BullMQ, and
  Redis
description: Learn how to construct an asynchronous, fault-tolerant webhook ingestion
  system using Express, BullMQ, and Redis to safely handle retries, cryptographic
  signatures, and rate bursts.
category: tech-tutorials
date: '2026-12-06'
tags:
- Node.js
- Redis
- BullMQ
- Webhooks
- Backend
---

# Building a Resilient Webhook Processing Pipeline with Node.js, BullMQ, and Redis

Handling webhooks directly inside your HTTP request lifecycle is a common anti-pattern. When external services like Stripe, GitHub, or Shopify send burst traffic or when downstream services experience transient failures, direct handling leads to request timeouts, duplicate events, and lost payloads.

A resilient webhook system decouples the **ingestion** layer (receiving and validating the HTTP payload) from the **execution** layer (processing the business logic). This guide walks you through building an asynchronous, fault-tolerant webhook processing pipeline using Node.js, Express, BullMQ, and Redis.

---

## Architecture Overview

Instead of executing complex operations while holding the HTTP connection open, the architecture delegates tasks to a queue.

```
[ Webhook Sender ] ---> ( HTTP POST ) ---> [ Express API Receiver ]
                                                   |
                                         ( Cryptographic Check )
                                                   |
                                          ( Enqueue Job )
                                                   v
                                            [ Redis Queue ]
                                                   |
                                            [ BullMQ Worker ] ---> [ Database / API ]
```

### Comparison: Direct Handling vs. Queue-Based Pipeline

| Feature | Direct Synchronous Handling | Queue-Based Pipeline (BullMQ) |
| :--- | :--- | :--- |
| **Response Time** | High (waits for business logic) | Instant (< 50ms ACK) |
| **Failure Recovery** | Lost payload unless client retries | Automated exponential backoff |
| **Traffic Spikes** | Crashes worker threads / DB pool | Absorbed and throttled safely |
| **Idempotency** | Manual / prone to race conditions | Enforced at queue & worker layer |

---

## Prerequisites

Before starting, ensure you have installed:
- **Node.js** (v18 or later)
- **Redis** server running locally (or via Docker: `docker run -d -p 6379:6379 redis:alpine`)
- Basic knowledge of TypeScript/JavaScript and Express.

Initialize your project and install required dependencies:

```bash
mkdir webhook-pipeline && cd webhook-pipeline
npm init -y
npm install express bullmq ioredis dotenv crypto
npm install --save-dev typescript @types/node @types/express tsx
```

---

## Step 1: Validate Signatures (Cryptographic Verification)

Never trust unverified webhook endpoints. Third parties sign payloads using a shared secret and send HMAC signatures in request headers.

Create a utility module `src/security.ts` to verify inbound payloads using `crypto`.

```typescript
import crypto from 'crypto';

export function verifyWebhookSignature(
  payload: string,
  signatureHeader: string,
  secret: string
): boolean {
  if (!signatureHeader || !secret) return false;

  const expectedSignature = crypto
    .createHmac('sha256', secret)
    .update(payload, 'utf8')
    .digest('hex');

  // Constant-time comparison prevents timing attacks
  const trusted = Buffer.from(expectedSignature, 'utf8');
  const untrusted = Buffer.from(signatureHeader, 'utf8');

  if (trusted.length !== untrusted.length) return false;
  return crypto.timingSafeEqual(trusted, untrusted);
}
```

---

## Step 2: Set Up the Ingestion Server (Producer)

The ingestion API must complete three tasks under 100ms:
1. Read the **raw body** for signature verification.
2. Validate the signature.
3. Push payload to Redis and return `202 Accepted`.

Create `src/server.ts`:

```typescript
import express, { Request, Response } from 'express';
import { Queue } from 'bullmq';
import Redis from 'ioredis';
import { verifyWebhookSignature } from './security';

const app = express();
const redisConnection = new Redis(process.env.REDIS_URL || 'redis://127.0.0.1:6379', {
  maxRetriesPerRequest: null,
});

// Initialize BullMQ Queue
export const webhookQueue = new Queue('webhook-ingestion', {
  connection: redisConnection,
  defaultJobOptions: {
    attempts: 5,
    backoff: {
      type: 'exponential',
      delay: 2000, // 2s, 4s, 8s, 16s, 32s
    },
    removeOnComplete: 1000, // keep last 1000 completed jobs in memory
    removeOnFail: 5000,     // keep failed jobs for debugging
  },
});

// Capture raw body for signature check
app.use(express.json({
  verify: (req: any, _res, buf) => {
    req.rawBody = buf.toString();
  }
}));

app.post('/api/webhooks', async (req: Request, res: Response) => {
  const signature = req.headers['x-signature'] as string;
  const webhookSecret = process.env.WEBHOOK_SECRET || 'supersecretkey';

  // 1. Verify Signature
  const isValid = verifyWebhookSignature((req as any).rawBody, signature, webhookSecret);
  if (!isValid) {
    return res.status(401).json({ error: 'Invalid payload signature' });
  }

  const event = req.body;

  // 2. Enqueue Job with an explicit deduplication key
  const eventId = event.id || `${event.type}_${Date.now()}`;
  
  await webhookQueue.add(event.type, event, {
    jobId: eventId, // Deduplicates identical retries from sender
  });

  // 3. Fast ACK
  return res.status(202).json({ received: true });
});

app.listen(3000, () => console.log('Ingestion server active on port 3000'));
```

---

## Step 3: Implement Background Workers (Consumer)

Workers process jobs asynchronously outside the Express server context. Create `src/worker.ts`:

```typescript
import { Worker, Job } from 'bullmq';
import Redis from 'ioredis';

const redisConnection = new Redis(process.env.REDIS_URL || 'redis://127.0.0.1:6379', {
  maxRetriesPerRequest: null,
});

interface WebhookPayload {
  id: string;
  type: string;
  data: Record<string, any>;
}

const worker = new Worker<WebhookPayload>(
  'webhook-ingestion',
  async (job: Job<WebhookPayload>) => {
    console.log(`Processing Job ID: ${job.id} - Type: ${job.name}`);

    switch (job.name) {
      case 'payment.succeeded':
        await handlePaymentSuccess(job.data);
        break;
      case 'user.updated':
        await handleUserUpdate(job.data);
        break;
      default:
        console.warn(`Unhandled event type: ${job.name}`);
    }
  },
  {
    connection: redisConnection,
    concurrency: 10, // Process 10 webhooks in parallel per worker instance
  }
);

async function handlePaymentSuccess(payload: WebhookPayload) {
  // Simulate business logic or external API call
  if (Math.random() < 0.2) {
    throw new Error('Database connection failure - trigger retry');
  }
  console.log(`Payment confirmed for customer: ${payload.data.customerId}`);
}

async function handleUserUpdate(payload: WebhookPayload) {
  console.log(`User profile updated: ${payload.data.userId}`);
}

worker.on('completed', (job) => {
  console.log(`Job ${job.id} completed successfully.`);
});

worker.on('failed', (job, err) => {
  console.error(`Job ${job?.id} failed with error: ${err.message}. Retry attempt: ${job?.attemptsMade}`);
});
```

---

## Step 4: Ensure Idempotency with Redis Locking

Because network timeouts can cause senders to re-transmit webhooks even after processing, your worker logic **must be idempotent**. Use Redis key checks to block duplicate logic execution.

```typescript
async function processWithIdempotency(eventId: string, workFn: () => Promise<void>) {
  const lockKey = `lock:webhook:${eventId}`;
  
  // Acquire key set with 24-hour expiration
  const acquired = await redisConnection.set(lockKey, 'processed', 'NX', 'EX', 86400);

  if (!acquired) {
    console.log(`Skipping event ${eventId}: Already processed.`);
    return; // Early return prevents processing duplicate logic
  }

  await workFn();
}
```

---

## Step 5: Handling Failed Jobs (Dead Letter Queues)

When a job exhausts all retries, move it to a Dead Letter Queue (DLQ) or inspect failed states programmatically.

Create a maintenance script `src/dlq-handler.ts`:

```typescript
import { Queue } from 'bullmq';
import Redis from 'ioredis';

const redisConnection = new Redis('redis://127.0.0.1:6379', { maxRetriesPerRequest: null });
const webhookQueue = new Queue('webhook-ingestion', { connection: redisConnection });

async function inspectFailedJobs() {
  const failedJobs = await webhookQueue.getFailed(0, 50);
  
  for (const job of failedJobs) {
    console.log(`Failed Job ${job.id}: ${job.failedReason}`);
    // Retries job manually after fixing root cause:
    // await job.retry();
  }
}

inspectFailedJobs();
```

---

## Frequently Asked Questions

### How long should completed jobs be stored in Redis?
Keep completed job metadata for 24 to 72 hours. Setting `removeOnComplete: 1000` prevents Redis memory bloat while preserving history for active log tracing.

### What if Redis crashes while jobs are queued?
Configure Redis persistence with **AOF (Append Only File)** enabled (`appendonly yes` in `redis.conf`). This ensures queued webhooks survive process crashes or system restarts.

### Why use `jobId` for deduplication?
BullMQ rejects job enqueuing if a job with the exact same `jobId` already exists in the active or waiting queue state. Passing the sender's unique event ID (`evt_12345`) prevents double-queuing during network retries.
