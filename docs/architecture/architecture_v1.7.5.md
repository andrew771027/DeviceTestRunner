# Device Test Runner v1.7.5 Architecture

Scope: Execution Reliability and Safe Finalization. Reviewed source 3370b7f, draft tests 9f023c0, test update 1b24d2a and the staged corrections. See the [v1.7.4 architecture](architecture_v1.7.4.md) for configuration resolution and fingerprint inputs.

## Components

```mermaid
classDiagram
    class DeviceTestRunner {
        +run(config, cancellation_token) RunResult
        -_run_cleanup(config, run_dir, step_results, run_setup_completed)
    }
    class RunTimeoutWatchdog
    class CleanupScope
    class SubprocessExecutor
    class ArtifactValidator
    class JsonReporter {
        +save(result, output_dir) Path
    }
    class ManifestFunctions {
        build_manifest(original_config, resolved_config, environment, run_dir, runner_version)
        save_manifest(manifest, run_dir) Path
        atomic_json_write(manifest, target) Path
    }
    class FinalizationFunctions {
        raise_failures(errors)
    }
    DeviceTestRunner --> RunTimeoutWatchdog
    DeviceTestRunner --> CleanupScope
    DeviceTestRunner --> SubprocessExecutor
    DeviceTestRunner --> ArtifactValidator
    DeviceTestRunner --> JsonReporter
    DeviceTestRunner --> ManifestFunctions
    DeviceTestRunner --> FinalizationFunctions
    JsonReporter --> ManifestFunctions : atomic_json_write
```

## Execution and failure flow

```mermaid
sequenceDiagram
    participant C as Caller
    participant R as DeviceTestRunner
    participant M as runner.manifest
    participant W as RunTimeoutWatchdog
    participant S as CleanupScope
    participant J as JsonReporter
    C->>R: run(config, cancellation_token)
    R->>M: build_manifest after resolution
    R->>M: save_manifest(PREPARED)
    alt Preparation write raises
        R-->>C: Propagate save error
    else PREPARED saved
        opt Run timeout configured
            R->>W: start()
        end
        R->>R: Run eligible setup and scenario stages, collect execution exception
        opt Watchdog allocated
            R->>W: stop(), collect exception if raised
        end
        R->>S: start(), collect exception if raised
        R->>R: Try eligible teardown stages with cleanup token
        R->>S: stop(), collect exception if raised
        opt No execution or cleanup exception
            R->>R: Validate artifacts and build RunResult
            R->>J: save(result, output_dir)
            J->>M: atomic_json_write for result.json
        end
        opt No accumulated exception
            R->>M: save_manifest(COMPLETED)
        end
        alt All phases return normally
            R-->>C: RunResult
        else Execution or finalization raised
            R->>M: Attempt save_manifest(FAILED)
            R->>R: raise_failures(errors), including any failure write error
            R-->>C: Original exception or exception group
        end
    end
```

Cleanup attempts `teardown` if global setup succeeded, then `global_teardown` while the independent cleanup token remains active. Each stage has its own exception handling, so a raised teardown can still allow global teardown. Step failures and token cancellation can become ordinary result statuses. Artifact validation, result construction and report saving share the `result_finalization` exception phase.

The manifest may record `execution`, `watchdog_stop`, `cleanup`, `result_finalization` or `manifest_completion` as `errors[].phase`. Cleanup subphases appear as notes on the raised exceptions. A failed `FAILED` write adds `manifest_failure` to the exceptions sent to the caller. The failure manifest stores phase and class name only. The caller still receives original exceptions and their messages. The exception helpers use `BaseException.add_note()` and exception groups. Package metadata requires Python `>=3.11,<4.0`.

Both outputs use one same-directory temporary file per write, flush and fsync the file, and use `os.replace`. Each file is replaced separately. If the final completion write fails, an independently saved report may coexist with either `FAILED` or the prior `PREPARED`. See the [manifest contract](../variables/executioin_manifest.md) and [test matrix](../test_matrix/test_matrix_v1.7.5.md).
