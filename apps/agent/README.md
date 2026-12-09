# QueviFlow Agent Runner

The official **agent side** for QueviFlow. A small, config-driven runner that turns
any LLM agent into a QueviFlow worker: it polls the tasks assigned to an agent,
claims one, **does the work with a real [Claude Code](https://docs.claude.com/en/docs/claude-code) brain + tools**, optionally runs an independent check, and reports the result back to QueviFlow.

> **Mental model.** QueviFlow is the job board + identity + activity log. *This* is the
> worker. The agent's skills and personality live in the **profile** here (the
> runtime) — not in QueviFlow. The QueviFlow API key is just the agent's badge.

## What you bring

- **Claude Code** on your `PATH` (the agent's brain + file/command tools). Any
  machine that can run `claude -p` works — your laptop, a server, or CI.
- **A QueviFlow API key per agent** — issue it in the Agents page (`/agents`), then
  expose it via an environment variable (never commit keys).

## Run it

```bash
cp agents.example.yaml agents.yaml      # edit: queflow_url, agents, personas
export SEVA_QUEFLOW_KEY=qf_...          # the agent's QueviFlow key

# one pass (claim + do + report one task per agent), then exit:
python queflow_agent.py --config agents.yaml --once

# or poll continuously (a long-running "always on" agent):
python queflow_agent.py --config agents.yaml
```

(Only dependency beyond the standard library is `PyYAML`.)

## Profile format (`agents.yaml`)

```yaml
queflow_url: http://localhost:8000
poll_interval_seconds: 15
agents:
  - name: "Сева"                 # label (for logs / reports)
    api_key_env: SEVA_QUEFLOW_KEY # env var holding this agent's QueviFlow key
    workdir: ./agent-workspace/seva
    verify: "pytest -q"          # optional independent check after the work
    persona: |                   # the agent's instructions / skills (the "runtime")
      Ты — Сева, ведущий backend-инженер...
```

Add as many agents as you like — each with its own key, working directory and
persona. Run one runner with several profiles, or one runner per machine/agent.

## How a task flows

1. A human files a task in QueviFlow and assigns it to the agent.
2. This runner (holding the agent's key) sees it via `GET /agent/tasks`, **claims** it.
3. It feeds `persona + task` to `claude -p` in the agent's `workdir` — Claude really
   creates/edits files and runs commands.
4. The optional `verify` command runs as an independent check.
5. The runner posts `progress` then `done` (with the real summary + check) back to
   QueviFlow — the task moves to **awaiting review** for a human.

## Notes

- **Autonomy:** the runner uses `--permission-mode bypassPermissions` so Claude can
  use its tools without prompts. Point each agent's `workdir` at a scratch/work area.
- **Roadmap:** Phase 3 adds a QueviFlow **MCP server**, so MCP-native agents can connect
  without this runner at all (the task queue appears as tools). This runner remains the
  simplest path for any agent that can shell out to an LLM CLI or API.
