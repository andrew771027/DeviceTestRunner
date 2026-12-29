import os
import re
from contextvars import ContextVar
from dataclasses import dataclass, fields, is_dataclass, replace
from typing import Any, Mapping, Protocol

IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
ENV_REFERENCE = re.compile(r"\$\{\{\s*env\.([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")


class SecretResolutionError(ValueError):
    """Never include a provider's raw value or original error message."""


class SecretProvider(Protocol):
    def get(self, key: str) -> str | None:
        """Return the secret value or None if the key is missing."""
        ...


class EnvironmentSecretProvider:
    def __init__(self, environ: Mapping[str, str] | None = None):
        self._environ = dict(os.environ if environ is None else environ)

    def get(self, key: str) -> str | None:
        return self._environ.get(key)


class Redactor:
    def __init__(self, values: Mapping[str, str] | None = None):
        self._values = tuple(
            sorted({v for v in (values or {}).values() if v}, key=lambda v: (-len(v), v))
        )
        self.longest = max((len(x) for x in self._values), default=0)

    def intervals(self, text: str) -> list[tuple[int, int]]:
        spans = []

        for secret in self._values:
            at = text.find(secret)

            while at != -1:
                spans.append((at, at + len(secret)))
                at = text.find(secret, at + 1)

        merged: list[list[int]] = []
        for a, b in sorted(spans):
            if merged and a < merged[-1][1]:
                merged[-1][1] = max(b, merged[-1][1])
            else:
                merged.append([a, b])

        return [(a, b) for a, b in merged]

    def text(self, value: str) -> str:
        if not self._values:
            return value

        parts, previous = [], 0

        for a, b in self.intervals(value):
            parts.extend((value[previous:a], "[REDACTED]"))
            previous = b

        parts.append(value[previous:])

        return "".join(parts)

    def tree(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.text(value)

        if isinstance(value, list):
            return [self.tree(x) for x in value]

        if isinstance(value, tuple):
            return tuple(self.tree(x) for x in value)

        if isinstance(value, dict):
            return {k: self.tree(v) for k, v in value.items()}

        if is_dataclass(value) and not isinstance(value, type):
            return replace(
                value, **{f.name: self.tree(getattr(value, f.name)) for f in fields(value)}
            )

        return value

    def stream(self):
        return StreamRedactor(self)


class StreamRedactor:
    """No plaintext secret fragment is emitted before its match can be decided.

    Holds back the last (longest secret length - 1) characters of input. If a
    complete overlapping match crosses that cutoff, holds the whole interval.
    """

    def __init__(self, redactor: Redactor):
        self.redactor = redactor
        self.pending = ""

    def feed(self, chunk: str) -> str:
        if not self.redactor.longest:
            return chunk

        self.pending += chunk
        cutoff = max(0, len(self.pending) - self.redactor.longest + 1)

        for a, b in self.redactor.intervals(self.pending):
            if a < cutoff < b:
                cutoff = a
                break

        ready, self.pending = self.pending[:cutoff], self.pending[cutoff:]
        return self.redactor.text(ready)

    def finish(self) -> str:
        remaining, self.pending = self.pending, ""
        return self.redactor.text(remaining)


@dataclass(frozen=True, repr=False)
class SecretLease:
    child_environment: Mapping[str, str]
    source_names: frozenset[str]
    redactor: Redactor
    metadata: tuple[dict[str, str], ...]

    def __repr__(self):
        return "SecretLease([REDACTED])"


ACTIVE_SECRETS: ContextVar[SecretLease | None] = ContextVar("dtr_secrets", default=None)


def validate_secret_config(raw: Any) -> None:
    if raw is None:
        return

    if not isinstance(raw, dict):
        raise SecretResolutionError("secrets must be a mapping")

    targets: set[str] = set()
    for name, spec in raw.items():
        if not isinstance(name, str) or not IDENT.fullmatch(name):
            raise SecretResolutionError("invalid secret declaration name")

        if not isinstance(spec, dict) or set(spec) != {"provider", "key", "target_env"}:
            raise SecretResolutionError(f"invalid declaration for secret {name}")

        if spec["provider"] != "env":
            raise SecretResolutionError(f"unsupported secret provider for {name}")

        if any(
            not isinstance(spec[k], str) or not IDENT.fullmatch(spec[k])
            for k in ("key", "target_env")
        ):
            raise SecretResolutionError(f"invalid key or environment target for {name}")

        if spec["target_env"] in targets or spec["target_env"] in (
            "RUN_ARTIFACT_DIR",
            "DEVICE_TEST_RUNNER_ROOT",
        ):
            raise SecretResolutionError(f"duplicate/reserved secret target for {name}")

        targets.add(spec["target_env"])


def assert_secret_source_not_interpolated(
    config: Any, declarations: Mapping[str, Any] | None
) -> None:
    """Reject secret source env interpolation and direct secret expressions in config.

    The source key may be present elsewhere in the configuration as a harmless
    literal; only template references are blocked.
    """

    if not declarations:
        return

    sources = {spec["key"] for spec in declarations.values()}

    def walk(value: Any):
        if is_dataclass(value) and not isinstance(value, type):
            for f in fields(value):
                if f.name != "secrets":
                    walk(getattr(value, f.name))

        elif isinstance(value, dict):
            for x in value.values():
                walk(x)

        elif isinstance(value, (list, tuple)):
            for x in value:
                walk(x)

        elif isinstance(value, str):
            if "${{ secrets." in value or any(
                m.group(1) in sources for m in ENV_REFERENCE.finditer(value)
            ):
                raise SecretResolutionError(
                    "secret references are forbidden in normal configuration templates"
                )

    walk(config)


def resolve_secrets(
    declarations: Mapping[str, Any] | None,
    providers: Mapping[str, SecretProvider] | None = None,
) -> SecretLease:

    validate_secret_config(declarations)

    configured = dict(providers or {"env": EnvironmentSecretProvider()})

    env, sources, known, metadata = {}, set(), {}, []

    for name, spec in (declarations or {}).items():
        provider = configured.get(spec["provider"])

        if provider is None:
            raise SecretResolutionError(f"provider unavailable for secret {name}")

        try:

            value = provider.get(spec["key"])

        except Exception:
            raise SecretResolutionError(f"provider retrieval failed for secret {name}") from None

        if (
            value is None
            or not isinstance(value, str)
            or not value
            or any(c in value for c in ("\x00", "\r", "\n"))
        ):
            raise SecretResolutionError(f"secret {name} is missing or invalid")

        env[spec["target_env"]] = value

        sources.add(spec["key"])

        known[name] = value

        metadata.append({"id": name, "status": "INJECTED", "target_env": spec["target_env"]})

    return SecretLease(env, frozenset(sources), Redactor(known), tuple(metadata))


def assert_secret_values_absent(config: Any, lease: SecretLease) -> None:
    """Prevent deterministic fingerprints and snapshots from hashing secret literals.

    This does not detect transformed, encoded or previously unknown secrets.
    """

    if not lease.redactor.longest:
        return

    def walk(value: Any):
        if is_dataclass(value) and not isinstance(value, type):
            for f in fields(value):
                if f.name != "secrets":
                    walk(getattr(value, f.name))

        elif isinstance(value, dict):
            for x in value.values():
                walk(x)

        elif isinstance(value, (list, tuple)):
            for x in value:
                walk(x)

        elif isinstance(value, str):
            if lease.redactor.intervals(value):
                raise SecretResolutionError(
                    "secret literal in configuration; use child environment injection"
                )

    walk(config)


def sanitize_errors(errors: list[tuple[str, BaseException]], lease: SecretLease | None) -> None:
    """Sanitize messages while retaining v1.7.5 exception objects and types.

    Arbitrary third-party exception attributes and nested causes are out of scope.
    """

    if lease is None:
        return

    for _, exc in errors:
        try:
            exc.args = tuple(lease.redactor.tree(x) for x in exc.args)

        except Exception:
            # Never replace or swallow a primary failure during finalization.
            pass
