import json
import shlex
import sys
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

import runner.runner as module
from runner.artifact import ArtifactManager
from runner.artifact_validator import ArtifactValidator
from runner.cancellation import CancellationReason, CancellationToken
from runner.config import ConfigLoader
from runner.executor import SubprocessExecutor
from runner.failure import FailureClassifier
from runner.manifest import _redact
from runner.process import ProcessTerminator
from runner.reporter import JsonReporter
from runner.runner import DeviceTestRunner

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


@pytest.mark.parametrize(
    "text,env,expected",
    [
        (
            "alpha beta alpha",
            {"A": "alpha", "B": "beta"},
            "[REDACTED:env.A] [REDACTED:env.B] [REDACTED:env.A]",
        ),
        ("abc", {"A": "abc", "B": "abc"}, "[REDACTED:env.A,env.B]"),
        ("abc123xyz", {"A": "abc123", "B": "123xyz"}, "[REDACTED:env.A,env.B]"),
        ("ababa", {"A": "aba"}, "[REDACTED:env.A]"),
        ("abc", {"A": ""}, "abc"),
    ],
)
def test_redaction(text, env, expected):
    """
    Given nested strings and parameterized environment values.
    When the values are redacted.
    Then the exact placeholders or unchanged string match the expected output.
    """
    assert _redact({"nested": [text]}, env) == {"nested": [expected]}


@pytest.fixture
def case(tmp_path):
    config = ConfigLoader().load(str(write_yaml(tmp_path)))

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

    return runner, config


def manifest(tmp_path):
    return json.loads(next(tmp_path.glob("runs/**/execution_manifest.json")).read_text())


def test_prepared_failure_blocks_all_commands(case, monkeypatch):
    """
    Given an initial manifest save that raises OSError.
    When the runner starts.
    Then the save error propagates before any lifecycle stage runs.
    """
    runner, config = case

    def fail(*args, **kwargs):
        raise OSError("disk")

    monkeypatch.setattr(module, "save_manifest", fail)
    monkeypatch.setattr(runner, "_run_stage", lambda **kwargs: pytest.fail("command started"))

    with pytest.raises(OSError, match="disk"):
        runner.run(config)


def test_order(case, monkeypatch, tmp_path):
    """
    Given a normal local run with save and stage probes.
    When the lifecycle and report finish.
    Then stages see PREPARED and a readable PASSED report precedes COMPLETED.
    """
    runner, config = case

    original = runner._run_stage

    def stage(**kwargs):
        assert manifest(tmp_path)["status"] == "PREPARED"
        return original(**kwargs)

    monkeypatch.setattr(runner, "_run_stage", stage)
    save = module.save_manifest

    def checked(data, directory):
        if data["status"] == "COMPLETED":
            assert (
                json.loads((directory / "result.json").read_text())["summary"]["status"] == "PASSED"
            )
        return save(data, directory)

    monkeypatch.setattr(module, "save_manifest", checked)

    assert runner.run(config).passed


def test_result_write_failure(case, monkeypatch, tmp_path):
    """
    Given a reporter that raises OSError.
    When the runner attempts to save the result.
    Then the error propagates and the persisted manifest is FAILED.
    """
    runner, config = case

    def fail(**kwargs):
        raise OSError("result disk")

    monkeypatch.setattr(runner.reporter, "save", fail)

    with pytest.raises(OSError, match="result disk"):
        runner.run(config)

    assert manifest(tmp_path)["status"] == "FAILED"


def test_completion_write_failure(case, monkeypatch, tmp_path):
    """
    Given successful preparation and failures on both later manifest writes.
    When the runner finalizes a normal run.
    Then two exceptions are grouped and PREPARED remains alongside result.json.
    """
    runner, config = case

    save = module.save_manifest

    def fail(data, directory):
        if data["status"] != "PREPARED":
            raise OSError("manifest disk")
        return save(data, directory)

    monkeypatch.setattr(module, "save_manifest", fail)

    with pytest.raises(ExceptionGroup) as error:
        runner.run(config)

    assert len(error.value.exceptions) == 2
    assert manifest(tmp_path)["status"] == "PREPARED"
    assert list(tmp_path.glob("runs/**/result.json"))


