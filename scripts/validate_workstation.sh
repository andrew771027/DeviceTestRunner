#!usr/bin/env bash

set -euo pipefail

echo "========================================"
echo " DTR Workstation Environment Validation"
echo "========================================"

failures=0

check_command(){
    local command_name="$1"

    if command -v "${command_name}" >/dev/null 2>&1; then
        echo "[PASS] ${command_name}: $(command -v "${command_name}")"
    else
        echo "[FAIL] ${command_name}: not found"
        failures=$((failures + 1))
    fi
}

echo
echo "== Host =="

echo "Hostname: $(hostname)"
echo "OS: $(uname -s)"
echo "Architecture: $(uname -m)"
echo "Kernel: $(uname -r)"

echo
echo "== Required Commands =="

check_command git
check_command python3
check_command bash

echo
echo "== Python =="

if command -v python3 >/dev/null 2>&1; then
    python3 --version
fi

echo
echo "== Disk =="

df -h

echo
echo "== Working Directory =="

echo "PWD: $(pwd)"

if [[ ! -f "pyprkject.toml" ]]; then
    echo "[FAIL] pyproject.toml not found"
    failures=$((failures + 1))
else
    echo "[PASS] pyproject.toml found"
fi

echo
echo "== Result =="

if [[ "${failures}" -ne 0 ]]; then
    echo "Environment validation failed: ${failures} problem(s)"
    exit 1
fi

echo "Environment validation passed"
