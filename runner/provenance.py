import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Mapping

PROVENANCE_CONTRACT_VERSION = 1
DEPENDENCY_ALGORITHM = "sha256"
VERSION_PATTERN = re.compile(r"(?<![\w.])v?(\d+(?:\.\d+)+)(?![\w.])")
GIT_SHA_PATTERN = re.compile(r"^[a-fA-F0-9]{40,64}$")
STATUS = ("COLLECTED", "NOT_PROVIDED", "NOT_APPLICABLE", "UNAVAILABLE")


def _bucket(items: list[dict[str, Any]]) -> dict[str, Any]:
    if not items:
        status = "NOT_PROVIDED"

    elif all(x["status"] == "COLLECTED" for x in items):
        status = "COLLECTED"

    else:
        status = "PARTIAL"

    return {"status": status, "items": items}


def _missing() -> dict[str, Any]:
    return {
        "status": "NOT_PROVIDED",
        "complete": False,
        "repositories": _bucket([]),
        "inputs": _bucket([]),
        "tools": _bucket([]),
        "dependency_fingerprint": None,
    }


def _unavilable(spec: Mapping[str, Any], reason: str) -> dict[str, Any]:
    groups = {}

    for group in ("repositories", "inputs", "tools"):
        items = []

        for entry in spec.get(group, []):
            d = {
                "id": entry["id"],
                "status": "UNAVAILABLE",
                "reason": reason,
            }

            if group == "inputs":
                d["kind"] = entry["kind"]

            items.append(d)

        groups[group] = _bucket(items)

    return {
        "status": "UNAVAILABLE",
        "complete": False,
        "contract_version": PROVENANCE_CONTRACT_VERSION,
        **groups,
        "dependency_fingerprint": None,
    }


