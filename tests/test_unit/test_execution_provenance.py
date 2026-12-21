import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from runner.artifact import ArtifactManager
from runner.artifact_validator import ArtifactValidator
from runner.config import ConfigLoader
from runner.config_validation import ConfigurationValidationError
from runner.executor import SubprocessExecutor
from runner.failure import FailureClassifier
from runner.manifest import build_manifest
from runner.process import ProcessTerminator
from runner.provenance import collect_provenance
from runner.reporter import JsonReporter
from runner.runner import DeviceTestRunner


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


def spec(**kwargs):
    return {
        "timeout_seconds": 3.0,
        "inputs": [],
        "repositories": [],
        "tools": [],
        **kwargs,
    }


def collected(specification, path):
    return collect_provenance(specification, base_dir=path)


def get_item(data, group, identifier):
    return next(x for x in data[group]["items"] if x["id"] == identifier)


def create_git_repo(root):
    if shutil.which("git") is None:
        pytest.skip("git executable unavailable")

    root.mkdir()

    for argv in (
        ["git", "init", "-q", str(root)],
        ["git", "-C", str(root), "config", "user.name", "Test"],
        ["git", "-C", str(root), "config", "user.email", "test@example.invalid"],
    ):

        subprocess.run(
            argv,
            check=True,
            capture_output=True,
        )

    (root / "tracked.txt").write_text("original", encoding="utf-8")

    subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "add",
            "tracked.txt",
        ],
        check=True,
        capture_output=True,
    )

    subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "commit",
            "-qm",
            "first",
        ],
        check=True,
        capture_output=True,
    )

    return root


def add_yaml_provenance(path, declaration):
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))

    doc["provenance"] = declaration

    path.write_text(yaml.safe_dump(doc), encoding="utf-8")

    return ConfigLoader().load(str(path))


def test_not_provided_is_explicit(tmp_path):
    """
    Given no provenance declaration.
    When the collector is called with None.
    Then all groups report NOT_PROVIDED and no dependency digest is returned.
    """
    p = collected(None, tmp_path)

    assert p["status"] == "NOT_PROVIDED"
    assert p["repositories"]["status"] == "NOT_PROVIDED"
    assert p["inputs"]["status"] == "NOT_PROVIDED"
    assert p["tools"]["status"] == "NOT_PROVIDED"
    assert p["dependency_fingerprint"] is None


def test_script_and_apk_content_changes_but_semantic_fingerprint_stays(tmp_path, monkeypatch):
    """
    Given declared script and APK paths.
    When their contents change across three runs.
    Then the dependency digests differ and the semantic fingerprint stays stable.
    """
    monkeypatch.chdir(tmp_path)

    script = tmp_path / "test.sh"

    apk = tmp_path / "app.apk"

    script.write_bytes(b"#!/bin/sh\necho version_a\n")

    apk.write_bytes(b"apk_A")

    declaration = spec(
        inputs=[
            {"id": "scenario_script", "kind": "script", "path": "test.sh"},
            {"id": "test_apk", "kind": "apk", "path": "app.apk"},
        ]
    )

    config = add_yaml_provenance(write_yaml(tmp_path), declaration=declaration)

    runner = DeviceTestRunner(
        executor=SubprocessExecutor(
            project_directory=tmp_path,
            failure_classifier=FailureClassifier(),
            process_terminator=ProcessTerminator(grace_period_seconds=2.0),
        ),
        artifact_manager=ArtifactManager(tmp_path / "runs"),
        artifact_validator=ArtifactValidator(),
        failure_classifier=FailureClassifier(),
        reporter=JsonReporter(),
        show_console_output=False,
    )

    def run():
        r = runner.run(config)
        return json.loads((Path(r.artifact_dir) / "execution_manifest.json").read_text())

    a = run()

    script.write_bytes(b"#!/bin/sh\necho version_b\n")

    b = run()

    apk.write_bytes(b"apk_B")

    c = run()

    assert a["status"] == b["status"] == c["status"] == "COMPLETED"
    assert a["semantic_fingerprint"] == b["semantic_fingerprint"] == c["semantic_fingerprint"]
    assert len({x["provenance"]["dependency_fingerprint"]["value"] for x in (a, b, c)}) == 3
    assert (
        get_item(a["provenance"], "inputs", "scenario_script")["sha256"]
        == hashlib.sha256(b"#!/bin/sh\necho version_a\n").hexdigest()
    )
    assert a["provenance"]["complete"] is True
    assert a["provenance"]["contract_version"] == 1
    assert a["provenance"]["dependency_fingerprint"]["algorithm"] == "sha256"


