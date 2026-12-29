import hashlib
import json
import os
import platform
import re
import tempfile
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from runner.fingerprint import ALGORITHM, CONTRACT_VERSION, semantic_fingerprint
from runner.models import RunnerConfig

SCHEMA_VERSION = 1


def _canonical(value: Any) -> bytes:
    """Serialize a value to stable UTF-8 JSON bytes for fingerprinting."""
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")


def _redact(value: Any, environment: Mapping[str, str]) -> Any:
    """Mask nonempty environment values in strings nested in dicts and lists.

    Each overlapping region gets one placeholder listing the matching variable
    names. Literal secrets and transformed values may remain.
    """
    if isinstance(value, dict):
        return {k: _redact(v, environment) for k, v in value.items()}

    if isinstance(value, list):
        return [_redact(v, environment) for v in value]

    if isinstance(value, str):
        spans = []
        for key, val in sorted(environment.items()):
            if not val:
                continue
            start = value.find(val)
            while start != -1:
                spans.append((start, start + len(val), key))
                start = value.find(val, start + 1)
        merged = []
        for start, end, key in sorted(spans):
            if merged and start < merged[-1][1]:
                old_start, old_end, keys = merged[-1]
                merged[-1] = (old_start, max(end, old_end), keys | {key})
            else:
                merged.append((start, end, {key}))
        parts = []
        cursor = 0
        for start, end, keys in merged:
            parts.extend(
                (
                    value[cursor:start],
                    "[REDACTED:env." + ",env.".join(sorted(keys)) + "]",
                )
            )
            cursor = end
        return "".join(parts) + value[cursor:]
    return value


def build_manifest(
    *,
    original_config: Any,
    resolved_config: Any,
    environment: Mapping[str, str],
    run_dir: Path,
    runner_version: str,
) -> dict[str, Any]:
    """Build the PREPARED execution manifest from two dataclass configs.

    The original config identifies environment references. Both configs are
    masked for the snapshot hashes, and the manifest includes the masked resolved
    snapshot. RunnerConfig semantic fingerprints use the effective inputs.
    Raise TypeError if either config is not a dataclass.
    """
    if not is_dataclass(original_config) or not is_dataclass(resolved_config):
        raise TypeError("manifest requires dataclass configs")

    original = asdict(original_config)

    resolved = asdict(resolved_config)

    original.pop("provenance", None)

    # Legacy snapshot hashes.
    if not original.get("secrets"):
        original.pop("secrets", None)

    resolved.pop("provenance", None)

    if not resolved.get("secrets"):
        resolved.pop("secrets", None)

    # Never persist the environment itself; only scrub known values.
    # Only values of referenced env variables are candidates for masking.

    expressions = re.findall(
        r"\$\{\{\s*env\.([A-Za-z_][A-Za-z0-9_]*)\s*\}\}",
        json.dumps(
            original,
            ensure_ascii=False,
            default=str,
        ),
    )

    referenced_env = {name: environment[name] for name in expressions if name in environment}

    safe_original = _redact(original, referenced_env)

    safe_resolved = _redact(resolved, referenced_env)

    resolved_hash = hashlib.sha256(_canonical(safe_resolved)).hexdigest()
    fingerprint = resolved_hash
    if isinstance(original_config, RunnerConfig) and isinstance(resolved_config, RunnerConfig):
        fingerprint = semantic_fingerprint(original_config, resolved_config, environment)

    return {
        "schema_version": SCHEMA_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "runner_version": runner_version,
        "python_version": platform.python_version(),
        "platform": {
            "system": platform.system(),
            "machine": platform.machine(),
        },
        "run_dir": str(run_dir.resolve()),
        "source_config_sha256": hashlib.sha256(_canonical(safe_original)).hexdigest(),
        "resolved_config_sha256": resolved_hash,
        "resolved_config": safe_resolved,
        "semantic_fingerprint": fingerprint,
        "semantic_fingerprint_algorithm": ALGORITHM,
        "semantic_fingerprint_contract_version": CONTRACT_VERSION,
        "status": "PREPARED",
        "notes": [
            "Hashes cover redacted canonical config, not raw YAML bytes.",
            "Manifest is diagnostic; secrets in literal commands cannot be detected.",
        ],
    }


def save_manifest(manifest: dict[str, Any], run_dir: Path) -> Path:
    """Atomically write execution_manifest.json in run_dir and return its path."""
    return atomic_json_write(manifest, Path(run_dir) / "execution_manifest.json")


def atomic_json_write(manifest: dict[str, Any], target: Path) -> Path:
    """Atomically write JSON to target and return its path.

    Flush and sync a temporary file in the target directory before replacing
    the target. Remove the temporary file if writing or replacing fails.
    """
    run_dir = target.parent
    temp_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=run_dir,
            prefix=".manifest-",
            suffix=".tmp",
            delete=False,
        ) as f:
            temp_name = f.name
            json.dump(manifest, f, indent=2, ensure_ascii=False, sort_keys=True)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp_name, target)
        return target
    finally:
        if temp_name and os.path.exists(temp_name):
            os.unlink(temp_name)
