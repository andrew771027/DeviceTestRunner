import json
import os
import shlex
import sys
import threading
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from runner.artifact import ArtifactManager
from runner.artifact_validator import ArtifactValidator
from runner.cancellation import CancellationToken
from runner.config import ConfigLoader
from runner.executor import SubprocessExecutor
from runner.failure import FailureClassifier
from runner.fingerprint import semantic_fingerprint
from runner.process import ProcessTerminator
from runner.reporter import JsonReporter
from runner.runner import DeviceTestRunner
from runner.secret_management import (
    ACTIVE_SECRETS,
    Redactor,
    SecretResolutionError,
    resolve_secrets,
)

SECRET = "DEMO_DTR_176=8_Aa92Z_UNIQUE"

PROJECT_ROOT = Path(__file__).resolve().parent


def write_yaml(
    tmp_path,
    *,
    command=None,
    timeout="${{ vars.test_duration }}",
    path="${{ run.dir }}/${{ vars.output_name }}",
    variables=None,
):

    if variables is None:
        variables = {
            "repeat": 3,
            "test_duration": 5,
            "output_name": "power_result.csv",
        }

    if command is None:
        script = (
            "import csv,os,sys,pathlib;"
            "p=pathlib.Path(os.environ['RUN_ARTIFACT_DIR'])/sys.argv[1];"
            "f=p.open('w',newline='',encoding='utf-8');"
            "w=csv.writer(f);w.writerow(['repeat']);"
            "w.writerows([[i] for i in range(int(sys.argv[2]))]);f.close()"
        )

        command = (
            f"{shlex.quote(sys.executable)} -c {shlex.quote(script)}"
            " '${{ vars.output_name }}' '${{ vars.repeat }}'"
        )

    raw = {
        "test_case": {
            "id": "static_vars",
            "name": "static_vars",
            "description": "integration",
        },
        "device": {
            "serial": "device_001",
            "product": "pixel",
            "build": "test",
        },
        "variables": variables,
        "retry": {
            "max_attempts": 1,
            "delay_seconds": 0,
            "retry_on": [],
        },
        "lifecycle": {
            stage: {"steps": []}
            for stage in (
                "global_setup",
                "setup",
                "scenario",
                "teardown",
                "global_teardown",
            )
        },
        "artifact": {
            "output_dir": str(tmp_path / "runs"),
            "validation": {
                "rules": [
                    {
                        "name": "power_csv",
                        "type": "csv_content",
                        "path": path,
                        "required": True,
                        "required_columns": ["repeat"],
                        "min_rows": 3,
                    },
                ],
            },
        },
    }

    raw["lifecycle"]["scenario"]["steps"] = [
        {
            "name": "write_csv",
            "type": "command",
            "command": command,
            "timeout_second": timeout,
        },
    ]

    file = tmp_path / "sample.yml"

    file.write_text(
        yaml.safe_dump(raw),
        encoding="utf-8",
    )

    return file


def configured(tmp_path, *, command, cleanup=None, declaration=None, artifact_rule=False):
    p = write_yaml(tmp_path, command=command)

    raw = yaml.safe_load(p.read_text())

    raw["secrets"] = (
        declaration
        if declaration is not None
        else {
            "api_token": {
                "provider": "env",
                "key": "DTR_TEST_SOURCE",
                "target_env": "APP_TOKEN",
            }
        }
    )

    if cleanup:
        raw["lifecycle"]["global_teardown"]["steps"] = [
            {
                "name": "cleanup",
                "type": "command",
                "command": cleanup,
                "timeout_second": 5,
            }
        ]

    if not artifact_rule:
        raw["artifact"]["validation"]["rules"] = []

    p.write_text(yaml.safe_dump(raw))

    return ConfigLoader().load(str(p))


