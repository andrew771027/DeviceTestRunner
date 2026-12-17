# Device Test Runner v1.7.7 — Execution Provenance

> **Contract v1** — Source code, unit + integration tests, and Specification by Example.
> Implementation baseline: v1.7.6 teaching ZIP previously produced in this project. The linked GitHub `main` was independently inspected: version 1.7.6, `RunnerConfig` in `runner/models.py`, `build_manifest` in `runner/manifest.py`, and the PREPARED persistence gate in `runner/runner.py`. This package is an integration reference; do not treat it as a commit already applied to GitHub.

## Motivation: config identity is not dependency identity

DTR v1.7.6 `semantic_fingerprint` describes a canonicalized test configuration. Two runs may share YAML fields, device serial, lifecycle commands and `run.dir` normalization but execute *different bytes* if the APK or script at the same path was replaced. Git HEAD can remain unchanged when working-tree files are edited. Tool versions may change independently of either.

v1.7.7 **retains**:

- `source_config_sha256`
- `resolved_config_sha256`
- `semantic_fingerprint` plus its `algorithm` and `contract_version`.

It **adds** `manifest.provenance` with Git, input file and tool observations and an independent `dependency_fingerprint` when collection is complete. The v1.7.6 canonicalization excludes only the new *observational* `RunnerConfig.provenance` declaration; earlier hash values remain consistent for the same pre-v1.7.7 configuration.

## Responsibility boundaries

```text
YAML / ConfigLoader
    ├─ Schema + Cross-field Validation
    └─ RunnerConfig (unresolved templates, provenance declaration)
        |
        v
Variable Resolver (resolve device first)
        |
        v
Provenance Collector (separate process, bounded, before run dir)
    ├─ Git commit + working-tree dirty (including untracked files)
    ├─ Script / APK SHA-256, size
    └─ Tool version (numeric normalized token only)
        |
        v
ArtifactManager creates run.dir
        |
        v
Resolve Lifecycle & Artifact → build_manifest (v1.7.6 hashes)
        |
        v
Add provenance → atomic PREPARED manifest
        |
        v
Execute → Cleanup → result.json atomic save → COMPLETED manifest
                   failure → FAILED manifest (best effort)
```

**Collection happens before run-directory creation**, so an untracked new `artifacts/run_...` directory cannot itself flip Git dirty state.

## How to declare input / tool provenance

See `configs/provenance_example.yaml`. The YAML `provenance` section is optional:

```yaml
provenance:
  timeout_seconds: 3.0
  max_file_bytes: 134217728
  repositories:
    - {id: runner_repo, path: .}
    - {id: cookbook_repo, path: ../android-cookbook}
  inputs:
    - {id: power_script, kind: script, path: scripts/power_test.py}
    - {id: apk_under_test, kind: apk, path: apks/cookbook-debug.apk}
  tools:
    - {id: python, executable: python3, args: [--version]}
    - {id: adb, executable: adb, args: [version]}
```

- `id` is unique across all groups; `[A-Za-z_][A-Za-z0-9_]*`.
- Paths are relative to the **Runner's working directory** (`Path.cwd()`), or absolute. This is **not** the YAML directory; invoke DTR from the repository root. Paths are not written to the provenance JSON.
- `inputs[].kind` is `script`, `apk`, or `file`. All three are regular-file SHA-256; kinds are labels, not parsers.
- Tool `executable` is a **bare executable name** resolved from `PATH` (no path separators). Only version inquiry tokens `--version`, `-version`, `version`, `-v`, `-V` are allowed. Tools are executed with `shell=False`. This reduces accidental arbitrary execution but does not make an untrusted PATH safe.
- No automatic shell parsing or discovery from arbitrary lifecycle commands is performed. Declare dependencies explicitly.
- `timeout_seconds` defaults to 3 s and is capped at 30 s; the outer worker has a 0.5 s process-start/transport allowance. Timeouts are best-effort for subprocess descendants (details below).
- `max_file_bytes` defaults to 128 MiB and max allowed is 1 GiB. Larger files produce `UNAVAILABLE / FILE_TOO_LARGE`; production APKs above this limit need an explicit higher setting.
- No template expansion in provenance declarations, to avoid exposing env/secret values in paths or subprocess args.

## Manifest example (illustrative; digests redacted in example)

```json
{
  "schema_version": 1,
  "runner_version": "1.7.7",
  "status": "COMPLETED",
  "semantic_fingerprint": "<existing 64 hex chars>",
  "semantic_fingerprint_algorithm": "sha256",
  "semantic_fingerprint_contract_version": 1,
  "provenance": {
    "contract_version": 1,
    "status": "COLLECTED",
    "complete": true,
    "repositories": {
      "status": "COLLECTED",
      "items": [{"id": "runner_repo", "status": "COLLECTED", "commit": "<40 or 64 hex chars>", "dirty": false}]
    },
    "inputs": {
      "status": "COLLECTED",
      "items": [{"id": "test_apk", "kind": "apk", "status": "COLLECTED", "sha256": "<64 hex chars>", "size_bytes": 1024}]
    },
    "tools": {
      "status": "COLLECTED",
      "items": [{"id": "adb", "status": "COLLECTED", "version": "1.0.41"}]
    },
    "dependency_fingerprint": {"algorithm": "sha256", "contract_version": 1, "value": "<64 hex chars>"}
  }
}
```

The example is a truncated manifest and hashes are placeholders. An actual run contains the existing resolved config and snapshot hashes as well.

## Explicit observation status contract

