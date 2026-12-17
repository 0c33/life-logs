---
date: 2026-08-10
tags: [agenda, coordination, active]
status: active
---

# UNIFIED AGENDA SYSTEM

## Philosophy
- **Completion over schedule** — pool of items, each marked done/not done
- **Variety as sustainability** — mix skill-building, creation, consumption, grounding
- **Logging is the product** — tasks without log traces are lost
- **Build -> Log -> Review** — daily entries roll up into weekly/monthly reviews

## Master Task Pool
Items available for daily selection. Each has:
- id: unique identifier
- name: task name
- category: skill-building | creation | consumption | grounding | project
- priority: high | medium | low
- recurrence: daily | weekly | biweekly | as-needed
- last_completed: date or null
- status: available | selected | done | skipped

## Daily Agenda
Each day gets a `daily_agenda_YYYY-MM-DD.md` file with:
- Items pulled from master pool
- One primary focus item
- End-of-day: mark done/skipped, generate log entry

## Queue System
Agents read from `queue/<agent>/` for pending work items.
Each item is a JSON file with: id, type, source, priority, status, created_at

## State Tracking
Agents write their state to `state/<agent>/state.json`:
- agent_name, last_run, next_run, status, items_processed, errors

## Coordination Rules
1. Coordinator runs agents in priority order (see schedule.md)
2. Each agent reads its queue, processes items, writes results
3. Results feed into RAG collections or life logs
4. Daily agenda pulls from completed items for review
5. Weekly review aggregates log entries for pattern analysis