def test_execution_and_cleanup_errors(case, monkeypatch, tmp_path):
    """
    Given exceptions in scenario and teardown.
    When the runner attempts cleanup.
    Then global teardown runs and both original errors propagate without
    their messages in the FAILED manifest.
    """
    runner, config = case

    calls = []

    primary = RuntimeError("execution secret")

    secondary = OSError("teardown secret")

    def stage(**kwargs):
        name = kwargs["stage"]
        calls.append(name)

        if name == "scenario":
            raise primary
        if name == "teardown":
            raise secondary

        return True

    monkeypatch.setattr(runner, "_run_stage", stage)

    with pytest.raises(ExceptionGroup) as error:
        runner.run(config)

    assert error.value.exceptions == (primary, secondary)
    assert calls[-2:] == ["teardown", "global_teardown"]
    assert manifest(tmp_path)["status"] == "FAILED"
    assert "execution secret" not in json.dumps(manifest(tmp_path))
    assert "teardown secret" not in json.dumps(manifest(tmp_path))


@pytest.mark.parametrize(
    "reason",
    [
        CancellationReason.USER_REQUEST,
        CancellationReason.RUN_TIMEOUT,
    ],
)
def test_cancelled_cleanup(case, monkeypatch, tmp_path, reason):
    """
    Given a scenario that cancels the run token for a parameterized reason.
    When the runner executes cleanup.
    Then both stages use an active cleanup token and the manifest records the returned status.
    """
    runner, config = case
    token = CancellationToken()
    calls = []

    def stage(**kwargs):
        calls.append(kwargs["stage"])

        if kwargs["stage"] == "scenario":
            token.cancel(reason)

        if kwargs["stage"] in ("teardown", "global_teardown"):
            assert not kwargs["cancellation_token"].is_cancelled

        return True

    monkeypatch.setattr(runner, "_run_stage", stage)

    result = runner.run(config, token)

    assert not result.passed
    assert calls[-2:] == ["teardown", "global_teardown"]
    assert manifest(tmp_path)["status"] == "COMPLETED"
    assert manifest(tmp_path)["result_status"] == result.summary.status


def test_real_watchdog_timeout(case, tmp_path):
    """
    Given a sleeping subprocess and a cleanup command that creates a marker.
    When the run watchdog expires.
    Then the report marks the timeout, cleanup creates the marker, and the manifest is COMPLETED.
    """
    runner, config = case

    step = config.lifecycle.scenario.steps[0]

    sleep = f'{shlex.quote(sys.executable)} -c "import time; time.sleep(5)"'

    marker = tmp_path / "cleaned"

    cleanup = replace(
        step,
        name="cleanup",
        command=f"{shlex.quote(sys.executable)} -c "
        + shlex.quote(f"from pathlib import Path; Path({str(marker)!r}).touch()"),
    )

    config = replace(
        config,
        run_timeout_seconds=0.3,
        lifecycle=replace(
            config.lifecycle,
            scenario=replace(config.lifecycle.scenario, steps=[replace(step, command=sleep)]),
            global_teardown=replace(config.lifecycle.global_teardown, steps=[cleanup]),
        ),
    )

    result = runner.run(config)

    assert not result.passed
    assert result.metadata.run_timed_out
    assert marker.exists()
    assert manifest(tmp_path)["status"] == "COMPLETED"


def test_atomic_replace_failure_preserves_old_file(tmp_path, monkeypatch):
    """
    Given an existing JSON result and a failing os.replace.
    When the writer tries to replace the result.
    Then the prior JSON stays readable and the temporary file is removed.
    """
    import runner.manifest as m

    target = tmp_path / "result.json"

    m.atomic_json_write({"old": True}, target)

    def fail(*args):
        raise OSError("replace failed")

    monkeypatch.setattr(m.os, "replace", fail)

    with pytest.raises(OSError):
        m.atomic_json_write({"new": True}, target)

    assert json.loads(target.read_text()) == {"old": True}
    assert not list(tmp_path.glob("*.tmp"))
