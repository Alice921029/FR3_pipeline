"""Small setup helpers shared by fixed-source/cache downloaders."""
import hashlib
import json
from pathlib import Path

REVISION = "25e0d31ffbebe4b5a97464dd851910efc3002d96"
ENCODER_HASH = "36e4deffbaef061a2576705b0c36f93621e2ae20bf6274694821b0b492551b51"


def sha256(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def save_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2), encoding="utf-8")
