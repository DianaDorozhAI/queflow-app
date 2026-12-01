"""OpenAI API and opt-in local Codex model providers."""

import asyncio
import hmac
import json
from tempfile import TemporaryDirectory

import httpx
from cryptography.fernet import Fernet, InvalidToken

from app.config import settings

DEFAULT_MODEL = "gpt-4.1-mini"


class ModelError(Exception):
    """A stable, user-safe error code."""


def local_codex_available() -> bool:
    return bool(
        settings.local_codex_executable and len(settings.local_codex_pairing_code or "") >= 20
    )


async def invoke(provider: str, **kwargs) -> str:
    if provider == "codex":
        return await complete_codex(**kwargs)
    return await complete(**kwargs)


async def complete_codex(
    *,
    key: str,
    model: str,
    instructions: str,
    context: str,
    max_tokens: int = 1700,
    json_result: bool = False,
) -> str:
    if not local_codex_available():
        raise ModelError("codex_unavailable")
    if not hmac.compare_digest(key.encode(), settings.local_codex_pairing_code.encode()):
        raise ModelError("connection_invalid")
    args = [
        settings.local_codex_executable,
        "exec",
        "--ignore-user-config",
        "--ephemeral",
        "--sandbox",
        "read-only",
        "--skip-git-repo-check",
        "--disable",
        "shell_tool",
        "--disable",
        "shell_snapshot",
        "--disable",
        "apps",
        "-c",
        'web_search="disabled"',
        "-c",
        'model_reasoning_effort="low"',
        "--json",
    ]
    if model != "default":
        args.append(f"--model={model}")
    prompt = f"{instructions}\nDo not use tools. Reply in at most {max_tokens} tokens.\n\n{context}"
    if json_result:
        prompt += "\nReturn raw JSON without Markdown fences."
    with TemporaryDirectory(prefix="queflow-codex-") as cwd:
        try:
            child = await asyncio.create_subprocess_exec(
                *args,
                "-",
                cwd=cwd,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
        except OSError:
            raise ModelError("codex_unavailable") from None
        try:
            async with asyncio.timeout(80):
                output, _ = await child.communicate(prompt.encode())
        except TimeoutError:
            raise ModelError("provider_timeout") from None
        finally:
            if child.returncode is None:
                try:
                    child.kill()
                except ProcessLookupError:
                    pass
                await child.wait()
    if child.returncode:
        raise ModelError("codex_failed")
    answers = []
    for line in output.decode(errors="replace").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        item = event.get("item", {})
        if event.get("type") == "item.completed" and item.get("type") == "agent_message":
            answers.append(item.get("text", ""))
    if not answers or not answers[-1].strip():
        raise ModelError("invalid_response")
    answer = answers[-1].strip()
    if json_result and answer.startswith("```") and answer.endswith("```"):
        answer = answer.partition("\n")[2][:-3].strip()
    return answer


def key_cipher() -> Fernet:
    try:
        return Fernet((settings.model_encryption_key or "").encode())
    except ValueError:
        raise ModelError("encryption_unavailable") from None


def decrypt_key(value: str) -> str:
    try:
        return key_cipher().decrypt(value.encode()).decode()
    except InvalidToken:
        raise ModelError("connection_invalid") from None


async def complete(
    *,
    key: str,
    model: str,
    instructions: str,
    context: str,
    max_tokens: int = 1700,
    json_result: bool = False,
) -> str:
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": instructions},
            {"role": "user", "content": context},
        ],
        "max_completion_tokens": max_tokens,
        "store": False,
    }
    if json_result:
        body["response_format"] = {"type": "json_object"}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(45, connect=5)) as client:
            response = await client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {key}"},
                json=body,
            )
    except httpx.TimeoutException:
        raise ModelError("provider_timeout") from None
    except httpx.RequestError:
        raise ModelError("provider_unavailable") from None
    if response.is_error:
        errors = {
            400: "model_unavailable",
            401: "connection_invalid",
            403: "model_unavailable",
            404: "model_unavailable",
            429: "provider_limit",
        }
        raise ModelError(errors.get(response.status_code, "provider_unavailable"))
    try:
        choice = response.json()["choices"][0]
        content = choice["message"]["content"]
    except (ValueError, KeyError, TypeError, IndexError):
        raise ModelError("invalid_response") from None
    if choice.get("finish_reason") not in ("stop", None) or not isinstance(content, str):
        raise ModelError("invalid_response")
    if not content.strip():
        raise ModelError("invalid_response")
    return content.strip()
