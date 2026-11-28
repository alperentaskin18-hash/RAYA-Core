"""Keep both directory identities pinned while copying between reviewed folders."""

from contextlib import ExitStack, contextmanager
import ctypes
import hashlib
import os
import stat
from uuid import uuid4
from .core import require


@contextmanager
def pinned(path):
    if os.name == "nt":
        from ctypes import wintypes as w

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        create = kernel.CreateFileW
        create.argtypes = [
            w.LPCWSTR,
            w.DWORD,
            w.DWORD,
            w.LPVOID,
            w.DWORD,
            w.DWORD,
            w.HANDLE,
        ]
        create.restype = w.HANDLE
        kernel.CloseHandle.argtypes = [w.HANDLE]
        with ExitStack() as handles:
            for directory in [*reversed(path.parents), path]:
                handle = create(str(directory), 0, 3, None, 3, 0x02200000, None)
                if handle == ctypes.c_void_p(-1).value:
                    raise ctypes.WinError(ctypes.get_last_error())
                handles.callback(kernel.CloseHandle, handle)
                require(
                    not directory.lstat().st_file_attributes
                    & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                    "Redirected directory",
                )
            yield lambda name: str(path / name), {}
    else:
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        fd = os.open(path.anchor, flags)
        try:
            for part in path.parts[1:]:
                next_fd = os.open(part, flags, dir_fd=fd)
                os.close(fd)
                fd = next_fd
            yield lambda name: name, {"dir_fd": fd}
        finally:
            os.close(fd)


def identity(info):
    require(
        stat.S_ISREG(info.st_mode)
        and info.st_nlink == 1
        and not getattr(info, "st_file_attributes", 0)
        & stat.FILE_ATTRIBUTE_REPARSE_POINT,
        "Unsafe file",
    )
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns]


def copy(src, target, a, check):
    with (
        pinned(src.parent) as (source, origin),
        pinned(target.parent) as (destination, folder),
    ):
        name = destination(target.name)
        if "replace_sha256" in a:
            expected = identity(os.stat(name, follow_symlinks=False, **folder))
            with os.fdopen(
                os.open(
                    name,
                    os.O_RDONLY
                    | getattr(os, "O_BINARY", 0)
                    | getattr(os, "O_NOFOLLOW", 0),
                    **folder,
                ),
                "rb",
            ) as original:
                require(
                    identity(os.fstat(original.fileno())) == expected
                    and hashlib.file_digest(original, "sha256").hexdigest()
                    == a["replace_sha256"],
                    "Overwrite target changed",
                )
        draft = destination("raya-" + uuid4().hex + ".tmp")
        raw_fd = os.open(
            draft,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0),
            0o600,
            **folder,
        )
        digest = hashlib.sha256()
        links = (
            {"src_dir_fd": folder["dir_fd"], "dst_dir_fd": folder["dir_fd"]}
            if folder
            else {}
        )
        try:
            with os.fdopen(raw_fd, "wb") as out:
                require(
                    identity(os.stat(source(src.name), follow_symlinks=False, **origin))
                    == a["version"],
                    "Unsafe or changed source",
                )
                with os.fdopen(
                    os.open(
                        source(src.name),
                        os.O_RDONLY
                        | getattr(os, "O_BINARY", 0)
                        | getattr(os, "O_NOFOLLOW", 0),
                        **origin,
                    ),
                    "rb",
                ) as data:
                    version = identity(os.fstat(data.fileno()))
                    require(version == a["version"], "Source changed")
                    remaining = version[2]
                    while remaining:
                        check()
                        block = data.read(min(131072, remaining))
                        require(block, "Source truncated")
                        out.write(block)
                        digest.update(block)
                        remaining -= len(block)
                    require(
                        not data.read(1)
                        and identity(os.fstat(data.fileno())) == version,
                        "Source changed",
                    )
                out.flush()
                os.fsync(out.fileno())
            check()
            if "source_sha256" in a:
                require(
                    digest.hexdigest() == a["source_sha256"],
                    "Completed artifact content changed",
                )
            if "replace_sha256" in a:
                require(
                    identity(os.stat(name, follow_symlinks=False, **folder))
                    == expected,
                    "Destination changed",
                )
                os.replace(draft, name, **links)
            else:
                os.link(draft, name, **links)
        finally:
            try:
                os.unlink(draft, **folder)
            except FileNotFoundError:
                pass
        return digest.hexdigest()