def script(tmp_path, *, mode="success"):
    p = tmp_path / "emit_secret.py"

    p.write_text(
        """import os,sys,time,pathlib
x=os.environ['APP_TOKEN']
print('OUT:' + x,flush=True)
print('ERR:' + x,file=sys.stderr,flush=True)
if len(sys.argv)>1 and sys.argv[1] == 'artifact':
    (pathlib.Path(os.environ['RUN_ARTIFACT_DIR'])/'external.txt').write_text(x)
if len(sys.argv)>1 and sys.argv[1] == 'fail':
    raise RuntimeError('diagnostic:' + x)
if len(sys.argv)>1 and sys.argv[1] == 'sleep':
    time.sleep(8)
"""
    )

    return f"{shlex.quote(sys.executable)} {shlex.quote(str(p))} {mode}"


def managed_texts(result):
    folder = Path(result.artifact_dir)

    return [
        (p.name, p.read_text())
        for p in folder.rglob("*")
        if p.is_file() and p.suffix in (".json", ".log")
    ]


def test_normal_run_injects_value_and_redacts_every_managed_output(tmp_path, monkeypatch, capsys):
    """
    Given a declared token
    When a child prints it on both streams
    Then attempts contain masks and managed files omit the token
    """
    monkeypatch.setenv("DTR_TEST_SOURCE", SECRET)

    config = configured(tmp_path, command=script(tmp_path))

    runner = DeviceTestRunner(
        executor=SubprocessExecutor(
            project_directory=PROJECT_ROOT,
            failure_classifier=FailureClassifier(),
            process_terminator=ProcessTerminator(),
        ),
        artifact_manager=ArtifactManager(output_dir=config.artifact.output_dir),
        artifact_validator=ArtifactValidator(),
        failure_classifier=FailureClassifier(),
        reporter=JsonReporter(),
    )

    runner.show_console = True

    result = runner.run(config)

    assert result.passed
    assert "[REDACTED]" in result.step_results[0].attempt_results[0].stdout
    assert "[REDACTED]" in result.step_results[0].attempt_results[0].stderr
    assert SECRET not in repr(result)
    assert SECRET not in capsys.readouterr().out

    for name, content in managed_texts(result):
        assert SECRET not in content, name

    manifest = json.loads((Path(result.artifact_dir) / "execution_manifest.json").read_text())

    assert manifest["secret_management"]["declarations"] == [
        {
            "id": "api_token",
            "status": "INJECTED",
            "target_env": "APP_TOKEN",
        }
    ]

    assert manifest["status"] == "COMPLETED"
    assert "DTR_TEST_SOURCE" not in json.dumps(manifest["secret_management"])
    assert os.getenv("APP_TOKEN") is None
    assert ACTIVE_SECRETS.get() is None


def test_failing_command_execption_diagnostics_are_redacted(tmp_path, monkeypatch):
    """
    Given a child that raises with the token
    When the command fails
    Then stderr contains a mask and managed files omit the token
    """
    monkeypatch.setenv("DTR_TEST_SOURCE", SECRET)

    config = configured(tmp_path, command=script(tmp_path, mode="fail"))

    runner = DeviceTestRunner(
        executor=SubprocessExecutor(
            project_directory=PROJECT_ROOT,
            failure_classifier=FailureClassifier(),
            process_terminator=ProcessTerminator(),
        ),
        artifact_manager=ArtifactManager(output_dir=config.artifact.output_dir),
        artifact_validator=ArtifactValidator(),
        failure_classifier=FailureClassifier(),
        reporter=JsonReporter(),
    )

    result = runner.run(config)

    for _, content in managed_texts(result):
        assert SECRET not in content

    assert "[REDACTED]" in result.step_results[0].attempt_results[0].stderr