| Status | Meaning | Example |
|---|---|---|
| `COLLECTED` | Value obtained and normalized | SHA-256 calculated, Git commit and dirty obtained |
| `NOT_PROVIDED` | No declaration in a group or entire `provenance` missing | No `tools:` entries |
| `NOT_APPLICABLE` | Declared item exists but doesn't support requested operation | Directory is not a Git repository; input is a directory |
| `UNAVAILABLE` | Declared datum cannot be obtained | File missing, `adb` absent, Git timed out, tool version unparseable |
| `PARTIAL` | Aggregate has mixed/incomplete observations | APK available but Git missing |

`reason` is a **finite static enum-like code**, never a raw `CalledProcessError`, exception message, Git status output or tool output. Examples: `PATH_MISSING`, `NON_GIT_DIRECTORY`, `TOOL_NOT_FOUND`, `VERSION_NOT_FOUND`, `TIMEOUT`.

When **all declared** entries are `COLLECTED`, `complete=true` and `dependency_fingerprint` is a SHA-256 of canonical JSON with sorted IDs, statuses and normalized values. Otherwise it is **null**. An empty declaration is `PARTIAL` and does not assert dependency equivalence. Beware: `complete` means all **declared** items were obtained; it does not mean you declared every relevant dependency.

## Dependency Fingerprint contract v1

- SHA-256 over JSON serialized as `sort_keys=True`, `ensure_ascii=False`, compact separators, `allow_nan=False`.
- Include `contract_version=1` and sorted `repositories`, `inputs`, `tools` **items** only; no timestamps, run paths, tool binary paths, raw argv, raw stdout, Git status filenames, environment snapshots, user emails or hostnames.
- Input items include `id`, `kind`, `status`, `sha256`, `size_bytes`.
- Git items include `id`, `status`, `commit`, `dirty`. Untracked files count as dirty.
- Tool items include `id`, `status`, **numeric version token**. This cannot detect two different tools that share a version number; declare tool identity via stable IDs and add binary SHA-256 separately if needed.
- All versions are normalized to a numeric dotted token; `adb version` `1.0.41`, `python --version` `3.11.9`. Build metadata, vendor, and textual platform suffixes are **not** captured in contract v1.
- Relative files can be replaced after hashing and before command execution: this version does **not** pin file descriptors or make execution content immutable. Record this as a TOCTOU limitation.

## Ordering / failure contract

1. `ConfigLoader` rejects unsafe declarations before a run starts.
2. Resolve `device` and snapshot environment, then collect dependencies in a **separate subprocess** before creating a run directory. The collector receives declarations through stdin and returns sanitized JSON through stdout.
3. A missing tool/file/Git is **observational**, not a test failure; the Runner persists a `PARTIAL`/`UNAVAILABLE` record and proceeds unless unrelated startup fails. No silent empty values.
4. Create run directory and resolve lifecycle / artifacts; calculate **legacy** hashes and semantic fingerprint.
5. Atomically save PREPARED with provenance before starting any lifecycle command.
6. Always use v1.7.5 cleanup and finalization contract; save `result.json` before marking manifest COMPLETED. Errors produce best-effort FAILED manifest and preserve original exceptions.

Potential policy extension: `provenance.require_complete=true` to fail closed. **Not implemented in v1.7.7**.

## Security and deadline limitations

- Do not add credentials as provenance inputs. Hashed file contents can still create offline guessing or data-classification concerns; choose inputs explicitly.
- Raw stdout/stderr/exception messages are never copied to provenance. The version parser extracts only a numeric dotted token from the first 64 KiB of tool output.
- File hashing reads at most `max_file_bytes`; tool and Git calls honor the remaining deadline. Parent process kills the collector on timeout after the budget plus 0.5 s allowance.
- **Important**: The current outer `subprocess.run(... timeout=...)` terminates its direct worker process; grandchildren spawned by a version command can remain alive on some hosts. For hardened production implementation use process-group termination and OS resource restrictions. Tests verify the parent API's bounded return, not a full hostile process-tree cleanup proof.
- Time checking inside file hashing is cooperative; a blocked filesystem read remains subject to the outer process timeout.
- Git commands use `GIT_CONFIG_NOSYSTEM=1`, `GIT_CONFIG_GLOBAL=/dev/null` and do not persist filenames or commit messages. A hostile Git repository / PATH is still outside the security boundary.
- Existing `result.json` and scenario subprocess logs are **not** sanitized by this feature, consistent with v1.7.5 limitations.

## Tests and acceptance

```bash
python -m pip install -e .
python -m pytest -q tests/
python -m pytest -q tests/test_execution_provenance.py
```

- Tests create a **real** temporary Git repo and verify commit, dirty and commit-change effects.
- Tests modify script and APK bytes at unchanged paths and run the actual DeviceTestRunner twice/three times.
- Tests create fake version executables to verify normalizing version differences and dropping surrounding sensitive output.
- Tests exercise invalid declarations, non-Git directories, missing tool/version/file, file size limits, timeout, PREPARED ordering and legacy fingerprint compatibility.
- See `specs/execution_provenance.feature` for executable-style BDD scenarios (plain Gherkin specifications; not wired to Behave).

## Workstation example / limits of reproducibility

A Lab workstation may have `adb`, `fastboot`, a power script repo, a Cookbook APK and a Pixel. Record declared versions and hashes, plus existing Device Metadata and v1.7.6 semantic fingerprint. The **physical** Pixel firmware/thermal conditions and USB topology are not automatically captured in v1.7.7. Add them later in a device-state provenance collector if authorized and appropriate for the environment.
