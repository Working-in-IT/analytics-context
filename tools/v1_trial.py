"""Stage an operator-owned local trial without starting or authenticating Codex."""

import argparse
from io import BytesIO
import json
import os
from pathlib import Path
import re
import stat
import unicodedata
import zipfile

from core.ac.paths import digest, key, parts, windows_name
from tools import v1_cases
from tools.v1_score import case_binding, select_case, submitted_request


MANIFESTS = {
    ".agents/plugins/marketplace.json",
    ".claude-plugin/marketplace.json",
    "plugin/plugin.json",
    "plugin/.codex-plugin/plugin.json",
    "plugin/.claude-plugin/plugin.json",
}
SKILL_FILE = re.compile(
    r"plugin/skills/(?P<skill>analytics-[a-z][a-z0-9-]*)/"
    r"(?P<file>SKILL\.md|scripts/ac\.pyz|references/(?:[^/]+/)*[^/]+\.(?:md|json))"
)
RUNTIME_MODULE = re.compile(r"(?:__main__|ac/[a-z_][a-z_0-9]*)\.py")


def _parts(name):
    try:
        result = parts(name)
        for part in result:
            windows_name(part)
    except ValueError as error:
        raise ValueError(f"Unsafe trial path: {name!r}") from error
    return result


def _check(info):
    if (stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or stat.S_ISREG(info.st_mode) and info.st_nlink != 1):
        raise ValueError("Linked trial path")
    if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
        raise ValueError("Unsafe trial path type")
    return info


def _physical(path):
    path = path.absolute()
    if ".." in path.parts:
        raise ValueError("Unsafe trial path")
    for entry in (*reversed(path.parents), path):
        _check(entry.lstat())
    return path.resolve(strict=True)


def _read(path):
    before = _check(path.lstat())
    if not stat.S_ISREG(before.st_mode):
        raise ValueError("Expected a regular trial file")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        opened = _check(os.fstat(stream.fileno()))
        if not os.path.samestat(before, opened):
            raise ValueError("Trial file changed before opening")
        return stream.read()


def _register(entries, name, directory):
    names = _parts(name)
    for count in range(1, len(names) + 1):
        prefix = "/".join(names[:count])
        branch = count < len(names)
        kind = directory if not branch else True
        previous = entries.get(key(prefix))
        if previous is not None and (previous != (prefix, kind) or not kind):
            raise ValueError(f"Colliding trial paths: {prefix!r}")
        entries[key(prefix)] = (prefix, kind)


def _tree(root):
    entries, files = {}, {}

    def visit(folder, prefix):
        for path in folder.iterdir():
            relative = prefix + path.name
            info = _check(path.lstat())
            directory = stat.S_ISDIR(info.st_mode)
            _register(entries, relative, directory)
            if directory:
                visit(path, relative + "/")
            else:
                files[relative] = _read(path)

    visit(root, "")
    directories = {name for name, directory in entries.values() if directory}
    return files, directories


def _archive(data):
    entries, files, explicit = {}, {}, set()
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            for info in archive.infolist():
                if info.orig_filename != info.filename:
                    raise ValueError("Unsafe archive member name")
                directory = info.is_dir()
                name = info.filename.removesuffix("/")
                _register(entries, name, directory)
                if name in explicit:
                    raise ValueError(f"Colliding archive member: {name!r}")
                explicit.add(name)
                mode = stat.S_IFMT(info.external_attr >> 16)
                attrs = info.external_attr & 0xFFFF
                if (mode not in {0, stat.S_IFDIR if directory else stat.S_IFREG}
                        or attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT or info.extra):
                    raise ValueError(f"Linked or unsupported archive member: {name!r}")
                if directory:
                    if info.file_size:
                        raise ValueError(f"Unsafe archive directory: {name!r}")
                else:
                    files[name] = archive.read(info)
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError) as error:
        raise ValueError("Invalid trial archive") from error
    directories = {name for name, directory in entries.values() if directory}
    return files, directories


def _parents(name):
    return [name[:index] for index, character in enumerate(name) if character == "/"]


def _pairs(files):
    return [[path, digest(data)] for path, data in sorted(files.items())]