def _fingerprint(result: dict[str, Any]) -> dict[str, Any] | None:
    if not result["complete"]:
        return None

    # Do not hash collection timestamps, source paths or command arguments.
    payload = {"contract_version": PROVENANCE_CONTRACT_VERSION}

    for key in ("repositories", "inputs", "tools"):

        payload[key] = sorted(result[key]["items"], key=lambda x: x["id"])

    canonical = json.dumps(
        payload,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")

    return {
        "algorithm": DEPENDENCY_ALGORITHM,
        "contract_version": PROVENANCE_CONTRACT_VERSION,
        "value": hashlib.sha256(canonical).hexdigest(),
    }


def _resolved_path(base: Path, path: str) -> Path:
    p = Path(path)

    return (p if p.is_absolute() else base / p).resolve()


def _exec_version(argv: list[str], deadline: float) -> subprocess.CompletedProcess[str]:
    left = deadline - time.monotonic()

    if left <= 0:
        raise subprocess.TimeoutExpired(argv, 0)

    # A clean environment avoids GIT_DIR / GIT_WORK_TREE altering the loookup.
    env = {
        "PATH": os.environ.get("PATH", ""),
        "LC_ALL": "C",
        "LANG": "C",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_OPTIONAL_LOCKS": "0",
    }

    return subprocess.run(
        argv,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=left,
        check=False,
        env=env,
    )


def _git(entry: Mapping[str, Any], base: Path, deadline: float) -> dict[str, Any]:
    item: dict[str, Any] = {"id": entry["id"]}

    p = _resolved_path(base, entry["path"])

    if not p.is_dir():
        return {**item, "status": "UNAVAILABLE", "reason": "PATH_MISSING"}

    if not shutil.which("git"):
        return {**item, "status": "UNAVAILABLE", "reason": "GIT_NOT_INSTALLED"}

    try:

        check = _exec_version(
            ["git", "-C", str(p), "rev-parse", "--is-inside-work-tree"],
            deadline,
        )

        if check.returncode != 0 or check.stdout.strip() != "true":
            return {**item, "status": "NOT_APPLICABLE", "reason": "NON_GIT_DIRECTORY"}

        sha = _exec_version(
            ["git", "-C", str(p), "rev-parse", "HEAD"],
            deadline,
        )

        if sha.returncode or not GIT_SHA_PATTERN.fullmatch(sha.stdout.strip()):
            return {**item, "status": "UNAVAILABLE", "reason": "COMMIT_UNAVAILABLE"}

        dirty = _exec_version(
            ["git", "-C", str(p), "status", "--porcelain", "--untracked-files=normal"],
            deadline,
        )

        if dirty.returncode:
            return {**item, "status": "UNAVAILABLE", "reason": "GIT_STATUS_FAILED"}

        return {
            **item,
            "status": "COLLECTED",
            "commit": sha.stdout.strip().lower(),
            "dirty": bool(dirty.stdout),
        }

    except subprocess.TimeoutExpired:
        return {**item, "status": "UNAVAILABLE", "reason": "TIMEOUT"}

    except (OSError, UnicodeError):
        return {**item, "status": "UNAVAILABLE", "reason": "GIT_COMMAND_FAILED"}


def _file(
    entry: Mapping[str, Any], base: Path, deadline: float, max_file_bytes: int
) -> dict[str, Any]:
    item = {"id": entry["id"], "kind": entry["kind"]}

    p = _resolved_path(base, entry["path"])

    try:

        if not p.exists():
            return {**item, "status": "UNAVAILABLE", "reason": "PATH_MISSING"}

        if not p.is_file():
            return {**item, "status": "NOT_APPLICABLE", "reason": "NOT_A_FILE"}

        size = p.stat().st_size

        if size > max_file_bytes:
            return {**item, "status": "UNAVAILABLE", "reason": "FILE_TOO_LARGE"}

        h = hashlib.sha256()

        count = 0

        with p.open("rb") as f:

            while True:

                if time.monotonic() >= deadline:
                    return {**item, "status": "UNAVAILABLE", "reason": "TIMEOUT"}

                chunk = f.read(65536)

                if not chunk:
                    break

                count += len(chunk)

                if count > max_file_bytes:
                    return {**item, "status": "UNAVAILABLE", "reason": "FILE_TOO_LARGE"}

                h.update(chunk)

        # An input modified while being hashed cannot be trusted.
        if p.stat().st_size != count:
            return {**item, "status": "UNAVAILABLE", "reason": "CHANGED_DURING_READ"}

        return {**item, "status": "COLLECTED", "sha256": h.hexdigest(), "size_bytes": count}

    except OSError:
        return {**item, "status": "UNAVAILABLE", "reason": "FILE_UNREADABLE"}


def _tool(entry: Mapping[str, Any], deadline: float) -> dict[str, Any]:
    item = {"id": entry["id"]}
    name = entry["executable"]

    if not shutil.which(name):
        return {**item, "status": "UNAVAILABLE", "reason": "TOOL_NOT_FOUND"}

    try:

        # The validator restricts these args to harmless version inquery forms
        argv = [name, *entry.get("args", ["--version"])]
        out = _exec_version(argv, deadline)

        if out.returncode:
            return {**item, "status": "UNAVAILABLE", "reason": "VERSION_COMMAND_FAILED"}

        # Do not ratain command output,paths, emails, tokens or surrounding text.
        match = VERSION_PATTERN.search((out.stdout + out.stderr)[:65536])
        if not match:
            return {**item, "status": "UNAVAILABLE", "reason": "VERSION_NOT_FOUND"}

        return {**item, "status": "COLLECTED", "version": match.group(1)}

    except subprocess.TimeoutExpired:
        return {**item, "status": "UNAVAILABLE", "reason": "TIMEOUT"}

    except OSError:
        return {**item, "status": "UNAVAILABLE", "reason": "TOOL_EXEC_FAILED"}


def collect_local(spec: Mapping[str, Any], base_dir: Path) -> dict[str, Any]:
    """Worker-only collection with overall cooperative deadline."""

    deadline = time.monotonic() + float(spec.get("timeout_seconds", 3.0))

    maximum = int(spec.get("max_file_bytes", 134217728))

    groups = {
        "repositories": _bucket(
            [_git(x, base_dir, deadline) for x in spec.get("repositories", [])]
        ),
        "inputs": _bucket([_file(x, base_dir, deadline, maximum) for x in spec.get("inputs", [])]),
        "tools": _bucket([_tool(x, deadline) for x in spec.get("tools", [])]),
    }

    declared = sum(len(spec.get(k, [])) for k in groups)

    collected = sum(sum(x["status"] == "COLLECTED" for x in groups[k]["items"]) for k in groups)

    complete = bool(declared) and declared == collected

    result: dict[str, Any] = {
        "status": "COLLECTED" if complete else "PARTIAL",
        "complete": complete,
        "contract_version": PROVENANCE_CONTRACT_VERSION,
        **groups,
    }

    result["dependency_fingerprint"] = _fingerprint(result)

    return result


def collect_provenance(spec: Mapping[str, Any] | None, *, base_dir: Path) -> dict[str, Any]:
    """Enforce hard wall-clock cap by isolating collection in a child process.

    The subprocess receives only declared paths and tool names on stdin. Raw git
    status paths and version command output never cross the worker boundary.
    """
    if spec is None:
        return _missing()

    timeout = float(spec.get("timeout_seconds", 3.0))

    try:

        request = {"spec": spec, "base_dir": str(base_dir.resolve())}

        env = os.environ.copy()

        # The worker must locate this installed/source package even if the
        # scenario changed the working directory after pytest started

        package_root = str(Path(__file__).resolve().parent.parent)

        env["PYTHONPATH"] = os.pathsep.join(filter(None, (package_root, env.get("PYTHONPATH", ""))))

        p = subprocess.run(
            [
                sys.executable,
                "-m",
                "runner.provenance_worker",
            ],
            input=json.dumps(request),
            text=True,
            capture_output=True,
            timeout=timeout + 0.5,
            check=False,
            env=env,
        )

        if p.returncode:
            return _unavilable(spec, "COLLECTOR_FAILED")

        return json.loads(p.stdout)

    except subprocess.TimeoutExpired:
        return _unavilable(spec, "TIMEOUT")

    except (OSError, ValueError, TypeError):
        return _unavilable(spec, "COLLECTOR_FAILED")
