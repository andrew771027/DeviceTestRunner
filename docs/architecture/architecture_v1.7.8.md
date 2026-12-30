# Device Test Runner v1.7.8 Architecture

[Secret management](../variables/secret_management.md) scopes credentials to a run. The [provenance collector](architecture_v1.7.7.md) runs before directory creation. The [finalization contract](architecture_v1.7.5.md) applies after PREPARED.

## Components

```mermaid
classDiagram
    class ConfigLoader {
        +load(path) RunnerConfig
    }
    class RunnerConfig {
        +dict secrets
    }
    class DeviceTestRunner {
        +run(config, cancellation_token) RunResult
        -_run_with_secret_context(config, cancellation_token) RunResult
    }
    class SecretProvider {
        <<interface>>
        +get(key) str
    }
    class SecretLease {
        +child_environment
        +source_names
        +metadata
        +redactor
    }
    ConfigLoader ..> RunnerConfig
    DeviceTestRunner ..> RunnerConfig
    DeviceTestRunner --> SecretProvider
    EnvironmentSecretProvider ..|> SecretProvider
    DeviceTestRunner ..> SecretLease
    SecretLease --> Redactor
    Redactor ..> StreamRedactor
    DeviceTestRunner --> SubprocessExecutor
    SubprocessExecutor ..> SecretLease
    SubprocessExecutor ..> StepLogWriter
    StepLogWriter --> StreamRedactor
    DeviceTestRunner --> JsonReporter
```

A provider may return None for a missing key. The optional constructor argument `secret_providers` supplies a mapping keyed by provider name. YAML validation accepts only `env`. The executor and writer read the current lease through `ACTIVE_SECRETS`. Each writer keeps separate stdout and stderr buffers.

## Run and persistence

```mermaid
sequenceDiagram
    participant C as Caller
    participant R as DeviceTestRunner
    participant S as secret_management
    participant P as provenance
    participant M as manifest
    participant E as SubprocessExecutor
    participant W as StepLogWriter
    participant J as JsonReporter
    C->>R: run(config)
    R->>S: assert_secret_source_not_interpolated
    R->>S: resolve_secrets
    alt Missing or invalid value
        R-->>C: SecretResolutionError
    else Lease returned
        R->>S: assert_secret_values_absent
        R->>S: ACTIVE_SECRETS.set(lease)
        R->>R: Resolve and bind device, check literals again
        R->>P: collect_provenance
        opt Known value detected in serialized snapshot
            R->>R: Mask values, clear digest, mark PARTIAL
        end
        R->>R: Create run directory and resolve remaining fields
        R->>M: build_manifest
        R->>R: Attach provenance and policy, mask strings
        R->>M: save_manifest(PREPARED)
        opt PREPARED saved
            loop Eligible lifecycle and cleanup attempts
                R->>E: execute
                E->>W: write_stdout / write_stderr
                E->>W: flush_pending
                E-->>R: StepAttemptResult
            end
            opt No infrastructure error
                R->>R: Validate artifacts and build RunResult
                R->>J: save
                opt Result saved
                    R->>M: save_manifest(COMPLETED)
                end
            end
            opt Accumulated infrastructure errors
                R->>M: Attempt save_manifest(FAILED)
                R->>S: sanitize_errors
                R->>R: raise_failures
            end
        end
        R->>S: ACTIVE_SECRETS.reset(token) in finally
    end
```

A failed preparation exits before lifecycle and cleanup. Once the scope is set, the outer finally also runs on preparation failure. Ordinary command failures may produce COMPLETED with a failing result.

## Compatibility and boundaries

Even an empty lease produces `secret_management.declarations: []`. Empty declarations are omitted from snapshot and semantic hash inputs. Nonempty declarations retain source names in the resolved configuration. Provider values enter the lifecycle environment independently of configuration resolution.

The worker copies the host environment. Lifecycle filtering applies only to the built-in executor. The literal checks precede final command and path resolution. The reporter serializes the result directly, so custom executors and other result fields require separate review.