def test_git_commit_and_dirty_are_recorded(tmp_path):
    """
    Given a clean temporary Git repository.
    When a file is changed and then committed.
    Then dirty changes the digest and the new commit restores clean status.
    """
    repo = create_git_repo(tmp_path / "repo")

    declaration = spec(repositories=[{"id": "runner_git", "path": "repo"}])

    clean = collected(declaration, tmp_path)

    x = get_item(clean, "repositories", "runner_git")

    assert x["status"] == "COLLECTED" and x["dirty"] is False
    assert len(x["commit"]) in (40, 64)

    (repo / "tracked.txt").write_text("changed", encoding="utf-8")

    dirty = collected(declaration, tmp_path)

    y = get_item(dirty, "repositories", "runner_git")

    assert y["commit"] == x["commit"] and y["dirty"] is True
    assert dirty["dependency_fingerprint"]["value"] != clean["dependency_fingerprint"]["value"]

    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "add",
            "tracked.txt",
        ],
        check=True,
    )

    subprocess.run(
        ["git", "-C", str(repo), "commit", "-qm", "second"],
        check=True,
    )

    newer = collected(declaration, tmp_path)

    z = get_item(newer, "repositories", "runner_git")

    assert z["commit"] != x["commit"] and z["dirty"] is False


def test_non_git_directory_is_not_applicable(tmp_path):
    """
    Given a directory outside Git.
    When repository collection runs.
    Then the item is NOT_APPLICABLE and the dependency digest is absent.
    """
    folder = tmp_path / "plain"

    folder.mkdir()

    p = collected(spec(repositories=[{"id": "plain", "path": "plain"}]), tmp_path)

    assert get_item(p, "repositories", "plain")["status"] == "NOT_APPLICABLE"
    assert p["dependency_fingerprint"] is None


def test_tool_version_changes_and_stdout_is_sanitized(tmp_path, monkeypatch):
    """
    Given a fake tool on PATH.
    When its version changes and then disappears from output.
    Then digests track versions and surrounding private text is omitted.
    """
    tool = tmp_path / "mocktool"
    tool.write_text("#!/bin/sh\necho 'SECRET=token-do-not-record version 1.2.3 /tmp/private'\n")
    tool.chmod(0o755)

    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")

    declaration = spec(tools=[{"id": "mock", "executable": "mocktool"}])
    first = collected(declaration, tmp_path)
    assert get_item(first, "tools", "mock")["version"] == "1.2.3"
    assert "token-do-not-record" not in json.dumps(first)
    assert "/tmp/private" not in json.dumps(first)

    tool.write_text("#!/bin/sh\necho 'version 1.2.4'\n")
    second = collected(declaration, tmp_path)
    assert get_item(second, "tools", "mock")["version"] == "1.2.4"
    assert first["dependency_fingerprint"]["value"] != second["dependency_fingerprint"]["value"]

    tool.write_text("#!/bin/sh\necho 'never-store'\n")
    p = collected(declaration, tmp_path)
    assert get_item(p, "tools", "mock")["reason"] == "VERSION_NOT_FOUND"
    assert "never-store" not in json.dumps(p)


def test_file_limit_and_non_file(tmp_path):
    """
    Given an oversized input and a directory.
    When the collector inspects both.
    Then it reports FILE_TOO_LARGE and NOT_APPLICABLE respectively.
    """
    big = tmp_path / "big.apk"
    big.write_bytes(b"123456789")

    (tmp_path / "directory.sh").mkdir()

    p = collected(
        spec(
            max_file_bytes=8,
            inputs=[
                {"id": "big", "kind": "apk", "path": "big.apk"},
                {"id": "folder", "kind": "script", "path": "directory.sh"},
            ],
        ),
        tmp_path,
    )

    assert get_item(p, "inputs", "big")["reason"] == "FILE_TOO_LARGE"
    assert get_item(p, "inputs", "folder")["status"] == "NOT_APPLICABLE"