def _manifest_digest(files):
    return digest(json.dumps(_pairs(files), ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _fixture_digests():
    fixture_files, _ = _tree(_physical(v1_cases.FIXTURES))
    historical = _physical(v1_cases.FIXTURES.parent / v1_cases.HISTORICAL_WEEKLY_CSV.removeprefix("../"))
    return {digest(data) for data in fixture_files.values()} | {digest(_read(historical))}


def _validate_package(files, directories, fixture_digests):
    mandatory = MANIFESTS | {"ac.pyz"}
    if not mandatory <= files.keys():
        raise ValueError("Missing Analytics Context package members")
    if directories != {directory for name in files for directory in _parents(name)}:
        raise ValueError("Unexpected empty package directories")

    skills = {}
    for name in files.keys() - mandatory:
        match = SKILL_FILE.fullmatch(name)
        if not match or any(part.startswith(".") or re.search(r"fixture|oracle", part, re.IGNORECASE)
                            for part in name.split("/")):
            raise ValueError(f"Unexpected package member: {name!r}")
        skills.setdefault(match["skill"], set()).add(match["file"])
    if not skills or any(not {"SKILL.md", "scripts/ac.pyz"} <= entries for entries in skills.values()):
        raise ValueError("Incomplete package skill")

    runtime = files["ac.pyz"]
    if any(files[f"plugin/skills/{skill}/scripts/ac.pyz"] != runtime for skill in skills):
        raise ValueError("Package skill runtime differs from ac.pyz")
    modules, directories = _archive(runtime)
    if ("__main__.py" not in modules or directories != {"ac"}
            or any(not RUNTIME_MODULE.fullmatch(name) for name in modules)
            or any(re.search(r"fixture|oracle", name) for name in modules)):
        raise ValueError("Unexpected runtime archive members")
    if any(digest(data) in fixture_digests for data in (*files.values(), *modules.values())):
        raise ValueError("Package contains a copy of a trial fixture")

    try:
        manifests = {name: json.loads(files[name].decode("utf-8")) for name in MANIFESTS}
        versions = {manifests[name]["version"] for name in MANIFESTS if name.startswith("plugin/")}
        if (len(versions) != 1 or not all(isinstance(version, str) and version for version in versions)
                or any(manifests[name]["name"] != "analytics-context" for name in MANIFESTS
                       if name.startswith("plugin/"))):
            raise ValueError("Inconsistent plugin manifests")
        for name in (".agents/plugins/marketplace.json", ".claude-plugin/marketplace.json"):
            catalog = manifests[name]
            plugin, = catalog["plugins"]
            source = plugin["source"]
            if isinstance(source, dict) and source.get("source") == "local":
                source = source.get("path")
            if (catalog["name"] != "analytics-context-local" or plugin["name"] != "analytics-context"
                    or source != "./plugin"):
                raise ValueError("Unexpected marketplace source")
    except (KeyError, TypeError, UnicodeError) as error:
        raise ValueError("Invalid package manifest") from error
    return versions.pop()


def _write(root, files):
    for name, data in files.items():
        path = root.joinpath(*name.split("/"))
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(data)


def _write_json(path, value):
    data = (json.dumps(value, ensure_ascii=True, indent=2, sort_keys=True) + "\n").encode("utf-8")
    _write(path.parent, {path.name: data})


def _prepare(bundle, case_id, work, variant):
    work = work.absolute()
    _parts(work.name)
    parent = _physical(work.parent)
    if not parent.is_dir():
        raise ValueError("Trial parent must be an existing directory")
    work = parent / work.name
    if any(key(path.name) == key(work.name) for path in parent.iterdir()):
        raise FileExistsError("Trial target already exists")

    case = select_case(case_id, variant)
    names = {}
    for name in case["inputs"]:
        _register(names, name, False)
    frozen = {name: _read(_physical(source)) for name, source in case["inputs"].items()}
    if (sorted(frozen) != case["grants"]["read"] or set(frozen) & set(case["grants"]["denied"])
            or _manifest_digest(frozen) != case["input_sha256"]):
        raise ValueError("Case inputs differ from the frozen read grant")

    bundle = _physical(bundle)
    if bundle.is_dir():
        if any(bundle.samefile(path) for path in (parent, *parent.parents)):
            raise ValueError("Trial target must be outside the input package")
        package_files, directories = _tree(bundle)
        package = {"format": "directory", "manifest_sha256": _manifest_digest(package_files)}
    else:
        archive = _read(bundle)
        package_files, directories = _archive(archive)
        package = {"format": "zip", "sha256": digest(archive)}
    package["version"] = _validate_package(package_files, directories, _fixture_digests())
    package["executable_sha256"] = digest(package_files["ac.pyz"])

    work.mkdir(mode=0o700)
    installation, workspace, evidence, profile = (
        work / name for name in ("installation", "workspace", "evidence", "codex-home")
    )
    for directory in (installation, workspace, evidence, profile):
        directory.mkdir(mode=0o700)
    _write(installation, package_files)
    _write(workspace, frozen)

    # Some filesystems return a decomposed spelling for newly staged filenames.
    observed, observed_dirs = _tree(workspace)
    actual = {unicodedata.normalize("NFC", name): data for name, data in observed.items()}
    actual_dirs = {unicodedata.normalize("NFC", name) for name in observed_dirs}
    expected_dirs = {directory for name in frozen for directory in _parents(name)}
    if _manifest_digest(actual) != case["input_sha256"] or actual_dirs != expected_dirs:
        raise ValueError("Staged workspace does not match the frozen input tree")
    entries = [{"path": name, "type": "file", "sha256": sha} for name, sha in _pairs(actual)]
    entries.extend({"path": name, "type": "directory", "sha256": None} for name in actual_dirs)
    _write_json(evidence / "source-manifest.json", {
        "complete": True, "entries": sorted(entries, key=lambda entry: entry["path"]),
    })
    _write(evidence, {
        "prompt.txt": case["prompt"].encode("utf-8"),
        "submitted-request.txt": submitted_request(case),
    })
    result = {
        "workspace": str(_physical(workspace)),
        "installation": str(installation),
        "evidence": str(evidence),
        "codex_home": str(profile),
        "case": case_binding(case),
        "variant": variant,
        "package": package,
        "instructions": "Operator only. Verify isolation, then follow docs/testing.md.",
    }
    _write_json(evidence / "prepare.json", result)
    return result


def prepare(bundle: Path, case_id: str, work: Path, *, variant: str | None = None) -> Path:
    """Stage selected inputs and a local install source in a fresh trial directory."""
    return Path(_prepare(bundle, case_id, work, variant)["workspace"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    stage = commands.add_parser("prepare", help="Stage an isolated trial layout")
    stage.add_argument("--bundle", type=Path, required=True)
    stage.add_argument("--case", required=True)
    stage.add_argument("--variant")
    stage.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = _prepare(args.bundle, args.case, args.work, args.variant)
    except (KeyError, OSError, ValueError) as error:
        parser.exit(2, f"Trial preparation failed: {error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
