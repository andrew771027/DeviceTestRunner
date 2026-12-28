# Device Test Runner v1.7.8 — Secret Management

## Goal

Protect *declared* secrets for Runner-managed outputs without changing v1.7.5 safe-finalization guarantees, v1.7.6 semantic identity of legacy configurations, or v1.7.7 provenance snapshot contracts. Secrets must be transmitted to subprocesses without being interpolated into command strings, and managed text must be sanitized **before persistence**.

> Security contract: this is **best-effort redaction** of exact secret values in DTR-managed strings. It is NOT a secure sandbox for untrusted scripts, not a general DLP scanner, not a safe way to run arbitrary user-provided shell commands, and not an automatic scanner of external artifacts.

## Versioned architecture

```mermaid
flowchart TD
    YAML[YAML secrets declaration] --> Loader[ConfigLoader / schema validation]
    Loader --> Guard[Forbidden templating and literal scanning]
    Guard --> Provider[SecretProvider]
    Provider -->|missing| Abort[Safe error: no run directory or subprocess]
    Provider -->|resolved in memory| Scope[Scoped ContextVar SecretLease]
    Scope --> Prov[Provenance: source env keys omitted from worker]
    Prov --> Context[Configuration / runtime resolution]
    Context --> Prepared[PREPARED manifest: metadata only]
    Prepared --> Executor[Existing SubprocessExecutor shell=True]
    Scope -->|environment only| Executor
    Executor --> Logs[Streaming Redaction before StepLogWriter write]
    Logs --> Result[Sanitized RunResult / result.json]
    Result --> Completed[COMPLETED manifest]
    Executor --> Cleanup[Existing teardown and global teardown]
    Cleanup --> Result
```

## YAML declaration

```yaml
secrets:
  api_token:
    provider: env
    key: DTR_POWER_API_TOKEN
    target_env: POWER_API_TOKEN

# Commands must read the injected variable from their own environment.
# Do NOT write `${{ secrets.api_token }}` or `${{ env.DTR_POWER_API_TOKEN }}`.
lifecycle:
  scenario:
    steps:
      - name: read_token_inside_child
        type: command
        command: "python scripts/power_test.py"
        timeout_second: 10
```

For demonstration:

```bash
export DTR_POWER_API_TOKEN='DEMO_DTR_NOT_A_REAL_CREDENTIAL'
# Python executed by the child:
# token = os.environ['POWER_API_TOKEN']
```

**Declaration schema:** `secrets` is an optional mapping indexed by secret ID. Each declaration has exactly three fields: `provider`, `key` (source env key), `target_env` (subprocess env key). v1.7.8 supports `provider: env` and nonempty values only. Unsupported/missing/invalid values cause a `SecretResolutionError` before provenance, artifacts, or lifecycle. Duplicate/reserved target names are rejected. The source key is stripped from child env and only the target env key is injected. Other preexisting host variables are still inherited by the legacy executor.

**Provider interface:** `SecretProvider.get(key: str) -> str | None`. `EnvironmentSecretProvider` is the only YAML-selectable adapter in this release; use `DeviceTestRunner(secret_providers={...})` to supply an injectable test provider, but explicitly extending YAML provider allowlisting requires security review. No network-based provider is implemented.

## Flow & failure policy

1. `ConfigLoader.load()` validates the secret declaration schema, but does not load secret values.
2. `DeviceTestRunner.run()` refuses use of a declared secret's **source** environment variable via `${{ env.* }}` and all `${{ secrets.* }}` normal template references. It also rejects known literal secret values embedded in any config field (except the declaration itself).
3. Resolve secrets into a **scoped in-memory lease** before running provenance collection and before creating a run directory. The lease is released with `ContextVar.reset()` in `finally`, even on exception.
4. The existing Executor receives an `environment` mapping with secret **target** keys only. Secret values never appear in the executed `step.command` or as command-line arguments as a result of DTR's secret feature. **`shell=True` remains** for legacy compatibility; never interpolate secrets into command lines yourself.
5. `StepLogWriter` runs an overlap-aware incremental redactor on stdout/stderr. Both console output, `.log` files and `StepAttemptResult` strings contain redacted text. Buffering protects secret values even when readers deliver fragments at arbitrary boundaries. The writer flushes before Executor constructs `StepAttemptResult`.
6. `RunResult` is redacted again as defense in depth before calling the existing atomic `JsonReporter`.
7. The existing finalization sequence remains `PREPARED -> execute -> cleanup -> result.json -> COMPLETED`; failure paths still attempt FAILED manifest persistence and retain original exception type and identity. Text in exception `args` is redacted before re-raising for managed diagnostics.

