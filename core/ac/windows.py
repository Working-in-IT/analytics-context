"""Local NTFS backend for a trusted, single-owner workspace.

Pin the entire physical directory chain. Open leaves without following reparse
points. Publish by handle, never replacing a public path. The private state
directory belongs exclusively to cooperating clients holding the workspace lock.
"""
from contextlib import contextmanager, ExitStack
import ctypes as C
from ctypes import wintypes as W
import msvcrt
import os
from pathlib import Path
import stat
from types import SimpleNamespace
import uuid

from .paths import Invalid, Conflict, digest, key, windows_name

K = C.WinDLL("kernel32", use_last_error=True)
A = C.WinDLL("advapi32", use_last_error=True)
P, H, D, S = C.c_void_p, W.HANDLE, W.DWORD, W.LPCWSTR


def api(lib, name, result, *args):
    f = getattr(lib, name)
    f.restype, f.argtypes = result, args
    return f


create = api(K, "CreateFileW", H, S, D, D, P, D, D, H)
close = api(K, "CloseHandle", W.BOOL, H)
info = api(K, "GetFileInformationByHandle", W.BOOL, H, P)
query = api(K, "GetFileInformationByHandleEx", W.BOOL, H, D, P, D)
final = api(K, "GetFinalPathNameByHandleW", D, H, W.LPWSTR, D, D)
change = api(K, "SetFileInformationByHandle", W.BOOL, H, D, P, D)
lock_file = api(K, "LockFileEx", W.BOOL, H, D, D, D, D, P)
drive = api(K, "GetDriveTypeW", D, S)
volume = api(K, "GetVolumeInformationW", W.BOOL, S, P, D, P, P, P, W.LPWSTR, D)
security = api(A, "GetSecurityInfo", D, H, D, D, P, P, P, P, P)
sddl = api(A, "ConvertSecurityDescriptorToStringSecurityDescriptorW", W.BOOL, P, D, D, P, P)
free = api(K, "LocalFree", P, P)
READ, WRITE, DELETE = 0x80000000, 0x40000000, 0x10000
ATTR, CONTROL = 0x80, 0x20000
NEW, EXISTING, ALWAYS = 1, 3, 4
REPARSE, BACKUP = 0x00200000, 0x02000000


def check(ok):
    if not ok:
        raise C.WinError(C.get_last_error())


class Info(C.Structure):
    _fields_ = [(n, D) for n in (
        "attrs createdLo createdHi accessLo accessHi modifiedLo modifiedHi "
        "volume sizeHi sizeLo links indexHi indexLo").split()]


def details(h):
    i = Info()
    check(info(h, C.byref(i)))
    if i.attrs & (0x400 | 0x1000 | 0x40000 | 0x400000):  # reparse, offline, recall
        raise Invalid("unsafe_windows_path")
    directory = bool(i.attrs & 16)
    if not directory and i.links != 1:
        raise Invalid("unsafe_file")
    return SimpleNamespace(st_dev=i.volume, st_ino=(i.indexHi << 32) | i.indexLo,
        st_mode=(stat.S_IFDIR if directory else stat.S_IFREG) | (0o444 if i.attrs & 1 else 0o666),
        st_size=(i.sizeHi << 32) | i.sizeLo, st_nlink=i.links, attrs=i.attrs,
        st_mtime_ns=(((i.modifiedHi << 32) | i.modifiedLo) - 116444736000000000) * 100)


def native(p):
    return "\\\\?\\" + str(p)


def acquire(p, access=ATTR, share=1, disposition=EXISTING, *, directory=False, root=False):
    # Attribute-only handles need not participate in Windows share checks.
    # Request FILE_LIST_DIRECTORY so every ancestor actually denies delete/write.
    if directory:
        access |= 1
    h = create(native(p), access, share, None, disposition, REPARSE | BACKUP, None)
    if h == P(-1).value:
        raise C.WinError(C.get_last_error())
    try:
        i = details(h)
        if stat.S_ISDIR(i.st_mode) != directory:
            raise Invalid("unsafe_windows_path")
        buf = C.create_unicode_buffer(32768)
        length = final(h, buf, len(buf), 0)
        check(length)
        actual, expected = buf.value, native(p)
        if length >= len(buf) or (Path(actual) != Path(expected) if root else
                Path(actual).parent != Path(expected).parent or Path(actual).name != p.name):
            raise Invalid("ambiguous_path")
        return h
    except BaseException:
        close(h)
        raise


