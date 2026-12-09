"""Prepare selected GitHub files for review and publish one approved commit."""

import base64
import binascii
from difflib import unified_diff
from typing import Annotated
from urllib.parse import quote

from fastapi import HTTPException
from pydantic import BaseModel, Field, StringConstraints

from app.models import TaskGitHubBranch
from app.services import github

MAX_FILES = 4
MAX_FILE_BYTES = 8000
FilePath = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]


class CodeFile(BaseModel):
    path: FilePath
    content: str = Field(max_length=MAX_FILE_BYTES)


class CodeResult(BaseModel):
    summary: str = Field(min_length=1, max_length=4000)
    files: list[CodeFile] = Field(max_length=MAX_FILES)


def _validate_path(path: str) -> None:
    parts = path.split("/")
    if (
        any(part.lower() in ("", ".", "..", ".git") for part in parts)
        or path.lower().startswith(".github/workflows/")
        or "\\" in path
        or any(ord(char) < 32 or ord(char) == 127 for char in path)
    ):
        raise HTTPException(422, "github_invalid_file")


async def _head(token: str, root: str, branch: str) -> str:
    ref = await github.api(token, "GET", f"{root}/ref/heads/{quote(branch, safe='/')}")
    return ref["object"]["sha"]


async def prepare(token: str, branch: TaskGitHubBranch, paths: list[str]) -> dict:
    paths = list(dict.fromkeys(paths))
    for path in paths:
        _validate_path(path)
    root = f"/repos/{branch.repository}/git"
    head = await _head(token, root, branch.branch)
    commit = await github.api(token, "GET", f"{root}/commits/{head}")
    tree_sha = commit["tree"]["sha"]
    tree = await github.api(token, "GET", f"{root}/trees/{tree_sha}", params={"recursive": "1"})
    if tree.get("truncated"):
        raise HTTPException(409, "github_tree_too_large")
    entries = {entry["path"]: entry for entry in tree["tree"]}
    files = {}
    for path in paths:
        parent = path.rpartition("/")[0]
        if parent and entries.get(parent, {}).get("type") != "tree":
            raise HTTPException(422, "github_invalid_file")
        entry = entries.get(path)
        if entry is None:
            files[path] = {"content": None, "mode": "100644"}
            continue
        if entry["mode"] not in ("100644", "100755") or entry.get("size", 0) > MAX_FILE_BYTES:
            raise HTTPException(422, "github_invalid_file")
        blob = await github.api(token, "GET", f"{root}/blobs/{entry['sha']}")
        try:
            if blob["encoding"] != "base64":
                raise ValueError
            data = base64.b64decode("".join(blob["content"].split()), validate=True)
            if b"\0" in data or len(data) > MAX_FILE_BYTES:
                raise ValueError
            content = data.decode("utf-8")
        except (binascii.Error, ValueError):
            raise HTTPException(422, "github_invalid_file") from None
        files[path] = {"content": content, "mode": entry["mode"]}
    return {
        "branch_id": str(branch.id), "repository": branch.repository, "branch": branch.branch,
        "head": head, "tree": tree_sha, "files": files,
    }


def parse_result(raw: str, source: dict) -> CodeResult:
    result = CodeResult.model_validate_json(raw)
    paths = {file.path for file in result.files}
    if len(paths) != len(result.files) or not paths.issubset(source["files"]):
        raise ValueError("Invalid proposed file paths")
    if any("\0" in file.content or len(file.content.encode()) > MAX_FILE_BYTES for file in result.files):
        raise ValueError("Invalid proposed file contents")
    result.files = [
        file for file in result.files if file.content != source["files"][file.path]["content"]
    ]
    return result


def review_files(result: CodeResult, source: dict) -> list[dict]:
    files = []
    for file in result.files:
        before = source["files"][file.path]["content"]
        lines = list(unified_diff(
            (before or "").splitlines(keepends=True),
            file.content.splitlines(keepends=True),
            fromfile=file.path if before is not None else "/dev/null",
            tofile=file.path,
        ))
        diff = "".join(
            line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
            for line in lines
        )
        files.append({
            "path": file.path,
            "diff": diff,
            "new": before is None,
        })
    return files


async def publish(
    token: str, branch: TaskGitHubBranch, source: dict, result: CodeResult, attempt_id: str
) -> None:
    root = f"/repos/{branch.repository}/git"
    current = await _head(token, root, branch.branch)
    marker = f"QueviFlow attempt: {attempt_id}"
    if current != source["head"]:
        # If the ref advanced but the PR request or DB transaction failed, resume
        # without sending another commit. Never force-push over a teammate's work.
        commit = await github.api(token, "GET", f"{root}/commits/{current}")
        if (
            commit["message"].endswith("\n\n" + marker)
            and [parent["sha"] for parent in commit["parents"]] == [source["head"]]
        ):
            return
        raise HTTPException(409, "github_branch_changed")
    tree = await github.api(token, "POST", f"{root}/trees", json={
        "base_tree": source["tree"],
        "tree": [
            {"path": file.path, "type": "blob", "mode": source["files"][file.path]["mode"],
             "content": file.content}
            for file in result.files
        ],
    })
    commit = await github.api(token, "POST", f"{root}/commits", json={
        "message": "Apply reviewed QueviFlow changes\n\n" + marker,
        "tree": tree["sha"], "parents": [current],
    })
    await github.api(token, "PATCH", f"{root}/refs/heads/{quote(branch.branch, safe='/')}", json={
        "sha": commit["sha"], "force": False,
    })
