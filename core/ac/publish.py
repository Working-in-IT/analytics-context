"""Exclusive publication. Darwin exchanges names, Windows retains a separate previous file."""
import ctypes as C
import errno
import os
import stat
import sys
import uuid

from . import paths
from .paths import Conflict, digest

if not paths.WINDOWS:
    LIB = C.CDLL(None, use_errno=True)
PREFIX = paths.STATE + "/"


def rename(src, name, dst, target, swap):
    if sys.platform != "darwin" or not hasattr(LIB, "renameatx_np"):
        raise Conflict("exchange_unavailable")
    # Darwin RENAME_SWAP=2 and RENAME_EXCL=4.
    if LIB.renameatx_np(src, os.fsencode(name), dst, os.fsencode(target), 2 if swap else 4):
        raise Conflict("publication_failed")


def directory(ctx, path, create=False):
    return paths.parent(ctx, path.removeprefix(PREFIX), internal=path.startswith(PREFIX),
                        create=create)


def identity(fd):
    info = os.fstat(fd)
    return [info.st_dev, info.st_ino]


def _plain(fd):
    # No lossy replacement of ACLs, file flags or extended attributes. Darwin
    # maintains its own provenance marker on newly created files.
    if sys.platform != "darwin" or os.fstat(fd).st_flags:
        raise Conflict("unsupported_metadata")
    names = C.create_string_buffer(4096)
    count = LIB.flistxattr(fd, names, len(names), 0)
    if count < 0 or set(names.raw[:count].split(b"\0")) - {b"", b"com.apple.provenance"}:
        raise Conflict("unsupported_metadata")
    LIB.acl_get_fd_np.restype = C.c_void_p
    acl = LIB.acl_get_fd_np(fd, 0x100)
    if acl:
        LIB.acl_free(C.c_void_p(acl))
        raise Conflict("unsupported_acl")
    if C.get_errno() != errno.ENOENT:
        raise Conflict("unknown_acl")


def snapshot(ctx, path, *, plain=False, metadata_only=False):
    try:
        with directory(ctx, path) as (fd, name):
            if paths.WINDOWS:
                return paths.windows.snapshot(fd, name, metadata_only, plain)
            if metadata_only:
                info = paths._stat(fd, name)
                return dict(mode=stat.S_IMODE(info.st_mode), uid=info.st_uid, gid=info.st_gid,
                            size=info.st_size, modified=info.st_mtime_ns)
            with os.fdopen(paths._open(fd, name), "rb") as f:
                info = os.fstat(f.fileno())
                if plain:
                    _plain(f.fileno())
                return dict(node=identity(f.fileno()), sha=digest(f.read()),
                            size=info.st_size, modified=info.st_mtime_ns,
                            mode=stat.S_IMODE(info.st_mode), uid=info.st_uid, gid=info.st_gid)
    except FileNotFoundError:
        return None


def probe(ctx):
    if paths.WINDOWS:
        return  # Each staged destination is checked on its pinned NTFS volume.
    with paths.parent(ctx, "lock", internal=True) as (fd, _):
        names = [".probe-" + uuid.uuid4().hex for _ in range(3)]
        try:
            for name in names[:2]:
                os.close(paths._open(fd, name, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            before = [paths._stat(fd, name).st_ino for name in names[:2]]
            rename(fd, names[0], fd, names[1], True)
            rename(fd, names[1], fd, names[2], False)
            after = [paths._stat(fd, name).st_ino for name in (names[2], names[0])]
            if before != after:
                raise Conflict("exchange_unavailable")
        finally:
            for name in names:
                try:
                    os.unlink(name, dir_fd=fd)
                except FileNotFoundError:
                    pass


def stage(ctx, path, slot, data):
    before = snapshot(ctx, path, plain=True)
    with directory(ctx, path, create=True) as (dst, _), directory(ctx, slot, create=True) as (src, name):
        if paths.WINDOWS:
            return paths.windows.stage(src, name, dst, path, slot, before, data)
        if identity(dst)[0] != identity(src)[0]:
            raise Conflict("different_volume")
        with os.fdopen(paths._open(src, name, os.O_WRONLY | os.O_CREAT | os.O_EXCL), "wb") as f:
            f.write(data)
            f.flush()
            fd = f.fileno()
            if before:
                if before["uid"] != os.geteuid() or before["mode"] & ~0o777:
                    raise Conflict("unsupported_owner_or_mode")
                if os.fstat(fd).st_gid != before["gid"]:
                    os.fchown(fd, -1, before["gid"])
                os.fchmod(fd, before["mode"])
            _plain(fd)
            os.fsync(fd)
        os.fsync(src)
        return dict(path=path, slot=slot, before=before, planned=snapshot(ctx, slot),
                    source_dir=identity(src), target_dir=identity(dst))


def install(ctx, target):
    if paths.WINDOWS:
        return paths.windows.install(ctx, target, directory)
    path, slot = target["path"], target["slot"]
    with directory(ctx, slot) as (src, name), directory(ctx, path) as (dst, basename):
        if (identity(src) != target["source_dir"] or identity(dst) != target["target_dir"]
                or snapshot(ctx, slot, plain=True) != target["planned"]
                or snapshot(ctx, path, plain=True) != target["before"]):
            raise Conflict("changed_target")
        rename(src, name, dst, basename, target["before"] is not None)
        os.fsync(dst)
        os.fsync(src)
