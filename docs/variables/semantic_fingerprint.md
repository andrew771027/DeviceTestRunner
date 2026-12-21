# v1.7.6 Semantic Fingerprint

In v1.7.7 the optional [provenance declaration](execution_provenance.md) is excluded from the configuration digests. The original v1.7.6 contract follows.

## Contract v1

SHA-256 over UTF-8 JSON of `{contract_version: 1, config: ...}`. Sort mapping keys recursively, compact separators, preserve Unicode and list order, reject non-finite floats. No shell parsing, path normalization, or numeric coercion. All RunnerConfig fields are included, even descriptive metadata and unused variables (conservative configuration identity, not behavioral equivalence).

Only explicit `run.dir` expressions in lifecycle commands and artifact rule paths are rendered symbolically. Resolve other expressions with the same environment snapshot and bound device. Literal paths, input paths, output root, relative suffixes, device metadata, timeout, retry and validation rules remain significant. Runtime manifest metadata (timestamps, status, generated directory, runner/platform version) is not part of the payload. Device serial is not intended to reference run.dir; the existing resolver's device-phase behavior is unchanged.

## Integration

`runner/fingerprint.py` constructs a separate canonical model; the real execution config is unchanged. `build_manifest` adds semantic_fingerprint, semantic_fingerprint_algorithm and semantic_fingerprint_contract_version before the existing PREPARED persistence gate. Existing source_config_sha256 and resolved_config_sha256 remain unchanged and schema_version stays 1 (additive fields). Compare fingerprints only under the same algorithm and contract version.

## Security and scope

The new digest covers unredacted effective inputs so environment changes remain distinguishable. The canonical payload is not persisted. SHA-256 is not a secret protection mechanism: low-entropy values may be guessed by hashing candidates. Restrict manifest access; do not use secrets in config. Existing snapshot redaction remains unchanged. The fingerprint does not cover script/APK contents, implicit shell environment, actual firmware or host state. It cannot guarantee identical experiment results. Template tokens supplied literally by external inputs may be ambiguous; avoid them. A stricter provenance-aware structured token contract is a future improvement.

## Tests

From repository root: `PYTHONPATH=. python -m pytest -q tests/` (pytest and PyYAML required). Includes two real subprocess runs, differing snapshot hashes, stable semantic identity, input/output path differences, timeout, retry, device environment and mapping order. Existing safe-finalization tests retained. Linux validation only; no physical device required.