@contextmanager
def handle(*args, **kwargs):
    h = acquire(*args, **kwargs)
    try:
        yield h
    finally:
        close(h)


def identity(h):
    i = details(h)
    return [i.st_dev, i.st_ino]


def check_name(folder, name):
    windows_name(name)
    if any(n != name and key(n) == key(name) for n in os.listdir(native(folder))):
        raise Invalid("ambiguous_path")


class Directory(ExitStack):
    def __init__(self, root):
        super().__init__()
        if not root.is_absolute() or len(root.drive) != 2 or root.drive[0].upper() not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            raise Invalid("physical_root_required")
        fs = C.create_unicode_buffer(64)
        if drive(root.anchor) != 3:
            raise Invalid("local_ntfs_required")
        check(volume(root.anchor, None, 0, None, None, None, fs, len(fs)))
        if fs.value != "NTFS":
            raise Invalid("local_ntfs_required")
        self.path = Path(root.anchor)
        try:
            self.h = self.enter_context(handle(self.path, directory=True, root=True))
            for name in root.parts[1:]:
                windows_name(name)
                self.path /= name
                self.h = self.enter_context(handle(self.path, directory=True, root=True))
        except BaseException:
            self.close()
            raise

    def descend(self, name, create=False):
        check_name(self.path, name)
        self.path /= name
        if create:
            try:
                os.mkdir(native(self.path))
            except FileExistsError:
                pass
        self.h = self.enter_context(handle(self.path, directory=True))


@contextmanager
def parent(ctx, names, create=False):
    with Directory(ctx.root) as d:
        if identity(d.h) != identity(ctx.fd.h):
            raise Invalid("changed_root")
        for n in names[:-1]:
            d.descend(n, create)
        check_name(d.path, names[-1])
        yield d, names[-1]


def metadata(d, name):
    with handle(d.path / name, share=3) as h:
        return details(h)


def children(d, name):
    p = d.path / name
    # Probe type without traversing the final component. Validate again on the handle.
    if stat.S_ISDIR(os.lstat(native(p)).st_mode):
        d.descend(name)
        return sorted(os.listdir(native(p)))
    metadata(d, name)
    return None


def descriptor(h):
    # Compare owner, group and DACL including inheritance/protection flags.
    sd, text = P(), P()
    err = security(h, 1, 7, None, None, None, None, C.byref(sd))
    if err:
        raise C.WinError(err)
    try:
        check(sddl(sd, 1, 7, C.byref(text), None))
        return digest(C.wstring_at(text).encode())
    finally:
        free(text)
        free(sd)


