import json
import sys
from pathlib import Path

from runner.provenance import collect_local


def main() -> None:
    request = json.load(sys.stdin)

    result = collect_local(request["spec"], Path(request["base_dir"]))

    json.dump(result, sys.stdout, sort_keys=True)


if __name__ == "__main__":
    main()
