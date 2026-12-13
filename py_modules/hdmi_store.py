"""Small atomic files private to the Decky plugin."""

import json
import os
import re
import tempfile
from pathlib import Path


def read_config(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict):
        raise ValueError("Invalid configuration")
    return data


def save(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def save_config(path, data):
    save(path, json.dumps(data, sort_keys=True).encode("utf-8"))


def migrate_settings(folder):
    """Import the previous Decky package's settings only on a fresh install."""
    if folder.name != "decky-audio-toolbox" or folder.is_symlink():
        return
    old = folder.with_name("decky-hdmi-audio")
    if old.is_symlink() or not old.is_dir() or (folder.exists() and any(folder.iterdir())):
        return

    # Publish the receiver, its recovery guard and the EQ files together. Renaming
    # the staged directory also refuses to overwrite a newly populated folder.
    with tempfile.TemporaryDirectory(prefix=".audio-toolbox-", dir=folder.parent) as temp:
        stage = Path(temp)
        for name in ("preferences.json", "receiver.json", "arc.json", "equalizers.json"):
            source = old / name
            if source.is_file() and not source.is_symlink():
                save(stage / name, source.read_bytes())
        curves = old / "curves"
        if (stage / "equalizers.json").exists() and curves.is_dir() and not curves.is_symlink():
            for source in curves.glob("*.txt"):
                if (
                    re.fullmatch(r"[0-9a-f]{64}\.txt", source.name)
                    and not source.is_symlink()
                    and source.is_file()
                ):
                    save(stage / "curves" / source.name, source.read_bytes())
        if any(stage.iterdir()):
            os.replace(stage, folder)
