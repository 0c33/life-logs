---
date: 2026-08-10
tags: [schedule, coordination, active]
status: active
---

# COORDINATION SCHEDULE

## Execution Order (Priority)
1. **Link-Capture Agent** — ingest -> extract -> digest (daily, morning)
2. **Dual RAG Agent** — knowledge ingestion + conversation logging (daily, midday)
3. **Life Logs** — daily log entry generation from agenda items (daily, evening)
4. **Karakeep** — optional capture sync (as-needed)

## Schedule Configuration
- **ingest**: Every 6 hours (06:00, 12:00, 18:00, 00:00)
- **extract**: After each ingest batch, 30min delay
- **digest**: Daily at 23:00 (process all extracted items into structured digest)
- **dual-rag**: Daily at 12:00 (knowledge sync) + conversation append (real-time)
- **life-log**: Daily at 22:00 (evening review)
- **karakeep**: On-demand or daily at 08:00

## Coordinator Rules
- Each agent runs independently but reads/writes to shared agenda
- Failed agents retry max 3 times before logging error to state
- Queue items are processed in FIFO order within each agent
- State files track last_run, next_run, and error counts
- Weekly review runs Sunday 20:00 (aggregates all logs)
