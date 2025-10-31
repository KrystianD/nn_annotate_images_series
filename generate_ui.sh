#!/bin/bash
set -e

cd $(dirname "$0")

cd ui

for ui_file in *.ui; do
  TMP_FILE=".tmp_$ui_file"

  cp -f "${ui_file}" "$TMP_FILE"
  sed -i '/<weight>/d' "$TMP_FILE"
  pyuic6 "$TMP_FILE" > Ui_MainWindow.py
  rm -f "$TMP_FILE"
done
