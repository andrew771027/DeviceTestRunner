# Device Test Runner v1.7.7 Definition of Done

Reviewed the v1.7.6 tag through `7e6978c` on `feat/execution-provenance` using [CommitManual](../../CommitManual.md). Local evidence covers the working tree including staged changes on macOS x86_64 with Python 3.14.8.

## Verified locally

- [x] `poetry check --lock` passed. `poetry version --short`, `DeviceTestRunner.VERSION` and the generated manifest report `1.7.7`.
- [x] `poetry run pytest -q` passed all 409 cases in 53.54 seconds.
- [x] `poetry run pytest -q tests/test_unit/test_execution_provenance.py -k 'worker_failure or missing_tool'` passed four cases covering timeout, nonzero exit, malformed JSON and a missing executable.
- [x] `poetry run pytest -q tests/test_unit/test_semantic_fingerprint.py tests/test_unit/test_execution_provenance.py` passed 28 cases.
- [x] `poetry run python main.py --config configs/basic_sample.yaml` reported PASSED after three attempts each for the unstable command and CSV validation. The manifest recorded Python 3.14.8 and adb 1.0.41. Both input files reported PATH_MISSING, yielding PARTIAL and a null dependency fingerprint.
- [x] Parsed YAML, JSON and Python snippets in the README, manual and provenance guide. Checked relative file links and reviewed 273 test functions for Given/When/Then descriptions.
- [x] Loaded and ran the README and manual quick starts, then repeated with the provenance guide and manual fragments respectively, redirecting output to temporary directories. All four CLI runs passed. The first pair reported NOT_PROVIDED and the second pair COLLECTED.
- [x] Updated the [architecture](../architecture/architecture_v1.7.7.md), [test matrix](../test_matrix/test_matrix_v1.7.7.md), [acceptance criteria](../acceptance_criteria/acceptance_criteria_v1.7.7.md) and [user manual](../user_manual.md#追蹤執行依賴).

## Open items

- [ ] Exercise physical device scenarios.
- [ ] Verify remote CI and supported Python versions. Confirm the release commit, tag, build, wheel smoke test, package artifacts and GitHub Release using the [release checklist](../ci/ci_release.md).
