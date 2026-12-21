# Device Test Runner v1.7.7 Acceptance Criteria

Use the [test matrix](../test_matrix/test_matrix_v1.7.7.md) for exact assertions and [verification record](../definition_of_done/definition_of_done_v1.7.7.md) for the environment.

| Scenario | Expected observation | Evidence |
| --- | --- | --- |
| Omit provenance | All groups report NOT_PROVIDED and no dependency fingerprint | Collector test |
| Add a declaration only | Both snapshot hashes and semantic fingerprint remain stable | Manifest comparison |
| Replace script then APK at fixed paths | Three distinct dependency values with unchanged semantic identity | Three local runs |
| Edit then commit a tracked file | Dirty flag changes at the same commit, then HEAD changes and dirty clears | Temporary Git repository |
| Declare a non-Git directory or oversized file | Item reports NOT_APPLICABLE or FILE_TOO_LARGE | Collector tests |
| Change a tool version | Only the numeric token survives and the digest changes | Synthetic executable, collector only |
| Start lifecycle | PREPARED already contains the expected input hash before stage execution | Stage wrapper |
| Exceed the worker deadline | UNAVAILABLE with TIMEOUT and no dependency digest, CSV scenario passes | Sleeping child process |
| Worker exits 7 or returns malformed JSON | All declared items report COLLECTOR_FAILED, no digest, scenario passes | Temporary worker module |
| Tool absent from PATH | TOOL_NOT_FOUND, available file retained, overall PARTIAL | Isolated PATH |
| Load normal tool names and reject invalid arguments independently | Valid version queries load and unsupported flags fail | Sample load and separate invalid path and flag cases |

## Conclusion

The local sample passed after both retry scenarios. Python and adb versions were collected. Missing script and APK inputs produced PARTIAL with a null dependency fingerprint. Physical device and release checks remain open.