def test_cancellation_runs_cleanup_and_redacts(tmp_path, monkeypatch):
    """
    Given a sleeping child and cleanup marker
    When a timer requests cancellation
    Then cleanup writes the marker and managed files omit the token
    """
    monkeypatch.setenv("DTR_TEST_SOURCE", SECRET)

    main = script(tmp_path, mode="sleep")

    marker = tmp_path / "cleanup.done"

    cleanup_code = "from pathlib import Path; import sys; Path(sys.argv[1]).write_text('ok')"
    cleanup = shlex.join([sys.executable, "-c", cleanup_code, str(marker)])

    config = configured(tmp_path, command=main, cleanup=cleanup)

    runner = DeviceTestRunner(
        executor=SubprocessExecutor(
            project_directory=PROJECT_ROOT,
            failure_classifier=FailureClassifier(),
            process_terminator=ProcessTerminator(),
        ),
        artifact_manager=ArtifactManager(output_dir=config.artifact.output_dir),
        artifact_validator=ArtifactValidator(),
        failure_classifier=FailureClassifier(),
        reporter=JsonReporter(),
    )

    token = CancellationToken()

    timer = threading.Timer(0.35, token.cancel)

    timer.start()

    try:

        result = runner.run(config, cancellation_token=token)

    finally:

        timer.join()

    assert result.summary.status != "PASSED"
    assert marker.read_text() == "ok"

    for _, content in managed_texts(result):
        assert SECRET not in content


def test_prepared_failure_does_not_leak_scope(tmp_path, monkeypatch):
    """
    Given a failing manifest writer
    When PREPARED raises OSError
    Then the scope resets and no stdout log appears
    """
    monkeypatch.setenv("DTR_TEST_SOURCE", SECRET)

    config = configured(tmp_path, command=script(tmp_path))

    from runner import runner as module

    def fail(*_a, **_k):
        raise OSError("simulated write error")

    monkeypatch.setattr(module, "save_manifest", fail)

    runner = DeviceTestRunner(
        executor=SubprocessExecutor(
            project_directory=PROJECT_ROOT,
            failure_classifier=FailureClassifier(),
            process_terminator=ProcessTerminator(),
        ),
        artifact_manager=ArtifactManager(output_dir=config.artifact.output_dir),
        artifact_validator=ArtifactValidator(),
        failure_classifier=FailureClassifier(),
        reporter=JsonReporter(),
    )

    with pytest.raises(OSError, match="simulated write error"):
        runner.run(config)

    assert ACTIVE_SECRETS.get() is None
    assert not list((tmp_path / "runs").rglob("*.stdout.log"))


def test_missing_secret_fails_before_any_directory_or_provenance(tmp_path, monkeypatch):
    """
    Given an unset source key
    When the runner resolves the token
    Then resolution fails and the output tree stays empty
    """
    monkeypatch.delenv("DTR_TEST_SOURCE", raising=False)

    config = configured(tmp_path, command="echo safe")

    runner = DeviceTestRunner(
        executor=SubprocessExecutor(
            project_directory=PROJECT_ROOT,
            failure_classifier=FailureClassifier(),
            process_terminator=ProcessTerminator(),
        ),
        artifact_manager=ArtifactManager(output_dir=config.artifact.output_dir),
        artifact_validator=ArtifactValidator(),
        failure_classifier=FailureClassifier(),
        reporter=JsonReporter(),
    )

    with pytest.raises(SecretResolutionError, match="api_token"):
        runner.run(config)

    assert not list((tmp_path / "runs").rglob("*"))


def test_external_artifact_is_not_scanned(tmp_path, monkeypatch):
    """
    Given a script writing external.txt
    When the run finishes
    Then the file retains plaintext and policy reports not_scanned
    """
    monkeypatch.setenv("DTR_TEST_SOURCE", SECRET)

    config = configured(tmp_path, command=script(tmp_path, mode="artifact"))

    runner = DeviceTestRunner(
        executor=SubprocessExecutor(
            project_directory=PROJECT_ROOT,
            failure_classifier=FailureClassifier(),
            process_terminator=ProcessTerminator(),
        ),
        artifact_manager=ArtifactManager(output_dir=config.artifact.output_dir),
        artifact_validator=ArtifactValidator(),
        failure_classifier=FailureClassifier(),
        reporter=JsonReporter(),
    )

    result = runner.run(config)

    assert Path(result.artifact_dir, "external.txt").read_text() == SECRET

    manifest = json.loads((Path(result.artifact_dir) / "execution_manifest.json").read_text())

    assert manifest["secret_management"]["external_artifacts"] == "not_scanned"


