# -*- coding: utf-8 -*-
"""
core/safe_tempdir_v143.py (Python 3.8.10 strict typing)
ATSV v1.43 Windows-Safe Detached Temporary Directory Manager.

Fixes v1.42 G05:
Eliminates the 3x `NotADirectoryError: [WinError 267]` regression teardown
errors caused by `tempfile.TemporaryDirectory()` racing with Windows file
handles or already-detached child paths during full unittest suite execution.
"""
from __future__ import annotations

import os
import shutil
import stat
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Optional, Type


def _handle_readonly_onerror(func: Callable[..., Any], path: str, _exc_info: Any) -> None:
    try:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        func(path)
    except OSError:
        pass


def safe_rmtree(path: Path, retries: int = 5, base_delay_s: float = 0.08) -> bool:
    """
    Removes a directory tree with bounded retries and Windows read-only/WinError 267
    tolerance. Returns True if the path no longer exists after cleanup.
    """
    target = Path(path)
    if not target.exists():
        return True
    if target.is_file() or target.is_symlink():
        try:
            target.unlink()
            return True
        except OSError:
            return not target.exists()

    for attempt in range(max(1, int(retries))):
        try:
            shutil.rmtree(str(target), onerror=_handle_readonly_onerror)
        except (NotADirectoryError, PermissionError, OSError):
            pass
        if not target.exists():
            return True
        time.sleep(base_delay_s * (attempt + 1))

    # Final best-effort pass ignoring transient WinError 267 / handle locks
    shutil.rmtree(str(target), ignore_errors=True)
    return not target.exists()


class SafeDetachedTempDir(object):
    """
    Drop-in context manager replacement for `tempfile.TemporaryDirectory` that
    never raises `NotADirectoryError: [WinError 267]` on Windows teardown.
    """

    def __init__(
        self,
        prefix: str = "atsv_v143_",
        suffix: str = "",
        base_dir: Optional[str] = None,
        retries: int = 5,
    ) -> None:
        self._prefix = prefix
        self._suffix = suffix
        self._base_dir = base_dir
        self._retries = retries
        self._path: Optional[Path] = None

    @property
    def path(self) -> Path:
        if self._path is None:
            raw = tempfile.mkdtemp(
                prefix=self._prefix,
                suffix=self._suffix,
                dir=self._base_dir,
            )
            self._path = Path(raw)
        return self._path

    def cleanup(self) -> bool:
        if self._path is None:
            return True
        ok = safe_rmtree(self._path, retries=self._retries)
        return ok

    def __enter__(self) -> Path:
        return self.path

    def __exit__(
        self,
        exc_type: Optional[Type[BaseException]],
        exc_val: Optional[BaseException],
        exc_tb: Any,
    ) -> bool:
        self.cleanup()
        return False
