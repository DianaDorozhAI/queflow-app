"""GitHub device authorization and requests made with a member's token."""
import json
from time import time
from uuid import UUID

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException

from app.config import settings

AUTH_URL = "https://github.com/login"
API_URL = "https://api.github.com"


class GitHubResponseError(HTTPException):
    def __init__(self, response: httpx.Response):
        self.upstream_status = response.status_code
        errors = {
            401: (409, "github_reconnect"),
            403: (403, "github_permission"),
            404: (404, "github_not_found"),
            422: (409, "github_conflict"),
        }
        status, code = errors.get(response.status_code, (502, "github_unavailable"))
        super().__init__(status, code)


def cipher() -> Fernet:
    if not settings.github_client_id:
        raise HTTPException(503, "github_not_configured")
    try:
        return Fernet((settings.github_encryption_key or "").encode())
    except ValueError:
        raise HTTPException(503, "github_not_configured") from None


def configured() -> bool:
    try:
        cipher()
    except HTTPException:
        return False
    return True


def encrypt(value: str) -> str:
    return cipher().encrypt(value.encode()).decode()


def decrypt(value: str, *, ttl: int | None = None) -> str:
    try:
        return cipher().decrypt(value.encode(), ttl=ttl).decode()
    except InvalidToken:
        raise HTTPException(409, "github_reconnect") from None


async def request(method: str, url: str, **kwargs):
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.request(method, url, **kwargs)
    except httpx.RequestError:
        raise HTTPException(502, "github_unavailable") from None
    if not response.is_success:
        raise GitHubResponseError(response)
    try:
        return response.json()
    except ValueError:
        raise HTTPException(502, "github_unavailable") from None


async def api(token: str, method: str, path: str, **kwargs):
    return await request(
        method, API_URL + path,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
        },
        **kwargs,
    )


async def authorize(member_id: UUID | None) -> dict:
    cipher()
    data = await request(
        "POST", AUTH_URL + "/device/code", data={"client_id": settings.github_client_id},
        headers={"Accept": "application/json"},
    )
    code, user_code = data.get("device_code"), data.get("user_code")
    if not code or not user_code:
        raise HTTPException(502, "github_device_unavailable")
    expires = min(int(data["expires_in"]), 1800)
    return {
        "challenge": encrypt(json.dumps({
            "kind": "device", "member": str(member_id) if member_id else None,
            "device": code, "expires": time() + expires,
        })),
        "user_code": user_code,
        "interval": data.get("interval", 5),
    }


async def poll(member_id: UUID | None, challenge: str) -> dict:
    state = json.loads(decrypt(challenge, ttl=1800))
    owner = str(member_id) if member_id else None
    if state.get("kind") != "device" or state["member"] != owner or state["expires"] < time():
        raise HTTPException(409, "github_reconnect")
    result = await request(
        "POST", AUTH_URL + "/oauth/access_token",
        data={
            "client_id": settings.github_client_id,
            "device_code": state["device"],
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
        },
        headers={"Accept": "application/json"},
    )
    if result.get("error") in ("authorization_pending", "slow_down"):
        minimum = 10 if result["error"] == "slow_down" else 5
        return {"interval": max(int(result.get("interval", minimum)), minimum)}
    if not result.get("access_token"):
        raise HTTPException(409, "github_auth_incomplete")
    return result


async def collection(token: str, path: str, key: str):
    page = 1
    while True:
        response = await api(token, "GET", path, params={"page": page, "per_page": 100})
        items = response[key]
        for item in items:
            yield item
        if len(items) < 100:
            break
        page += 1