def test_secret_value_change_does_not_change_fingerprints(tmp_path, monkeypatch):
    """
    Given a fixed declaration
    When two runs use different values
    Then both snapshot hashes and semantic identity match
    """
    config = configured(tmp_path, command=script(tmp_path))

    monkeypatch.setenv("DTR_TEST_SOURCE", SECRET)

    runner = DeviceTestRunner(
        executor=SubprocessExecutor(
            project_directory=PROJECT_ROOT,
            failure_classifier=FailureClassifier(),
            process_terminator=ProcessTerminator(),
        ),
        artifact_manager=ArtifactManager(output_dir=config.artifact.output_dir),
        artifact_validator=ArtifactValidator(),
        failure_classifier=FailureClassifier(),
        reporter=JsonReporter(),
    )

    a = runner.run(config)

    monkeypatch.setenv("DTR_TEST_SOURCE", "DEMO_DTR_178_DIFFERENT")

    b = runner.run(config)

    def man(r):
        return json.loads((Path(r.artifact_dir) / "execution_manifest.json").read_text())

    x, y = man(a), man(b)

    assert x["semantic_fingerprint"] == y["semantic_fingerprint"]
    assert x["source_config_sha256"] == y["source_config_sha256"]
    assert x["resolved_config_sha256"] == y["resolved_config_sha256"]
    assert SECRET not in json.dumps(x)
    assert "DEMO_DTR_178_DIFFERENT" not in json.dumps(y)


def test_secret_declaration_changes_fingerprint(tmp_path):
    """
    Given a loaded declaration
    When only its source key changes
    Then the semantic fingerprint changes
    """
    base = configured(tmp_path, command="echo safe")

    altered = replace(
        base,
        secrets={
            "api_token": {
                "provider": "env",
                "key": "DTR_OTHER",
                "target_env": "APP_TOKEN",
            }
        },
    )

    assert semantic_fingerprint(base, base, {}) != semantic_fingerprint(altered, altered, {})


def test_environment_secret_template_is_rejected(tmp_path, monkeypatch):
    """
    Given a declared source key
    When a template references that environment key
    Then the runner rejects interpolation
    """
    monkeypatch.setenv("DTR_TEST_SOURCE", SECRET)

    config = configured(tmp_path, command="echo ${{ env.DTR_TEST_SOURCE }}")

    runner = DeviceTestRunner(
        executor=SubprocessExecutor(
            project_directory=PROJECT_ROOT,
            failure_classifier=FailureClassifier(),
            process_terminator=ProcessTerminator(),
        ),
        artifact_manager=ArtifactManager(output_dir=config.artifact.output_dir),
        artifact_validator=ArtifactValidator(),
        failure_classifier=FailureClassifier(),
        reporter=JsonReporter(),
    )

    with pytest.raises(SecretResolutionError, match="forbidden"):

        runner.run(config)


def test_direct_secret_expression_is_rejected(tmp_path, monkeypatch):
    """
    Given a declared token
    When a secrets template references it
    Then the runner rejects interpolation
    """
    monkeypatch.setenv("DTR_TEST_SOURCE", SECRET)

    config = configured(tmp_path, command="echo ${{ secrets.api_token }}")

    runner = DeviceTestRunner(
        executor=SubprocessExecutor(
            project_directory=PROJECT_ROOT,
            failure_classifier=FailureClassifier(),
            process_terminator=ProcessTerminator(),
        ),
        artifact_manager=ArtifactManager(output_dir=config.artifact.output_dir),
        artifact_validator=ArtifactValidator(),
        failure_classifier=FailureClassifier(),
        reporter=JsonReporter(),
    )

    with pytest.raises(SecretResolutionError, match="forbidden"):

        runner.run(config)


