# Device Test Runner v1.7.5 Acceptance Criteria

Scope: Execution Reliability and Safe Finalization in the current working tree.

| Criterion | Expected behavior | Evidence |
| --- | --- | --- |
| Preparation | Save PREPARED before lifecycle commands and propagate initial save errors | Stage probe and initial write failure injection |
| Redaction | Mask all occurrences of referenced nonempty values within configuration strings and merge overlaps deterministically | Parameterized redaction checks and existing environment reference test |
| Normal finalization | Save result before COMPLETED and retain the summary status for ordinary failures, cancellations and timeouts | Disk order check, injected cancellation and real watchdog case |
| Cleanup | After execution raises, attempt eligible teardown stages under the cleanup token | Injected scenario and teardown errors plus cancellation tests |
| Error propagation | Attempt FAILED persistence with phase and type and propagate the original and subsequent exceptions | Failure injection checks status, original exception identity and omitted messages. Phase/type format verified in source |
| Storage failures | Preserve previous JSON when replacement fails. If completion and failure writes both fail, retain the saved report with PREPARED | Replacement and dual manifest failure injection |
| Compatibility | Keep manifest schema version 1 and report schema. Declare Python `>=3.11,<4.0` for exception propagation | Source and package metadata inspection plus lock validation. See the completion record for observed runtime results |

See the [test matrix](../test_matrix/test_matrix_v1.7.5.md) for test boundaries and the [completion record](../definition_of_done/definition_of_done_v1.7.5.md) for local results and open release checks.
