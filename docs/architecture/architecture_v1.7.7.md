# Device Test Runner v1.7.7 Architecture

The runner records the inputs it can observe before creating output files. The [finalization contract](architecture_v1.7.5.md) still governs lifecycle errors and result persistence.

## Components

```mermaid
classDiagram
    class ConfigLoader {
        +load(path) RunnerConfig
    }
    class RunnerConfig {
        +dict provenance
    }
    class DeviceTestRunner {
        +run(config)
        -_run_stage()
    }
    class ArtifactManager {
        +create_run_directory()
    }
    class JsonReporter {
        +save()
    }
    ConfigLoader ..> RunnerConfig : constructs
    DeviceTestRunner ..> RunnerConfig : reads
    DeviceTestRunner --> ArtifactManager
    DeviceTestRunner --> JsonReporter
    DeviceTestRunner ..> StaticVariableResolver : binds device
```

`RunnerConfig.provenance` defaults to `None`. YAML loading checks schema and cross-field references. For tools, schema validation checks the bare executable name and the nonempty list of version arguments independently. A malformed declaration stops loading. A missing executable at collection time yields `TOOL_NOT_FOUND` and allows lifecycle execution. Direct Python construction bypasses YAML validation. The collector and manifest writer are module functions.

## Execution order

```mermaid
sequenceDiagram
    participant C as Caller
    participant R as DeviceTestRunner
    participant P as runner.provenance
    participant W as runner.provenance_worker
    participant A as ArtifactManager
    participant M as runner.manifest
    participant J as JsonReporter
    C->>R: run(config)
    R->>R: Resolve and bind device
    R->>P: collect_provenance(spec, base_dir=Path.cwd())
    alt spec is None
        P-->>R: NOT_PROVIDED
    else declaration supplied
        P->>W: JSON request on stdin
        W->>W: collect_local (Git, files, tools)
        alt valid response
            W-->>P: JSON on stdout
            P-->>R: COLLECTED or PARTIAL
        else timeout or worker failure
            P-->>R: UNAVAILABLE
        end
    end
    R->>A: create_run_directory()
    R->>R: Resolve lifecycle and validation
    R->>M: build_manifest()
    M-->>R: PREPARED
    R->>R: Attach provenance
    R->>M: save_manifest()
    alt initial save fails
        R-->>C: Raise before lifecycle
    else initial save succeeds
        R->>R: Run stages and eligible cleanup
        alt execution and finalization succeed
            R->>J: save result.json
            R->>M: save_manifest(COMPLETED)
        else execution or finalization exception
            R->>M: Attempt save_manifest(FAILED)
            R-->>C: Raise preserved errors
        end
    end
```

The worker shares a monotonic deadline across groups. The parent allows an extra 0.5 seconds for startup and transport. A worker timeout discards partial observations. Killing the worker does not guarantee descendant cleanup. Collection precedes the run timer and avoids counting the current run directory as an untracked Git change.

## Identity and compatibility

Manifest schema 1 retains the two redacted snapshot hashes. `build_manifest` removes the declaration before masking and hashing. [Semantic contract v1](../variables/semantic_fingerprint.md) also excludes it, resolves effective inputs without masking and preserves symbolic run directory references. Only `DeviceTestRunner.run` attaches observations.

[Dependency contract v1](../variables/execution_provenance.md) hashes the contract version and each group's items sorted by ID. A complete snapshot requires at least one item and success for every declared item. Compare only matching algorithms and contracts. Dirty state cannot distinguish two edits to the same checkout. File contents may change after capture. The snapshot neither pins dependencies nor changes `result.json`.
