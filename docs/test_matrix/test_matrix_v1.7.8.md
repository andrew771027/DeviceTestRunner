# Device Test Runner v1.7.8 Test Matrix

Cases in [test_secret_management.py](../../tests/test_unit/test_secret_management.py) on the working tree based on `a3e6321`. See [pytest techniques](../test_guide.md#v1-7-8) and [verification](../definition_of_done/definition_of_done_v1.7.8.md).

| Test | Risk or input | Exercise | Main assertion | Boundary |
| --- | --- | --- | --- | --- |
| `test_normal_run_injects_value_and_redacts_every_managed_output` | a declared token | a child prints it on both streams | attempts contain masks and managed files omit the token | Synthetic token |
| `test_failing_command_execption_diagnostics_are_redacted` | a child that raises with the token | the command fails | stderr contains a mask and managed files omit the token | Child traceback only |
| `test_cancellation_runs_cleanup_and_redacts` | a sleeping child and cleanup marker | a timer requests cancellation | cleanup writes the marker and managed files omit the token | Cooperative cancellation |
| `test_prepared_failure_does_not_leak_scope` | a failing manifest writer | PREPARED raises OSError | the scope resets and no stdout log appears | Injected failure |
| `test_missing_secret_fails_before_any_directory_or_provenance` | an unset source key | the runner resolves the token | resolution fails and the output tree stays empty | Worker calls unobserved |
| `test_external_artifact_is_not_scanned` | a script writing external.txt | the run finishes | the file retains plaintext and policy reports not_scanned | One external file |
| `test_secret_value_change_does_not_change_fingerprints` | a fixed declaration | two runs use different values | both snapshot hashes and semantic identity match | No dependency comparison |
| `test_secret_declaration_changes_fingerprint` | a loaded declaration | only its source key changes | the semantic fingerprint changes | Direct API |
| `test_environment_secret_template_is_rejected` | a declared source key | a template references that environment key | the runner rejects interpolation | One spelling |
| `test_direct_secret_expression_is_rejected` | a declared token | a secrets template references it | the runner rejects interpolation | One spelling |
| `test_source_key_removed_from_child_environment` | distinct source and target names | a child checks its environment | the target is populated and the source absent | Lifecycle only |
| `test_invalid_secret_never_written` | an empty or multiline value | the runner resolves it | resolution fails without run files | LF repeated, no CR or NUL |
| `test_unsafe_secret_schema_is_rejected` | an invalid key, target, provider or extra field | the loader validates YAML | it raises SecretResolutionError | No duplicate target case |
| `test_provider_protocol_allows_future_adapter` | a fake provider | resolve_secrets retrieves its value | the target receives it and lease repr hides it | In memory only |
| `test_stream_redactor_split_and_overlap` | two overlapping tokens | three chunks are fed and flushed | one mask replaces the union | Single stream |
| `test_stream_redactor_keeps_distinct_values_and_repeats` | two distinct tokens | one occurs twice in a chunk | three masks preserve spacing | Single chunk |
| `test_literal_secret_not_allowed_in_variables_or_snapshots` | a token copied into variables | the runner checks the configuration | a literal error stops execution | Raw value |
| `test_arbitrary_execution_failure_message_is_sanitized` | an executor raising with a token | the runner propagates RuntimeError | the message reads fault:[REDACTED] | Simple exception args |
| `test_provenance_accidental_secret_disables_dependency_fingerprint` | a collector returning a token | the runner writes the manifest | provenance is PARTIAL with no digest or exposed token | Injected snapshot |
