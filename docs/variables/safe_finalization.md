# v1.7.5 Execution Reliability and Safe Finalization

## Tutorial

Run `python -m pip install pytest pyyaml` and `PYTHONPATH=. python -m pytest -q tests/` from the package root (Python 3.11+). For focused failure injection run `PYTHONPATH=. python -m pytest -v tests/test_safe_finalization.py`.

Read manifest.py, finalization.py, reporter.py, then DeviceTestRunner.run and _run_cleanup. The v1.7.4 archive already had its redaction return outside the loop; the new interval merge handles duplicate and overlapping occurrences without rescanning replacement text.

## Contract

1. Resolve config and save PREPARED before any lifecycle commands. Preparation failure propagates directly; no cleanup commands are launched because execution has not started.
2. Execute normal stages. Capture unexpected exceptions, stop the watchdog and attempt cleanup using the independent v1.6.3 cleanup token. Preserve the existing eligibility rule (global setup success enables teardown); global teardown is attempted even if teardown raises, unless cleanup timeout has expired.
3. If no infrastructure exception occurred, validate artifacts, build result, atomically save result.json, then atomically save COMPLETED. COMPLETED means reporting finished, not test passed. Cancellation, timeout and ordinary failed steps can produce COMPLETED with nonpassing result.
4. If an infrastructure exception occurs, attempt FAILED manifest with phase and exception type only. Do not return a successful result. If failure persistence also fails, the previous PREPARED file may remain. A result file may already exist if completion persistence failed; consumers must check both files.
5. A single exception is re-raised with a phase note. Multiple exceptions are grouped in chronological order using BaseExceptionGroup (automatically ExceptionGroup for ordinary exceptions). Original exception objects and tracebacks are retained. Nested cleanup groups are possible. KeyboardInterrupt is not converted to success.

## CLI integration (future v1.8)

Only return exit code 0 when run() returns a passing RunResult. A nonpassing result and infrastructure exceptions must return nonzero. Exact numeric mapping is deferred. Catch KeyboardInterrupt and BaseExceptionGroup appropriately; do not log arbitrary exception text to shared outputs without sanitization.

## Limitations

Atomic replacement is per file, not a transaction across two files. File fsync is used, but directory fsync is not; power-loss durability is not guaranteed. SIGKILL, machine loss and repeated interrupts can prevent cleanup. Unexpected exceptions do not generate a synthetic result.json. Cleanup remains best effort, and a thrown exception within a stage can skip later steps in that stage. Existing cleanup eligibility is preserved. Redaction covers literal referenced environment values in config values, not dictionary keys, transformed values, metadata, result.json or subprocess logs; it is not a secret manager. Error type/phase in manifest is intentionally less detailed than the in-memory exception. No physical device tests were performed.

## Tests

59 inherited cases plus 14 new cases: multiple, duplicate, overlapping and repeated redaction; empty value; PREPARED failure; write ordering; result failure; completion and fallback failure; simultaneous execution/cleanup errors; cancellation and injected timeout; real watchdog/subprocess timeout with cleanup marker; atomic replace failure. Verified 73 passing cases on Linux Python 3.13.5. Full external repository regression and hardware tests remain outstanding.
