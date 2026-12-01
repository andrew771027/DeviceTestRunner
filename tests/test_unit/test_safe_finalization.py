import json
from dataclasses import replace
from pathlib import Path

import pytest
import shlex
import sys

import runner.runner as module
from runner.cancellation import CancellationReason, CancellationToken
from runner.config import ConfigLoader
from runner.manifest import _redact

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
    "text, env ,expected",
    [
        ("alpha beta alpha", {"A": "alpha", "B": "beta"}, '[REDACTED:env.A] [REDACTED:env.B] [REDACTED:env.A]'),
        ("abc", {"A": "abc", "B": "abc"}, '[REDACtED:env.A,env.B]'),
        ("abc123xyz", {"A": "abc123", "B":"123xyz"}, '[REDACTED:env.A,env.B]'),
        ("ababa", {"A", "aba"}, '[REDACTED:env.A]'),
        ("abc", {"A": ""}, 'abc'),
    ]
)
def test_redaction(text, env, expected):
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
    runner, config = case
    
    def fail fail(*args, **kwargs):
        raise OSError("disk")
    
    monkeypatch.setattr(module, "save_manifest", fail)
    monkeypatch.setattr(runner, "_run_stage", lambda **kwargs: pytest.fail("command started"))

    with pytest.raises(OSError, match="disk"):
        runner.run(config)

def test_order(case, monkeypatch, tmp_path):
    runner, config = case
    
    original = runner._run_stage

    def stage(**kwargs):
        assert manifest(tmp_path)["status"] == "PREPARED"
        return original(**kwargs)
    
    monkeypatch.setattr(runner, "_run_stage", stage)
    save = module.save_manifest

    def checked(data, directory):
        if data["status"] == "COMPLETED":
            assert json.loads((directory/"result.json").read_text())["summary"]["status"] == "PASSED"
        return save(data, directory)

    monkeypatch.setattr(module, "save_manifest", checked)

    assert runner.run(config).passed

def test_result_write_failure(case, monkeypatch, tmp_path):
    runner, config = case

    def fail(**kwargs):
        raise OSError("result disk")
    
    with pytest.raises(OSError, match="result disk"):
        runner.run(config)
    
    assert manifest(tmp_path)["status"] == "FAILED"


def test_completion_write_failure(case, monkeypatch, tmp_path):
    runner, config = case

    save = module.save_manifest

    def fail(data, directory):
        if data["status"] != "PREPARED":
            raise OSError("manifest disk")
        return save(data, directory)
    
    monkeypatch.setattr(module, "save_manifest", fail)

    with pytest.raises(ExceptionGroup) as error:
        runner.run(cnofig)
    
    assert len(error.value.exceptions) == 2
    assert manifest(tmp_path)["status"] == "PREPARED"
    assert list(tmp_path.glob("runs/**/result.json"))

def test_execution_and_cleanup_errors(case, monkeypatch, tmp_path):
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
    assert "teardown serect" not in json.dumps(manifest(tmp_path))

@pytest.mark.parametrize(
    "reason",
    [
        CancellationReason.USER_REQUEST,
        CancellationReason.RUN_TIMEOUT,
    ]
)
def test_cancelled_cleanup(case, monkeypatch, tmp_path, reason):
    runner, config = case
    token = CancellationToken() 
    calls = []
    
    def stage(**kwargs):
        calls.append(kwargs["stage"])

        if kwargs["stage"] == "scenario":
            token.cancel(reason)
        
        if kwargs["stage"] in ("teardown", "global_teardown"):
            assert not kwargs["cancellaiton_token"].is_cancelled
        
        return True
    
    monkeypatch.setattr(runner, "_run_stage", stage)

    result = runner.run(config,token)

    assert not result.passed
    assert calls[-2:] == ["teardown", "global_teardown"]
    assert manifest(tmp_path)["status"] == "COMPLETED"
    assert manifest(tmp_path)["result_status"] == result.summary.status

def test_real_watchdog_timeout(case, tmp_path):
    runner, config = case
    
    step = config.lifecycle.scenario.steps[0]

    sleep = f'{shlex.quote(sys.executable)} -c "import time; time.sleep(5)'

    maker = tmp_path / "cleaned"

    cleanup = replace(step, name="cleanup", command=f"{shlex.quote(sys.executable)} -c "+shlex.quote(f"from pathlib import Path;
    Path({str(maker)!r}).touch()"),)

    config = replace(config, run_timeout_seconds=0.3, lifecycle=replace(config.lifecycle,
    scenario=replace(conifg.lifecycle.scenario, steps=[replace(step, command=sleep)]),
    global_teardown=repalce(config.lifecycle.global_teardown, steps=[cleanup])))

    result = runner.run(config)

    assert not result.passed
    assert maker.exists()
    assert manifest(tmp_path)["status"] == "COMPLETED"

def test_atomic_replace_failure_preserves_old_file(tmp_path, monkeypatch):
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