def plain(h):
    if details(h).attrs & ~(0x20 | 0x80):  # archive or normal only
        raise Conflict("unsupported_metadata")
    streams = C.create_string_buffer(65536)
    check(query(h, 7, streams, len(streams)))  # FileStreamInfo
    if D.from_buffer(streams).value or C.wstring_at(C.addressof(streams)+24,
            D.from_buffer(streams, 4).value // 2) != "::$DATA":
        raise Conflict("unsupported_metadata")


def file(d, name, flags=os.O_RDONLY):
    write = flags & (os.O_WRONLY | os.O_RDWR)
    access = READ | (WRITE if write else 0)
    disposition = NEW if flags & os.O_EXCL else ALWAYS if flags & os.O_CREAT else EXISTING
    h = acquire(d.path / name, access, 3 if name == "lock" else 1, disposition)
    try:
        return msvcrt.open_osfhandle(h, os.O_BINARY | (flags & (os.O_WRONLY | os.O_RDWR)))
    except BaseException:
        close(h)
        raise


def lock(fd, write):
    # Synchronous handle, blocking shared/exclusive byte range, released on close.
    overlap = (C.c_size_t * 5)()
    check(lock_file(msvcrt.get_osfhandle(fd), 2 if write else 0, 0, 1, 0, overlap))


def same_lock(fd, d, name):
    with handle(d.path / name, share=3) as h:
        return identity(msvcrt.get_osfhandle(fd)) == identity(h)


def snapshot_handle(h, metadata_only=False, require_plain=False):
    if require_plain:
        plain(h)
    i = details(h)
    result = dict(node=identity(h), size=i.st_size, modified=i.st_mtime_ns,
                  mode=stat.S_IMODE(i.st_mode), windows_acl=descriptor(h))
    if not metadata_only:
        # Duplicate the handle so closing the Python stream leaves the rename handle live.
        other = H()
        check(duplicate(H(-1), h, H(-1), C.byref(other), 0, False, 2))
        try:
            fd = msvcrt.open_osfhandle(other.value, os.O_RDONLY | os.O_BINARY)
        except BaseException:
            close(other)
            raise
        with os.fdopen(fd, "rb") as stream:
            stream.seek(0)
            result["sha"] = digest(stream.read())
    return result


duplicate = api(K, "DuplicateHandle", W.BOOL, H, H, H, P, D, W.BOOL, D)


def snapshot(d, name, metadata_only, require_plain):
    with handle(d.path / name, CONTROL | (ATTR if metadata_only else READ)) as h:
        return snapshot_handle(h, metadata_only, require_plain)


class Rename(C.Structure):
    _fields_ = [("replace", D), ("root", H), ("length", D), ("name", W.WCHAR)]


def move(h, target, *, private_replace=False):
    raw = native(target).encode("utf-16-le")
    buf = C.create_string_buffer(C.sizeof(Rename) + len(raw))
    r = Rename.from_buffer(buf)
    r.replace, r.length = int(private_replace), len(raw)
    C.memmove(C.addressof(buf) + Rename.name.offset, raw, len(raw))
    check(change(h, 3, buf, len(buf)))  # FileRenameInfo


def write_new(d, name, data):
    with os.fdopen(file(d, name, os.O_WRONLY | os.O_CREAT | os.O_EXCL), "wb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())


def state_write(d, name, data):
    # Only private state is replaceable. It is serialized by the workspace lock.
    tmp = ".tmp-" + uuid.uuid4().hex
    write_new(d, tmp, data)
    with handle(d.path / tmp, READ | DELETE) as h:
        plain(h)
        try:
            with handle(d.path / name, CONTROL | ATTR) as old:
                plain(old)
                if descriptor(old) != descriptor(h):
                    raise Conflict("unsupported_acl")
        except FileNotFoundError:
            replace = False
        else:
            replace = True
        move(h, d.path / name, private_replace=replace)


def compatible(src, dst):
    if identity(src.h)[0] != identity(dst.h)[0]:
        raise Conflict("different_volume")
    with handle(src.path, ATTR | CONTROL, directory=True) as a, \
            handle(dst.path, ATTR | CONTROL, directory=True) as b:
        if descriptor(a) != descriptor(b):
            raise Conflict("unsupported_acl")


def stage(src, name, dst, path, slot, before, data):
    compatible(src, dst)
    write_new(src, name, data)
    planned = snapshot(src, name, False, True)
    if before and before["windows_acl"] != planned["windows_acl"]:
        raise Conflict("unsupported_acl")
    return dict(path=path, slot=slot + ".previous", staging=slot, before=before,
                planned=planned, source_dir=identity(src.h), target_dir=identity(dst.h))


def install(ctx, t, directory):
    # Each move is exclusive. Recovery can observe the gap and finish the second.
    with directory(ctx, t["staging"]) as (src, name), directory(ctx, t["slot"]) as (saved, prior), \
            directory(ctx, t["path"]) as (dst, target):
        if (identity(src.h) != t["source_dir"] or identity(saved.h) != t["source_dir"]
                or identity(dst.h) != t["target_dir"]):
            raise Conflict("changed_directory")
        compatible(src, dst)
        with handle(src.path / name, READ | DELETE) as planned:
            if snapshot_handle(planned, require_plain=True) != t["planned"]:
                raise Conflict("changed_stage")
            if t["before"]:
                try:
                    old = acquire(dst.path / target, READ | DELETE)
                except FileNotFoundError:
                    if snapshot(saved, prior, False, True) != t["before"]:
                        raise Conflict("changed_target")
                else:
                    try:
                        if snapshot_handle(old, require_plain=True) != t["before"]:
                            raise Conflict("changed_target")
                        move(old, saved.path / prior)
                    finally:
                        close(old)
            move(planned, dst.path / target)