def test_basic_sample_loads_with_provenance_tools():
    """
    Given the bundled sample with python3 and adb version queries.
    When ConfigLoader validates the file.
    Then both tool declarations load without a schema error.
    """
    sample = Path(__file__).resolve().parents[2] / "configs" / "basic_sample.yaml"
    ConfigLoader().load(str(sample))


@pytest.mark.parametrize(
    "change",
    [
        {"tools": [{"id": "x", "executable": "/usr/bin/python3"}]},
        {"tools": [{"id": "x", "executable": "ls", "args": ["--bad"]}]},
        {"repositories": [{"id": "no", "path": "${{ env.HOME }}"}]},
        {"inputs": [{"id": "bad", "kind": "password", "path": "file"}]},
        {"timeout_seconds": 45},
        {
            "repositories": [{"id": "dup", "path": "."}],
            "inputs": [{"id": "dup", "kind": "script", "path": "test.sh"}],
        },
    ],
)
def test_schema_rejects_unsafe_declarations(tmp_path, change):
    """
    Given an invalid tool declaration, template path, kind, timeout or duplicate ID.
    When ConfigLoader reads the YAML.
    Then it raises ConfigurationValidationError.
    """
    path = write_yaml(tmp_path)

    doc = yaml.safe_load(path.read_text())

    doc["provenance"] = spec(**change)

    path.write_text(yaml.safe_dump(doc))

    path.write_text(yaml.safe_dump(doc))

    with pytest.raises(ConfigurationValidationError):
        ConfigLoader().load(str(path))


def test_fingerprint_and_snapshot_hash_unchanged_when_provenance_declared(tmp_path):
    """
    Given two configs differing only in provenance.
    When build_manifest serializes each.
    Then both snapshot hashes and the semantic fingerprint match.
    """
    legacy = ConfigLoader().load(str(write_yaml(tmp_path)))

    with_spec = replace(
        legacy,
        provenance=spec(inputs=[{"id": "script", "kind": "script", "path": "test.sh"}]),
    )

    m1 = build_manifest(
        original_config=legacy,
        resolved_config=legacy,
        environment={},
        run_dir=tmp_path,
        runner_version="1.7.7",
    )

    m2 = build_manifest(
        original_config=with_spec,
        resolved_config=with_spec,
        environment={},
        run_dir=tmp_path,
        runner_version="1.7.7",
    )

    for key in (
        "source_config_sha256",
        "resolved_config_sha256",
        "semantic_fingerprint",
    ):
        assert m1[key] == m2[key]


def test_prepared_is_saved_after_provenance_and_before_scenario(tmp_path, monkeypatch):
    """
    Given a declared APK with known bytes.
    When the stage wrapper reads the manifest before execution.
    Then PREPARED contains its digest and completion leaves a result file.
    """
    monkeypatch.chdir(tmp_path)

    apk = tmp_path / "app.apk"

    apk.write_bytes(b"apk v3")

    config = add_yaml_provenance(
        write_yaml(tmp_path),
        spec(inputs=[{"id": "apk", "kind": "apk", "path": "app.apk"}]),
    )

    runner = DeviceTestRunner(
        executor=SubprocessExecutor(
            project_directory=tmp_path,
            failure_classifier=FailureClassifier(),
            process_terminator=ProcessTerminator(grace_period_seconds=2.0),
        ),
        artifact_manager=ArtifactManager(tmp_path / "runs"),
        artifact_validator=ArtifactValidator(),
        failure_classifier=FailureClassifier(),
        reporter=JsonReporter(),
        show_console_output=False,
    )

    original_stage = runner._run_stage

    def checking_stage(**kwargs):
        manifest_file = Path(kwargs["run_dir"]) / "execution_manifest.json"
        manifest = json.loads(manifest_file.read_text())

        assert manifest["status"] == "PREPARED"
        assert (
            get_item(manifest["provenance"], "inputs", "apk")["sha256"]
            == hashlib.sha256(b"apk v3").hexdigest()
        )
        return original_stage(**kwargs)

    monkeypatch.setattr(runner, "_run_stage", checking_stage)

    result = runner.run(config)

    final = json.loads((Path(result.artifact_dir) / "execution_manifest.json").read_text())

    assert final["status"] == "COMPLETED"
    assert final["provenance"]["complete"] is True
    assert Path(result.artifact_dir, "result.json").exists()