def test_source_key_removed_from_child_environment(tmp_path, monkeypatch):
    """
    Given distinct source and target names
    When a child checks its environment
    Then the target is populated and the source absent
    """
    monkeypatch.setenv("DTR_TEST_SOURCE", SECRET)

    check_env = (
        "import os; assert os.getenv('DTR_TEST_SOURCE') is None; " "assert os.getenv('APP_TOKEN')"
    )
    command = shlex.join([sys.executable, "-c", check_env])

    config = configured(tmp_path, command=command)

    runner = DeviceTestRunner(
        executor=SubprocessExecutor(
            project_directory=PROJECT_ROOT,
            failure_classifier=FailureClassifier(),
            process_terminator=ProcessTerminator(),
        ),
        artifact_manager=ArtifactManager(output_dir=config.artifact.output_dir),
        artifact_validator=ArtifactValidator(),
        failure_classifier=FailureClassifier(),
        reporter=JsonReporter(),
    )

    result = runner.run(config)

    assert result.passed


@pytest.mark.parametrize(
    "secret",
    [
        "",
        "bad\nvalue",
        "bad\nvalue",
    ],
)
def test_invalid_secret_never_written(tmp_path, monkeypatch, secret):
    """
    Given an empty or multiline value
    When the runner resolves it
    Then resolution fails without run files
    """
    monkeypatch.setenv("DTR_TEST_SOURCE", secret),

    config = configured(tmp_path, command="echo must-not-run")

    runner = DeviceTestRunner(
        executor=SubprocessExecutor(
            project_directory=PROJECT_ROOT,
            failure_classifier=FailureClassifier(),
            process_terminator=ProcessTerminator(),
        ),
        artifact_manager=ArtifactManager(output_dir=config.artifact.output_dir),
        artifact_validator=ArtifactValidator(),
        failure_classifier=FailureClassifier(),
        reporter=JsonReporter(),
    )

    with pytest.raises(SecretResolutionError):

        runner.run(config)

    assert not list((tmp_path / "runs").rglob("*"))


@pytest.mark.parametrize(
    "bad",
    [
        {"a": {"provider": "env", "key": "NOT-VALID", "target_env": "APP_TOKEN"}},
        {"a": {"provider": "env", "key": "X", "target_env": "RUN_ARTIFACT_DIR"}},
        {"a": {"provider": "valut", "key": "X", "target_env": "APP_TOKEN"}},
        {
            "a": {
                "provider": "env",
                "key": "X",
                "target_env": "APP_TOKEN",
                "value": "oops",
            }
        },
    ],
)
def test_unsafe_secret_schema_is_rejected(tmp_path, bad):
    """
    Given an invalid key, target, provider or extra field
    When the loader validates YAML
    Then it raises SecretResolutionError
    """
    p = write_yaml(tmp_path)

    raw = yaml.safe_load(p.read_text())

    raw["secrets"] = bad

    p.write_text(yaml.safe_dump(raw))

    with pytest.raises(SecretResolutionError):
        ConfigLoader().load(str(p))


def test_provider_protocol_allows_future_adapter(tmp_path):
    """
    Given a fake provider
    When resolve_secrets retrieves its value
    Then the target receives it and lease repr hides it
    """

    class Provider:
        def get(self, key):
            return "FROM_FAKE_PROVIDER" if key == "SOURCE" else None

    lease = resolve_secrets(
        {"s": {"provider": "env", "key": "SOURCE", "target_env": "APP_SECRET"}},
        {"env": Provider()},
    )

    assert lease.child_environment["APP_SECRET"] == "FROM_FAKE_PROVIDER"

    assert "FROM_FAKE_PROVIDER" not in repr(lease)


def test_stream_redactor_split_and_overlap(tmp_path):
    """
    Given two overlapping tokens
    When three chunks are fed and flushed
    Then one mask replaces the union
    """
    r = Redactor({"a": "abc123", "b": "123xyz"})

    stream = r.stream()

    captured = "".join(
        [
            stream.feed("prefix abc"),
            stream.feed("123"),
            stream.feed("xyz suffix"),
            stream.finish(),
        ]
    )

    assert captured == "prefix [REDACTED] suffix"

    assert "abc" not in captured and "xyz" not in captured


