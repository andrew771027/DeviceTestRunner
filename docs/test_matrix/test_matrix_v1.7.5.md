# Device Test Runner v1.7.5 Test Matrix

Scope: Execution Reliability and Safe Finalization. Source 3370b7f, draft tests 9f023c0, update 1b24d2a and test descriptions in 8d04707. See [pytest techniques](../test_guide.md#v1-7-5) and the [local verification record](../definition_of_done/definition_of_done_v1.7.5.md).

## Requirement coverage

`tests/test_unit/test_safe_finalization.py` defines nine test functions that collect 14 cases.

| Requirement | Test function | Direct assertion |
| --- | --- | --- |
| Mask multiple candidates | `test_redaction` | Exact nested output for distinct and repeated matches, shared values, overlapping values, self-overlap and empty values across five cases |
| Prepare before lifecycle | `test_prepared_failure_blocks_all_commands` | Injected initial save error reaches the caller before any stage is called |
| Order output writes | `test_order` | Stages see a persisted PREPARED manifest and the completion write sees readable PASSED report JSON |
| Handle reporter errors | `test_result_write_failure` | Injected reporter error propagates and manifest is FAILED |
| Handle two manifest write errors | `test_completion_write_failure` | Two exceptions are grouped and PREPARED remains on disk alongside a report file |
| Preserve execution and cleanup errors | `test_execution_and_cleanup_errors` | Original exception objects survive in order, global teardown follows the raising teardown, and persisted FAILED JSON omits both example messages |
| Finalize cancellation | `test_cancelled_cleanup` | Injected USER_REQUEST and RUN_TIMEOUT each use an active cleanup token in both teardown stages, then record COMPLETED and the returned status |
| Run the watchdog locally | `test_real_watchdog_timeout` | A real sleeping subprocess triggers timeout metadata and real global teardown creates a marker before COMPLETED is checked |
| Preserve prior JSON on replacement failure | `test_atomic_replace_failure_preserves_old_file` | Injected `os.replace` failure preserves prior content and removes the temporary file |

## Corrections and limitations

The previous redaction loop returned after one candidate. Searching the original string for all matches and merging overlapping spans also avoids one replacement interfering with another. The parameterized redaction case checks exact output. Existing manifest tests still cover environment reference discovery, canonical hashes and saved snapshots. The new redaction test calls the helper directly.

The failure-injection tests isolate stage and persistence failures with monkeypatches. They do not assert the exact persisted phase/type fields or exercise a completion-write error followed by a successful FAILED write. Watchdog stop and cleanup scope start/stop exceptions, file fsync errors, and interrupted-process recovery have no dedicated cases here. The real watchdog case uses a local Python process. OS signal handling, device hardware, other host platforms and release workflows are outside that case.

Commit 8d04707 adds Given/When/Then descriptions to the nine functions. The [CI unit matrix](../ci/ci_matrix_testing.md) schedules this module on Python 3.11–3.14. See the completion record for the environments actually verified.
