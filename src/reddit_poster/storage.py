"""Private, atomic JSON files and process locks for a Linux VPS."""

from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import tempfile


class PosterError(RuntimeError):
    """A posting failure that the caller should report rather than blindly retry."""


def private_directory(path):
    path = Path(path).expanduser()
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


def write_json(path, data):
    path = Path(path)
    private_directory(path.parent)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                                         dir=path.parent, delete=False) as file:
            temporary = Path(file.name)
            json.dump(data, file, ensure_ascii=False, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        temporary.replace(path)
        descriptor = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


@contextmanager
def submission_lock(path):
    private_directory(path.parent)
    descriptor = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    with os.fdopen(descriptor, "a") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise PosterError("Ez a posztolás már fut egy másik folyamatban.") from error
        try:
            yield
        finally:
            fcntl.flock(file, fcntl.LOCK_UN)
