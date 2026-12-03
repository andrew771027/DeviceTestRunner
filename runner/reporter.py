from dataclasses import asdict
from pathlib import Path

from runner.manifest import atomic_json_write
from runner.models import RunResult


class JsonReporter:
    def save(self, result: RunResult, output_dir: str | Path) -> Path:
        return atomic_json_write(asdict(result), Path(output_dir) / "result.json")
