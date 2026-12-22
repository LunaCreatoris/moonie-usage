"""One process at a time: an advisory lock on a file, which the OS releases when its holder ends.

The one place, with the process tree of reader.py, that depends on the OS (decision D9): `fcntl.flock` on POSIX,
`msvcrt.locking` on byte 0 on Windows. Both are held by the open file, so a holder that is killed, even with
SIGKILL, holds nothing any more: there is no stale lock to detect and none to take over.

The lock file is never removed: a process that removed it while another held it would let a third make a new file
and lock that one too. Its content means nothing, so a file that holds anything still works as the lock.
"""

from __future__ import annotations

import errno
import os
import time
from pathlib import Path

if os.name == "nt":
    import msvcrt

    # The errors msvcrt.locking gives when another handle holds the byte.
    BUSY = {errno.EACCES, errno.EDEADLK}

    def try_lock(handle):
        os.lseek(handle, 0, os.SEEK_SET)
        try:
            msvcrt.locking(handle, msvcrt.LK_NBLCK, 1)
        except OSError as error:
            if error.errno in BUSY:
                return False
            raise
        return True

    def unlock(handle):
        os.lseek(handle, 0, os.SEEK_SET)
        msvcrt.locking(handle, msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def try_lock(handle):
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True

    def unlock(handle):
        fcntl.flock(handle, fcntl.LOCK_UN)


class FileLock:
    """An exclusive lock on `path`, for one holder at a time across processes (and across FileLock objects of one
    process). OSError, at once, when the file cannot be opened or locked at all (a folder in its place, no
    permission, a full disk)."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.handle: int | None = None

    def try_acquire(self) -> bool:
        if self.handle is not None:
            return True
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Not inherited by the processes this one starts (PEP 446), so a helper left running never holds it.
        handle = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            locked = try_lock(handle)
        except BaseException:
            os.close(handle)
            raise
        if not locked:
            os.close(handle)
            return False
        self.handle = handle
        return True

    def acquire(self, wait: float, sleep=time.sleep, pause: float = 0.5, clock=None) -> bool:
        """Whether the lock was taken within `wait` seconds of `clock`, trying again every `pause` seconds.

        `clock` is time.monotonic unless a test gives its own: never the wall clock, which can be set back."""
        clock = time.monotonic if clock is None else clock
        deadline = clock() + wait
        while not self.try_acquire():
            if clock() >= deadline:
                return False
            sleep(pause)
        return True

    def release(self) -> None:
        """Release the lock, when this object holds it; a no-op otherwise."""
        handle, self.handle = self.handle, None
        if handle is None:
            return
        try:
            unlock(handle)
        except OSError:
            # Closing the file releases it anyway.
            pass
        finally:
            os.close(handle)

    def __enter__(self) -> FileLock:
        if not self.try_acquire():
            raise BlockingIOError(errno.EAGAIN, "the lock is held by another process", str(self.path))
        return self

    def __exit__(self, *exc) -> None:
        self.release()
