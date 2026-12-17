# Life Logs

A self-hosted personal AI agent that logs life and grows with its owner — daily journaling, reminders, task tracking, and correction-driven learning. Runs fully local on llama.cpp: no cloud, no API keys, no telemetry.

> **Status: work in progress.** This is an active personal project, not a finished product. The roadmap lives in [`tasks/agent-evolution-backlog.md`](tasks/agent-evolution-backlog.md).

## What it does

- **Life logging** — structured daily logs (focus, progress, tasks, ideas) as markdown in an Obsidian-compatible vault
- **Reminders & agenda** — due/recurring reminders scanned at session start, plus a completion-based agenda system ("logging is the product")
- **Correction-driven learning** — when the owner corrects the agent, it writes a structured rule to `LEARNINGS.MD`; a rule corrected 3× is proposed for promotion into the agent's core identity (always with explicit approval)
- **Tool use** — the agent reads/writes files, runs python, executes shell commands, and syncs the Obsidian graph — every action passes a security gate first
- **Self-reload** — the agent edits its own code; a launcher hot-reloads it at safe moments without losing the session

## Architecture

```
run.py            launcher: watches sources, hot-reloads main.py only at a safe point,
  │               compile-checks before swapping, crash-loop guard (2 fast deaths = stop)
  └─ main.py      the agent: conversation loop, tool dispatch, context builder
       ├─ agent_core.py   safe file ops, security gates, clock, learnings, reminders
       └─ json_utils.py   multi-strategy repair of LLM JSON output
```

Model endpoints (any OpenAI-compatible server, e.g. llama.cpp):

| env var | role | default |
|---|---|---|
| `LLM_URL` | main chat model | `http://10.10.1.114:8000/v1/chat/completions` |
| `SLM_URL` | small/fast model on the tool hot path | `http://10.10.2.80:8080/v1/chat/completions` |
| `JEV_URL` | decision model — typed choices, no generation | `http://10.10.2.80:8090/v1/systemone` |

## Safety model

The agent has write access to a real vault and can run shell commands, so the guards *are* the project:

- **Backups before writes** — every overwrite copies the old file into `backups/` first
- **Vault sandbox** — every path resolves inside the vault root; `../` and absolute escapes are rejected
- **Two-tier security gate** — cheap string checks first (protected files, vault boundaries), then a decision model for everything else
- **Fail-closed** — if the decision model is down, gated actions are blocked and a human is asked. Never fail-open.
- **Exec deny-list** — `rm`, `sudo`, `dd`, pipes & friends are rejected before any model is consulted
- **Hot-reload at safe points only** — source changes never interrupt a running task; the agent stamps `idle.stamp` at the prompt and the launcher restarts only then
- **Frozen code** — parts of `main.py` (history summarization) are locked by tests: the agent cannot rewrite its own memory handling

## The vault

The agent's mind is markdown: `SOUL.MD` (identity), `MEMORY.MD` (memory bank), `REMINDERS.MD`, `LEARNINGS.MD`, daily logs, project notes. That content is personal, so it stays out of this repo via `.gitignore` — the code ships with templates (`daily_log_template.md`, `agents/agent-template.md`, `research/TEMPLATE.md`) and the agent creates what it needs.

## Quick start

```bash
git clone https://github.com/0c33/life-logs.git
cd life-logs
pip install -r requirements.txt                # only external dependency: requests
export LLM_URL=... SLM_URL=... JEV_URL=...     # point at your own servers (defaults shown above)
python3 run.py                                 # launcher → agent
```

## Tests

```bash
python3 test_agent_core.py
```

52 checks, no LLM or network required: path sandbox, backup-on-write, security gates (fail-closed), exec deny-list, reminder engine, learning/promotion loop, daily metrics, launcher wiring. The suite builds its own fixtures, so it runs on a fresh clone.

## License

MIT — see [LICENSE](LICENSE).
