# Device Test Runner v1.7.8 Acceptance Criteria

Use synthetic values and a temporary output directory. See the [test matrix](../test_matrix/test_matrix_v1.7.8.md) for assertions and the [verification record](../definition_of_done/definition_of_done_v1.7.8.md) for results.

| Scenario | Expected observation |
| --- | --- |
| Load an unsupported provider or extra declaration field | ConfigLoader raises SecretResolutionError |
| Omit a required source value or supply an empty or multiline string | No run files are created |
| Reference the source via an env template, use a secrets template or copy the value into variables | The runner rejects the configuration |
| Run a child with distinct source and target keys | The child sees the target only. The parent gains no target key |
| Print the value on both streams or raise a child exception containing it | Captured output contains masks. Managed logs and JSON omit the synthetic value |
| Split overlapping matches within one stream | One mask covers their union and surrounding text survives |
| Cancel a sleeping child | Cleanup writes its marker and managed files omit the value |
| Fail PREPARED or raise during execution | PREPARED failure releases the scope. The injected execution error retains its type with masked text |
| Rotate a value, then separately change a source name | Rotation preserves both configuration hashes and semantic identity. Renaming changes semantic identity |
| Inject the value into a provenance observation | The manifest shows PARTIAL and a null dependency fingerprint |
| Write the token directly to an external file | The file retains the value and policy reports not_scanned |

Acceptance covers the tested built-in paths. Worker environment isolation, arbitrary exception attributes, transformed values and unrestricted artifact publication remain outside this conclusion.
