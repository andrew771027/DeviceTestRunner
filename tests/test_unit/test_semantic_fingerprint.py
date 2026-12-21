import json
import shlex
import sys
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from runner.artifact import ArtifactManager
from runner.artifact_validator import ArtifactValidator
from runner.config import ConfigLoader
from runner.executor import SubprocessExecutor
from runner.failure import FailureClassifier
from runner.fingerprint import semantic_fingerprint
from runner.process import ProcessTerminator
from runner.reporter import JsonReporter
from runner.runner import DeviceTestRunner
from runner.variables import StaticVariableResolver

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


def fingerprint(config, directory, environment=None):
    env = environment or {}
    resolver = StaticVariableResolver(config.variables, directory, environ=env)
    device = resolver.resolve_dataclass(config.device)
    resolver.bind_device(device)
    resolved = replace(
        config,
        device=device,
        lifecycle=resolver.resolve_dataclass(config.lifecycle),
        artifact=replace(
            config.artifact, validation=resolver.resolve_dataclass(config.artifact.validation)
        ),
    )
    return semantic_fingerprint(config, resolved, env)


def test_two_real_runs(tmp_path):
    """
    Given a configuration referencing the run directory.
    When the runner executes it twice.
    Then resolved hashes differ while source and semantic hashes match.
    """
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

    def run():
        result = runner.run(config)
        return json.loads((Path(result.artifact_dir) / "execution_manifest.json").read_text())

    a, b = run(), run()

    assert a["run_dir"] != b["run_dir"]
    assert a["resolved_config_sha256"] != b["resolved_config_sha256"]
    assert a["source_config_sha256"] == b["source_config_sha256"]
    assert a["semantic_fingerprint"] == b["semantic_fingerprint"]
    assert a["semantic_fingerprint_algorithm"] == "sha256"
    assert a["semantic_fingerprint_contract_version"] == 1
    assert a["status"] == b["status"] == "COMPLETED"


@pytest.mark.parametrize(
    "field, value",
    [
        ("command", "echo/ inputs/other.apk"),
        ("timeout", 9),
        ("path", "${{ run.dir }}/other.csv"),
        ("path", "/external/result.csv"),
    ],
)
def test_effective_inputs_change(tmp_path, field, value):
    """
    Given a baseline configuration.
    When a command, timeout or validation path changes.
    Then the semantic fingerprint changes.
    """
    a = ConfigLoader().load(str(write_yaml(tmp_path)))
    b = ConfigLoader().load(str(write_yaml(tmp_path, **{field: value})))
    assert fingerprint(a, tmp_path / "a") != fingerprint(b, tmp_path / "b")


def test_command_runtime_path_and_literial_path(tmp_path):
    """
    Given a command containing run.dir and a literal APK path.
    When the run directory or APK path changes.
    Then only the APK change affects the fingerprint.
    """
    a = ConfigLoader().load(
        str(write_yaml(tmp_path, command="echo ${{ run.dir }}/out.csv /inputs/a.apk"))
    )
    b = ConfigLoader().load(
        str(write_yaml(tmp_path, command="echo ${{ run.dir }}/out.csv /inputs/b.apk"))
    )

    assert fingerprint(a, tmp_path / "a") == fingerprint(a, tmp_path / "b")
    assert fingerprint(a, tmp_path / "a") != fingerprint(b, tmp_path / "a")


def test_env_device_changes(tmp_path):
    """
    Given a device serial from the environment.
    When two different serials are resolved.
    Then their semantic fingerprints differ.
    """
    a = ConfigLoader().load(str(write_yaml(tmp_path)))
    a = replace(a, device=replace(a.device, serial="${{ env.DEVICE_SERIAL }}"))
    assert fingerprint(a, tmp_path / "a", {"DEVICE_SERIAL": "one"}) != fingerprint(
        a, tmp_path / "b", {"DEVICE_SERIAL": "two"}
    )


def test_mapping_order(tmp_path):
    """
    Given a variables mapping.
    When its insertion order is reversed.
    Then the fingerprint stays stable.
    """
    a = ConfigLoader().load(str(write_yaml(tmp_path)))
    b = replace(a, variables=dict(reversed(list(a.variables.items()))))
    assert fingerprint(a, tmp_path / "a") == fingerprint(b, tmp_path / "b")


def test_retry_and_output_root(tmp_path):
    """
    Given a baseline retry policy and output root.
    When either setting changes independently.
    Then each change produces a different fingerprint.
    """
    a = ConfigLoader().load(str(write_yaml(tmp_path)))

    for b in (
        replace(a, retry=replace(a.retry, max_attempts=2)),
        replace(a, artifact=replace(a.artifact, output_dir="/other/root")),
    ):
        assert fingerprint(a, tmp_path / "a") != fingerprint(b, tmp_path / "a")
