"""Cancellable cross-process render admission; the OS releases slots on exit."""

from contextlib import contextmanager
import errno
import os
import time
from .core import require
from .storage import child


@contextmanager
def slot(p, check, timeout=60):
    path = child(p.directory, "render.slot")
    fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        if not os.fstat(fd).st_size:
            os.write(fd, b"0")
        end = time.monotonic() + timeout
        while True:
            check()
            try:
                if os.name == "nt":
                    import msvcrt

                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as e:
                if e.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                require(time.monotonic() < end, "Render queue timed out")
                time.sleep(0.1)
        yield
    finally:
        os.close(fd)
