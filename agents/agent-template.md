---
date: 2026-08-10
tags: [agent, template]
status: template
---

# AGENT TEMPLATE

## Agent Name
[Name]

## Purpose
[What this agent does in one sentence]

## Queue Directory
queue/[agent-name]/

## State File
state/[agent-name]/state.json

## Input Sources
- [Source 1]
- [Source 2]

## Processing Pipeline
1. [Step 1]
2. [Step 2]
3. [Step 3]

## Output Destination
- [Where results go]

## Dependencies
- [Which agents/services it depends on]

## Schedule
- [When it runs]

## Error Handling
- Max retries: 3
- On failure: log to state, notify coordinator
