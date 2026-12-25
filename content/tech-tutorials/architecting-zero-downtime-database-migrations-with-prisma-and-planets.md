---
title: Architecting Zero-Downtime Database Migrations with Prisma and PlanetScale
description: Learn how to perform schema changes on production databases without downtime
  using the 'Expand and Contract' pattern with Prisma and PlanetScale's branching
  workflow.
category: tech-tutorials
date: '2026-12-25'
tags:
- Prisma
- PlanetScale
- Database Migrations
- DevOps
- Zero-Downtime
---

## Introduction
Traditional SQL migrations often involve locking tables, which causes application downtime. When working with modern stacks like Prisma and PlanetScale, you can leverage database branching to perform safe, non-blocking schema updates.

## The 'Expand and Contract' Strategy
To avoid downtime, never perform destructive changes (like renaming or deleting columns) in a single step. Instead, follow this three-phase approach:
1. **Expand**: Add the new schema elements while keeping the old ones.
2. **Migrate**: Update your application code to write to both old and new fields.
3. **Contract**: Remove the old schema elements once the transition is verified.

## Step-by-Step Implementation

### 1. Create a Development Branch
Instead of migrating your production database directly, create a branch in PlanetScale.
```bash
pscale branch create my-db production feature-user-migration
```

### 2. Update Prisma Schema
Modify your `schema.prisma` file to include the new field. Do not remove the old field yet.
```prisma
model User {
  id        Int    @id @default(autoincrement())
  fullName  String // Keep this for now
  firstName String // New field
  lastName  String // New field
}
```

### 3. Deploy and Sync
Apply the changes to the branch and push the schema to your application. Update your application logic to populate both the old `fullName` and the new `firstName`/`lastName` fields.

### 4. Backfill Data
Run a migration script to populate the new fields based on existing data in `fullName`.

### 5. Finalize the Contract
Once the application is stable, update the code to use only `firstName` and `lastName`. Finally, remove `fullName` from `schema.prisma` and run the migration.

## Comparison: Traditional vs. Branching Migrations

| Feature | Traditional Migrations | PlanetScale Branching |
| :--- | :--- | :--- |
| **Locking** | Table locks during ALTER | No locking (Online Schema Change) |
| **Safety** | High risk of downtime | Isolated testing via branches |
| **Rollback** | Complex (Restore backup) | Simple (Delete branch/revert) |

## FAQ

**Q: Does Prisma support PlanetScale branching natively?**
Yes, by configuring your `DATABASE_URL` to point to the specific branch URL provided by PlanetScale.

**Q: What if a migration fails?**
Because you are using branches, the production database remains untouched. You can simply delete the development branch and start over without affecting your users.

**Q: Should I use `prisma migrate` in production?**
It is recommended to use `prisma db push` for development and rely on the PlanetScale CLI to deploy schema changes from branches to production for better control.
