"""Explicit local export. Recording itself never writes a file."""

import json
import os
from pathlib import Path
import tempfile


def export_json(data, destination):
    """Atomically replace a user-selected JSON file with an inactive session.

    The temporary file is owner-only on POSIX. Windows uses the destination
    directory's ACLs. This is plain UTF-8 JSON, not an encrypted container.
    """
    path = Path(destination).expanduser().absolute()
    payload = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    descriptor, temporary = tempfile.mkstemp(
        prefix=".keyboard-session-", suffix=".tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
    return path
