# Device Test Runner v1.7.7 Test Matrix

Working tree based on `7e6978c`, including staged validator and sample changes. Cases below are in [test_execution_provenance.py](../../tests/test_unit/test_execution_provenance.py). See [pytest techniques](../test_guide.md#v1-7-7) and [local results](../definition_of_done/definition_of_done_v1.7.7.md).

| Requirement | Test | Main assertion | Boundary |
| --- | --- | --- | --- |
| Optional declaration | `test_not_provided_is_explicit` | Overall and group statuses are NOT_PROVIDED, digest is null | None only |
| Same paths, changed bytes | `test_script_and_apk_content_changes_but_semantic_fingerprint_stays` | Three completed runs, one semantic digest, three dependency values | Synthetic files, no APK install |
| Repository changes | `test_git_commit_and_dirty_are_recorded` | Dirty state changes digest at fixed HEAD, commit restores clean state | Local Git required |
| Non-Git directory | `test_non_git_directory_is_not_applicable` | NOT_APPLICABLE and null digest | No missing Git simulation |
| Tool output | `test_tool_version_changes_and_stdout_is_sanitized` | Version changes digest, surrounding token and path absent, missing version reported | Fake tool bypasses YAML |
| File restrictions | `test_file_limit_and_non_file` | FILE_TOO_LARGE and NOT_APPLICABLE | No concurrent writes |
| Sample configuration | `test_basic_sample_loads_with_provenance_tools` | ConfigLoader accepts python3 and adb declarations | Load only |
| Declaration errors | `test_schema_rejects_unsafe_declarations` | Six configurations raise ConfigurationValidationError | Separate path and flag cases |
| Hash compatibility | `test_fingerprint_and_snapshot_hash_unchanged_when_provenance_declared` | Both snapshot hashes and semantic digest match | Direct manifest construction |
| Worker failure | `test_worker_failure_preserves_run` | TIMEOUT or COLLECTOR_FAILED for every item, null digest, COMPLETED manifest and PASSED result | Temporary child module sleeps, exits 7 or prints invalid JSON |
| Missing tool | `test_missing_tool_is_partial` | TOOL_NOT_FOUND, input still COLLECTED, overall PARTIAL and no digest | Isolated PATH |
| Persistence order | `test_prepared_is_saved_after_provenance_and_before_scenario` | APK hash present at stage entry, final manifest COMPLETED and result exists | No injected worker crash |

## Regression and gaps

Including a new dataclass field in `asdict` would change configuration identity. Excluding `provenance` from snapshot and semantic payloads preserves it. The compatibility case above guards all three digests. [Semantic tests](../../tests/test_unit/test_semantic_fingerprint.py) separately check real run directories, literal paths, retry settings and environment-derived serials.

The sample CLI run exercises retries and real version queries separately from pytest. The timeout case checks the resulting status and reason. It does not measure scheduling latency or descendant cleanup.
