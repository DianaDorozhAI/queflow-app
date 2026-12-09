#!/usr/bin/env python3
"""QueviFlow Agent Runner — the official "agent side" for QueviFlow.

Config-driven. Point it at a QueviFlow server and one or more **agent profiles**
(name, API key from env, a persona prompt, a working directory). For each agent
it polls the agent's assigned tasks, claims one, does the work with a real
Claude Code brain (`claude -p` + its tools), optionally runs an independent
verification command, and reports progress/result back to QueviFlow.

    python queflow_agent.py --config agents.yaml --once   # one pass, then exit
    python queflow_agent.py --config agents.yaml          # poll forever

Bring your own agent runtime (Claude Code on PATH) and your QueviFlow API keys
(one per agent, supplied via environment variables named in the config). The
agent's *skills and personality* live in the profile here — QueviFlow only holds
the tasks, identity and activity log.

Dependencies: PyYAML (+ standard library). Cross-platform (Windows/macOS/Linux).
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import yaml

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# Statuses a task can be in for the agent to (re)claim and work it.
CLAIMABLE = {"backlog", "todo", "in_progress"}


class AgentRunError(Exception):
    pass


def _call(url, method, path, *, api_key=None, body=None):
    req = urllib.request.Request(
        f"{url}{path}", data=json.dumps(body).encode() if body is not None else None, method=method
    )
    req.add_header("Content-Type", "application/json")
    if api_key:
        req.add_header("X-API-Key", api_key)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read().decode()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return e.code, json.loads(raw)
        except json.JSONDecodeError:
            return e.code, {"detail": raw}
    except (urllib.error.URLError, TimeoutError):
        return 0, {"detail": "QueviFlow is unreachable"}


def run_claude(prompt: str, workdir: Path, timeout: int = 1200) -> str:
    """Drive a real headless Claude Code in *workdir*; return its final text."""
    workdir.mkdir(parents=True, exist_ok=True)
    prompt_file = workdir / "_task_prompt.txt"
    prompt_file.write_text(prompt, encoding="utf-8")
    if platform.system() == "Windows":
        # UTF-8 the pipe so Cyrillic/unicode prompts reach claude intact.
        ps = (
            "$OutputEncoding=[System.Text.UTF8Encoding]::new(); "
            f"Get-Content -Raw -Encoding utf8 -LiteralPath '{prompt_file}' | "
            "claude -p --permission-mode bypassPermissions"
        )
        cmd = ["powershell", "-NoProfile", "-Command", ps]
        res = subprocess.run(
            cmd, cwd=str(workdir), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
    else:
        res = subprocess.run(
            ["claude", "-p", "--permission-mode", "bypassPermissions"],
            cwd=str(workdir), input=prompt, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
    if res.returncode != 0:
        raise AgentRunError(f"Claude Code exited with status {res.returncode}")
    if not res.stdout.strip():
        raise AgentRunError("Claude Code returned no result")
    return res.stdout.strip()


def build_prompt(persona: str, task: dict) -> str:
    cf = task.get("custom_fields") or {}
    details = task.get("description") or cf.get("description") or json.dumps(cf, ensure_ascii=False)
    return (
        f"{persona.strip()}\n\n"
        "Тебе назначена задача из трекера. Выполни её ПОЛНОСТЬЮ в ТЕКУЩЕЙ директории — "
        "реально создавай/правь файлы и запускай команды. Действуй автономно, вопросов не задавай.\n\n"
        f"ЗАДАЧА: {task.get('title')}\n\nДЕТАЛИ:\n{details}\n\n"
        "В конце кратко (3–5 строк) суммируй, что сделал и каков результат проверки."
    )


def verify(command: str | None, workdir: Path) -> str | None:
    if not command:
        return None
    res = subprocess.run(
        command, cwd=str(workdir), shell=True, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=300,
    )
    if res.returncode != 0:
        raise AgentRunError(f"Verification exited with status {res.returncode}")
    out = ((res.stdout or "") + (res.stderr or "")).strip().splitlines()
    return out[-1] if out else f"(exit {res.returncode})"


def process_task(url: str, agent: dict, task: dict) -> None:
    key, name = agent["key"], agent["name"]
    workdir = Path(agent["workdir"]).resolve()
    tid = task["id"]
    print(f"[{name}] claiming task {tid} — {task.get('title')!r}")

    status, claimed = _call(url, "POST", f"/agent/tasks/{tid}/claim", api_key=key)
    state = claimed.get("state") if isinstance(claimed, dict) else None
    reopened = state == "awaiting_input" and task.get("status") == "todo"
    if status != 200 or (state != "active" and not reopened):
        print(f"[{name}] claim did not start work on {tid} (HTTP {status})")
        return

    def report(event_type: str, message: str) -> bool:
        status, _ = _call(url, "POST", f"/agent/tasks/{tid}/events", api_key=key,
                          body={"type": event_type, "body": message})
        if status != 200:
            print(f"[{name}] {event_type} was not saved for {tid} (HTTP {status})")
        return status == 200

    if not report("progress", f"Взял задачу. Работаю ({name}, Claude Code)…"):
        return

    try:
        summary = run_claude(build_prompt(agent["persona"], task), workdir)
        check = verify(agent.get("verify"), workdir)
    except (AgentRunError, OSError, subprocess.TimeoutExpired) as exc:
        message = str(exc) if isinstance(exc, AgentRunError) else type(exc).__name__
        print(f"[{name}] execution failed for {tid}: {message}")
        report("blocker", message)
        return

    done = f"Готово ({name}). "
    if check:
        done += f"Независимая проверка: {check}. "
    done += f"\n\nИтог агента:\n{summary[:800]}"
    if report("done", done):
        print(f"[{name}] done {tid} — verify: {check}")


def load_agents(config: dict) -> list[dict]:
    agents = []
    for prof in config.get("agents", []):
        env_name = prof.get("api_key_env")
        key = os.environ.get(env_name) if env_name else prof.get("api_key")
        if not key:
            print(f"[skip] agent {prof.get('name')!r}: no key (set ${env_name})")
            continue
        agents.append({**prof, "key": key})
    return agents


def main() -> None:
    ap = argparse.ArgumentParser(description="QueviFlow agent runner")
    ap.add_argument("--config", default="agents.yaml")
    ap.add_argument("--once", action="store_true", help="process one pass then exit")
    args = ap.parse_args()

    config = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    url = config.get("queflow_url", "http://localhost:8000")
    interval = int(config.get("poll_interval_seconds", 15))
    agents = load_agents(config)
    if not agents:
        print("No runnable agents (missing keys). Exiting.")
        sys.exit(1)
    print(f"QueviFlow agent runner → {url}  | agents: {[a['name'] for a in agents]}  | once={args.once}")

    while True:
        for agent in agents:
            st, tasks = _call(url, "GET", "/agent/tasks", api_key=agent["key"])
            if st != 200 or not isinstance(tasks, list):
                print(f"[{agent['name']}] list failed: {st} {tasks}")
                continue
            todo = [t for t in tasks if t.get("status") in CLAIMABLE]
            if not todo:
                print(f"[{agent['name']}] no claimable tasks")
                continue
            process_task(url, agent, todo[0])
        if args.once:
            break
        time.sleep(interval)


if __name__ == "__main__":
    main()
