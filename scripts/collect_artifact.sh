#!/bin/bash

set -e

echo "Collecting logcat..."
echo "Collecting power result..."
cd "${RUN_ARTIFACT_DIR:?}"
mkdir -p directory
printf 'event,status\nplayback,completed\n' > log.csv
cp test_csv_file.csv size.csv
cp test_csv_file.csv extension.csv
cp test_json_file.json directory/summary.json
echo "Artifact collection completed."

exit 0