@pytest.mark.parametrize(
    ("worker_code", "reason"),
    [
        pytest.param("import time; time.sleep(5)", "TIMEOUT", id="timeout"),
        pytest.param("raise SystemExit(7)", "COLLECTOR_FAILED", id="nonzero-exit"),
        pytest.param("print('invalid json')", "COLLECTOR_FAILED", id="invalid-json"),
    ],
)
def test_worker_failure_preserves_run(tmp_path, monkeypatch, worker_code, reason):
    """
    Given a worker that stalls, exits unsuccessfully or emits malformed JSON.
    When the runner collects dependencies before the CSV scenario.
    Then the manifest records unavailable items and the scenario still passes.
    """
    # Only the child interpreter resolves this temporary module via python -m.
    monkeypatch.chdir(tmp_path)

    package = tmp_path / "runner"

    package.mkdir()

    (package / "__init__.py").touch()

    (package / "provenance_worker.py").write_text(worker_code, encoding="utf-8")

    declaration = spec(
        timeout_seconds=0.1 if reason == "TIMEOUT" else 3,
        repositories=[{"id": "repo", "path": "."}],
        inputs=[{"id": "apk", "kind": "apk", "path": "app.apk"}],
        tools=[{"id": "python", "executable": "python3"}],
    )

    config = add_yaml_provenance(write_yaml(tmp_path), declaration)

    runner = DeviceTestRunner(
        executor=SubprocessExecutor(
            project_directory=tmp_path,
            failure_classifier=FailureClassifier(),
            process_terminator=ProcessTerminator(grace_period_seconds=2.0),
        ),
        artifact_manager=ArtifactManager(tmp_path / "runs"),
        artifact_validator=ArtifactValidator(),
        failure_classifier=FailureClassifier(),
        reporter=JsonReporter(),
        show_console_output=False,
    )

    result = runner.run(config)

    run_dir = Path(result.artifact_dir)

    manifest = json.loads((run_dir / "execution_manifest.json").read_text())

    assert manifest["status"] == "COMPLETED"
    assert json.loads((run_dir / "result.json").read_text())["summary"]["status"] == "PASSED"
    data = manifest["provenance"]
    assert data["status"] == "UNAVAILABLE"
    assert data["complete"] is False
    assert data["dependency_fingerprint"] is None
    for group in ("repositories", "inputs", "tools"):
        assert data[group]["status"] == "PARTIAL"
        expected = {
            "id": declaration[group][0]["id"],
            "status": "UNAVAILABLE",
            "reason": reason,
        }
        if group == "inputs":
            expected["kind"] = "apk"
        assert data[group]["items"] == [expected]


def test_missing_tool_is_partial(tmp_path, monkeypatch):
    """
    Given an empty tool search path and a readable input.
    When the worker cannot locate the declared tool.
    Then the input observation survives and the incomplete set has no digest.
    """
    monkeypatch.setenv("PATH", str(tmp_path))

    (tmp_path / "input.txt").write_text("sample", encoding="utf-8")
    data = collected(
        spec(
            tools=[{"id": "tool", "executable": "missingtool"}],
            inputs=[{"id": "input", "kind": "file", "path": "input.txt"}],
        ),
        tmp_path,
    )

    assert data["status"] == "PARTIAL"
    assert data["dependency_fingerprint"] is None
    assert get_item(data, "tools", "tool")["reason"] == "TOOL_NOT_FOUND"
    assert get_item(data, "inputs", "input")["status"] == "COLLECTED"