def test_stream_redactor_keeps_distinct_values_and_repeats():
    """
    Given two distinct tokens
    When one occurs twice in a chunk
    Then three masks preserve spacing
    """
    r = Redactor({"a": "AAAxxxx", "b": "BBBxxxx"})

    stream = r.stream()

    captured = stream.feed("AAAxxxx BBBxxxx AAAxxxx") + stream.finish()

    assert captured == "[REDACTED] [REDACTED] [REDACTED]"


def test_literal_secret_not_allowed_in_variables_or_snapshots(tmp_path, monkeypatch):
    """
    Given a token copied into variables
    When the runner checks the configuration
    Then a literal error stops execution
    """
    monkeypatch.setenv("DTR_TEST_SOURCE", SECRET)

    config = configured(tmp_path, command="echo safe")

    config = replace(config, variables={**config.variables, "oops": SECRET})

    runner = DeviceTestRunner(
        executor=SubprocessExecutor(
            project_directory=PROJECT_ROOT,
            failure_classifier=FailureClassifier(),
            process_terminator=ProcessTerminator(),
        ),
        artifact_manager=ArtifactManager(output_dir=config.artifact.output_dir),
        artifact_validator=ArtifactValidator(),
        failure_classifier=FailureClassifier(),
        reporter=JsonReporter(),
    )

    with pytest.raises(SecretResolutionError, match="literal"):

        runner.run(config)


def test_arbitrary_execution_failure_message_is_sanitized(tmp_path, monkeypatch):
    """
    Given an executor raising with a token
    When the runner propagates RuntimeError
    Then the message reads fault:[REDACTED]
    """
    monkeypatch.setenv("DTR_TEST_SOURCE", SECRET)

    config = configured(tmp_path, command="echo safe")

    runner = DeviceTestRunner(
        executor=SubprocessExecutor(
            project_directory=PROJECT_ROOT,
            failure_classifier=FailureClassifier(),
            process_terminator=ProcessTerminator(),
        ),
        artifact_manager=ArtifactManager(output_dir=config.artifact.output_dir),
        artifact_validator=ArtifactValidator(),
        failure_classifier=FailureClassifier(),
        reporter=JsonReporter(),
    )

    def fail(**_):
        raise RuntimeError("fault:" + SECRET)

    monkeypatch.setattr(runner.executor, "execute", fail)
    with pytest.raises(RuntimeError) as captured:
        runner.run(config)

    assert str(captured.value) == "fault:[REDACTED]"


def test_provenance_accidental_secret_disables_dependency_fingerprint(tmp_path, monkeypatch):
    """
    Given a collector returning a token
    When the runner writes the manifest
    Then provenance is PARTIAL with no digest or exposed token
    """
    monkeypatch.setenv("DTR_TEST_SOURCE", SECRET)

    from runner import runner as module

    def accidental(*_a, **_k):
        return {
            "status": "COLLECTED",
            "complete": True,
            "tools": {
                "item": [
                    {
                        "id": "mock",
                        "version": SECRET,
                    },
                ]
            },
            "dependency_fingerprint": {
                "algorithm": "sha256",
                "value": "a" * 64,
            },
        }

    monkeypatch.setattr(module, "collect_provenance", accidental)

    config = configured(tmp_path, command="echo safe")

    runner = DeviceTestRunner(
        executor=SubprocessExecutor(
            project_directory=PROJECT_ROOT,
            failure_classifier=FailureClassifier(),
            process_terminator=ProcessTerminator(),
        ),
        artifact_manager=ArtifactManager(output_dir=config.artifact.output_dir),
        artifact_validator=ArtifactValidator(),
        failure_classifier=FailureClassifier(),
        reporter=JsonReporter(),
    )

    result = runner.run(config)

    data = json.loads((Path(result.artifact_dir) / "execution_manifest.json").read_text())

    assert SECRET not in json.dumps(data)

    assert data["provenance"]["dependency_fingerprint"] is None

    assert data["provenance"]["status"] == "PARTIAL"
