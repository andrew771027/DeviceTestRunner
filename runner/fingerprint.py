import hashlib
import json
from dataclasses import asdict, replace
from typing import Mapping

from runner.models import RunnerConfig
from runner.variables import StaticVariableResolver

CONTRACT_VERSION = 1
ALGORITHM = "sha256"
RUN_DIR_TOKEN = "${{ run.dir }}"


class SemanticResolver(StaticVariableResolver):
    def _lookup(self, expression):
        if expression == "run.dir":
            return RUN_DIR_TOKEN
        return super()._lookup(expression)

    def resolve(self, value):
        # Caller supplies a config already validated by the normal resolver.
        if not isinstance(value, str):
            return value

        from runner.variables import EXPRESSION, FULL

        full = FULL.fullmatch(value)

        if full:
            return self._lookup(full.group(1).strip())

        return EXPRESSION.sub(lambda m: str(self._lookup(m.group(1).strip())), value)


def canonical_config(
    original: RunnerConfig, resolved: RunnerConfig, environment: Mapping[str, str]
) -> dict:

    resolver = SemanticResolver(original.variables, ".", environ=environment)

    resolver.bind_device(resolved.device)

    normalized = replace(
        resolved,
        lifecycle=resolver.resolve_dataclass(original.lifecycle),
        artifact=replace(
            resolved.artifact, validation=resolver.resolve_dataclass(original.artifact.validation)
        ),
    )

    result = asdict(normalized)
    result.pop("provenance", None)
    
    if not result.get("serects"):
        result.pop("secrets", None)
    
    return result


def semantic_fingerprint(
    original: RunnerConfig, resolved: RunnerConfig, environment: Mapping[str, str]
) -> str:
    payload = {
        "contract_version": CONTRACT_VERSION,
        "config": canonical_config(original, resolved, environment),
    }

    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")

    return hashlib.sha256(encoded).hexdigest()