### Persisted information

| Surface | Policy |
|---|---|
| YAML secret declaration | Secret ID, provider and source/target **names** only; never include raw value in YAML |
| `execution_manifest.json` | Safe declaration metadata (`id`, `status`, `target_env`); no secret values, no value digests |
| Source / resolved snapshot hashes | Secret declaration changes can affect hash; secret **value** changes do not. v1.7.7 legacy hashes remain identical if no secret declaration exists |
| v1.7.6 Semantic Fingerprint | Effective configuration and safe secret **references**, never secret values or secret-value hashes. Same declaration + different secret value = same semantic fingerprint |
| v1.7.7 Dependency Fingerprint | Unchanged; no secret value included by the Secret Management feature. Provenance itself may hash a file that contains embedded credentials; do not declare secret-bearing files as ordinary public provenance inputs. |
| Console / stdout / stderr / `RunResult` | Exact declared secret values masked before controlled output is stored or printed |
| `result.json` / runner JSON | Redacted before atomic serialization |
| `errors[]` in manifest | Type and phase only; never exception message |
| External script-written artifacts | **Not scanned, not redacted, not encrypted**; `RUN_ARTIFACT_DIR` is visible to scripts, which can save raw secrets there |

### Artifact ownership and access controls

Any external script can explicitly save `POWER_API_TOKEN` into a CSV, JSON, APK, screenshot, crash dump or other artifact. DTR **cannot guarantee secrecy** in those files. The creator of a test script is responsible for not including credentials; the Workstation/CI/operator is responsible for filesystem permissions, encryption at rest, limiting upload targets, retention and deletion. Do not automatically publish the entire run directory to a shared GitHub Actions artifact or external storage without checking its contents and applying appropriate access restrictions. Additional artifact scanning and storage isolation are **out of scope**.

### Fingerprint and reproducibility

A secret's presence, provider reference and target name may change the *configuration* fingerprint; **rotation of the secret value should not**. Never publish `sha256(secret)` as an identifier: low-entropy tokens are guessable offline. As a result, matching fingerprints do **not** prove that the same secret value was used. Reproduction requires authorized access to a compatible provider and correct credential permissions, and should treat secret identity/value as unverified rather than exposing it.

### Limitations and future work

- v1.7.7 inherited `shell=True`; child programs can copy secrets to files or leak them to subprocess arguments. Future versions should introduce an `argv` executor (`shell=False`), controlled env allowlisting and explicit redaction for child-created artifacts.
- Redaction matches **raw exact values only**. Encoded, hashed, transformed, split-between-stdout-and-stderr, or previously unknown secret values may evade detection. Long secrets incur bounded-lookahead latency. Binary streams and file paths are not sanitized by this stream policy.
- Arbitrary Python exceptions may include sensitive details in custom exception attributes, chained exceptions, tracebacks or objects outside `args`, which are not automatically sanitized. Do not log exception `repr` directly outside Runner control.
- Child processes inherit unrelated host environment variables; reduce this in a later isolated executor. Declared **source** env keys are removed from the child environment, but inherited env still needs review.
- Concurrent independent DTR `run()` calls are isolated via `ContextVar`, provided callers do not intentionally share execution context across threads.
- A string `secret` value is in Python process memory; secure memory wiping is not implemented and is not generally guaranteed by Python.
- Only environment provider is supported in YAML for v1.7.8. Define and threat-model other providers before implementing Vault/GCP Secret Manager/Kubernetes adapters.

## Testing

```bash
python -m pip install pytest pyyaml
PYTHONPATH=. python -m pytest -q tests/test_secret_management.py
PYTHONPATH=. python -m pytest -q tests/
```

The test suite uses **synthetic tokens**, not real credentials. It covers normal success, failures, cancellation cleanup, missing values, configuration template prohibition, overlapping/fragmented log redaction, external artifact limitation, provider adapter protocol, manifest and fingerprint stability, and v1.7.7 regression.
