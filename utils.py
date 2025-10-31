import json

from PyQt6.QtWidgets import QMessageBox


def read_json_file(path):
    with open(path, "rt") as f:
        return json.load(f)


def write_json_file(path, obj, indent=False):
    with open(path, "wt", encoding="utf-8") as f:
        json.dump(obj, f, indent=2 if indent else None)


def show_mbox(text):
    QMessageBox.information(None, 'App', text)
