# Device Test Runner v1.7.7 — Execution Manifest

## Objective

Persist a versioned, inspectable **resolved configuration snapshot** before lifecycle command execution, and link it to the execution result. This builds on v1.7.3's schema and cross-field validation and v1.7.0–v1.7.2's variable resolution.

## Execution sequence

1. `ConfigLoader.load()` parses YAML and validates schema and cross-field references.
2. `DeviceTestRunner.run()` keeps `original_config` and snapshots environment via `StaticVariableResolver`.
3. Resolve `DeviceInfo`, bind device context, collect [declared dependencies](execution_provenance.md), allocate `run.dir`, resolve lifecycle and artifact rules.
4. `build_manifest()` serializes the original and resolved `RunnerConfig` dataclasses excluding `provenance`, masks referenced environment values, and computes canonical JSON SHA-256 fingerprints.
5. The runner attaches the dependency snapshot. `save_manifest()` writes `execution_manifest.json` atomically with status `PREPARED` **before** the first lifecycle command.
6. Run the lifecycle, stop the run watchdog and attempt cleanup.
7. If these phases return without raising, validate artifacts and save `result.json` atomically. Then save `COMPLETED` with the report status and timestamp.
8. If execution or finalization raises after preparation, attempt to save `FAILED` with `finished_at` and an `errors` array of phase and exception type pairs. Re-raise the error or raise an exception group.

## Reading manifest and report status

```mermaid
flowchart TD
    A["啟動命令前<br/>嘗試保存 PREPARED manifest"]
    A -->|保存成功| B["執行測試並嘗試清理"]
    A -->|寫入失敗| X["拋出例外，命令尚未啟動"]
    B -->|未拋出例外| C["驗證產物、建立並保存 result.json"]
    C -->|結果已保存| D["嘗試寫入 COMPLETED<br/>result_status = summary.status"]
    D -->|保存成功| K["Manifest：COMPLETED"]
    B -->|執行或清理拋出例外| E["嘗試寫入 FAILED manifest<br/>記錄例外階段與類型"]
    C -->|驗證或寫入拋出例外| E
    D -->|完成狀態寫入失敗| E
    E -->|保存成功| L["Manifest：FAILED"]
    E -->|FAILED 也寫不進去| F["磁碟上可能仍是 PREPARED"]

    C -. 保存成功後的報告內容 .-> R["result.json"]
    R --- G["summary.status<br/>PASSED／FAILED／CANCELLED／TIMED_OUT"]
    R --- H["step_results → attempt_results<br/>步驟、重試、exit code、stdout／stderr"]
    R --- I["artifact_validation_results<br/>最終產物驗證結果"]
    R --- J["cleanup_summary<br/>清理是否嘗試、逾時或失敗"]
```

| Level | Fields | What to check |
| --- | --- | --- |
| Persistence | Manifest `status` and `errors` | `PREPARED` confirms that the pre-run snapshot was saved. `COMPLETED` confirms that the report was saved. `FAILED` records an execution or finalization exception by phase and type. |
| Run outcome | Report `summary.status` or manifest `result_status` | Read the outcome for one run: `PASSED`, `FAILED`, `CANCELLED`, or `TIMED_OUT`. |
| Diagnostics | Report `step_results[].attempt_results`, `artifact_validation_results`, and `cleanup_summary` | Inspect retries and logs, final artifact validation, and whether cleanup was attempted, failed, or timed out. Retries belong to the same run. |

For example, a power measurement command can exit successfully while its required CSV fails validation. The manifest is then `COMPLETED` and the run outcome is `FAILED`. If the whole run times out and the report is saved, the manifest is `COMPLETED` and the outcome is `TIMED_OUT`. Inspect `cleanup_summary` for cleanup problems on that run.

If report saving raises, inspect the `FAILED` manifest's `errors` for the `result_finalization` phase. If the report was saved but writing `COMPLETED` raises, look for `manifest_completion`. In that case, a readable report and `result_status` can coexist with a `FAILED` manifest. The Runner propagates the exception in both cases.

## Example

```yaml
test_case:
  id: power_test
  name: Power test
  description: Demonstrate manifest
device:
  serial: "${{ env.DEVICE_SERIAL }}"
  product: pixel
  build: test
variables:
  repeat: 3
  duration: 600
  output_name: power_result.csv
retry:
  max_attempts: 1
  delay_seconds: 0
  retry_on: []
lifecycle:
  global_setup: {steps: []}
  setup: {steps: []}
  scenario:
    steps:
      - name: power_test
        type: command
        command: "python run.py --serial ${{ device.serial }} --repeat ${{ vars.repeat }}"
        timeout_second: "${{ vars.duration }}"
  teardown: {steps: []}
  global_teardown: {steps: []}
artifact:
  output_dir: ./artifacts
  validation:
    rules:
      - name: power_csv
        type: exists
        path: "${{ run.dir }}/${{ vars.output_name }}"
        required: true
```

`run.py` in this illustrative YAML is user-supplied; it is not part of this package.

## Example manifest excerpt

```json
{
  "schema_version": 1,
  "runner_version": "1.7.7",
  "status": "COMPLETED",
  "source_config_sha256": "<64 hexadecimal characters>",
  "resolved_config_sha256": "<64 hexadecimal characters>",
  "resolved_config": {
    "variables": {"repeat": 3, "duration": 600, "output_name": "power_result.csv"}
  }
}
```

Only device, lifecycle and artifact.validation are resolved by the runner; other fields retain their configured values. The actual output includes the full configuration snapshot, platform details, timestamps, and run directory. The JSON excerpt is intentionally abbreviated.

## Fingerprint semantics

- Canonical JSON serialization uses `sort_keys=True` and compact separators; hashes are SHA-256 of the **redacted** normalized config.
- The original config hash is **not a raw YAML file hash**. Formatting and comments are not captured.
- Resolved config hash includes `run.dir` in resolved artifact paths; identical scenarios in different run directories can have different resolved hashes.
- A matching hash does not establish full experiment reproducibility: device firmware, APK/script revision, SDK version, toolchain, environment, and hardware state also matter.
- Compare `semantic_fingerprint` under the same algorithm and contract version. The [semantic contract](semantic_fingerprint.md) uses unredacted effective inputs with symbolic run directory references.

## Secret handling

- Manifest redaction masks occurrences of nonempty environment values referenced by `${{ env.NAME }}` in the original config. Overlapping occurrences share one placeholder listing all matching names in sorted order, such as `[REDACTED:env.A,env.B]`.
- This is **not a secure secrets implementation**. Literal secrets, transformed secrets, other logs, command arguments, and `result.json` may still expose sensitive values.
- Do not put credentials in YAML commands or artifacts. Use an appropriate secret delivery mechanism in a later release.
- The manifest may contain device identifiers and local paths; apply suitable access controls and retention rules.

## Failure behavior and limitations

- Variable resolution errors before manifest creation prevent manifest creation.
- If the process crashes after writing the `PREPARED` manifest, it can remain `PREPARED` (rather than `FAILED`).
- A normal cancellation or timeout that returns a `RunResult` produces `COMPLETED` with its actual result status.
- Failure to save the initial `PREPARED` manifest aborts before any lifecycle command. A failed report save leads to a `FAILED` write attempt.
- If completion writing fails after saving the report, the attempted `FAILED` manifest retains `result_status`. If the failure write also raises, the last saved manifest can remain `PREPARED` even with a readable report.
- Both JSON files use a temporary file in the destination directory, file flush and fsync, then replacement. Each file is replaced independently.
- `os.replace()` provides atomic file replacement on the same filesystem, not an absolute guarantee against power-loss data loss; directory fsync is not implemented.
- Git state and file hashes require explicit declarations. Android firmware is not automatically observed.

## Tests

```bash
python -m pip install pytest pyyaml
PYTHONPATH=. python -m pytest -q tests/
```

The new tests verify end-to-end manifest creation, redaction, stable hashes, hash changes, atomic overwrite, and invalid input. Existing v1.7.3 regression tests remain included.

## Future directions

- Explicit experiment ID and schema migration
- Full secret redaction across reporter/logging/arguments
- Re-run command generation after artifact and dependency verification

See the [field reference](../user_manual.md#檢查-execution-manifest), [test matrix](../test_matrix/test_matrix_v1.7.7.md) and [local verification](../definition_of_done/definition_of_done_v1.7.7.md).
