# Analytics Context 1.0.0-alpha.1 on Windows

The Windows backend targets local NTFS. **Native Windows testing and transfers between macOS and Windows are still pending.** Use a separate copy in a trusted directory with one owner. For a live demonstration, use a Mac where you have already tested the workflow.

## Before you start

1. Close editors and other clients. Finish any pending groups before transferring the project. Copy the entire directory, including `.analytics-context`, its empty `lock` file, and the history. Update every reader and writer. Older clients may misinterpret intermediate Windows states.
2. Choose an ordinary directory on a fixed local NTFS drive, outside any sync service. The program cannot detect every sync provider. Avoid UNC paths, network drives, WSL paths, FAT, links, junctions, mount points, and cloud placeholders. Pass the absolute physical path to `--root`, for example `C:\Work\My project`. In JSON, use relative paths with `/` and exact case. Avoid short aliases, device names, alternate streams named with a colon, and trailing dots or spaces.
3. Install Python 3.11 or newer with SQLite FTS5 and serialization support. Select the interpreter explicitly on Windows. Run the following in PowerShell from the extracted bundle directory.

```powershell
$OutputEncoding = [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
py -3 -X utf8 .\ac.pyz doctor
```

For this prerelease, expect `version=1.0.0-alpha.1`, `platform=win32`, `backend=windows-ntfs`, and `workspace_checked=false`. This loads the platform backend and tests Python and SQLite in memory. Check project permissions, actual writes, Codex behavior, and skill installation separately. See the [CLI protocol](cli.md) for sending JSON.

## How the backend handles files

- The core holds directory handles open from the drive root onward. It checks final names and file identities and rejects reparse points and files with multiple hard links. A shared lock allows concurrent readers. An exclusive lock serializes writes using the existing `lock` file. Keep that file in place. Microsoft documents [CreateFileW](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew), [final path lookup](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-getfinalpathnamebyhandlew), and [LockFileEx](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-lockfileex).
- Before moving a file, the core compares directory owners, groups, and discretionary access control lists (DACLs). For replacements it also compares the files. A mismatch, extra stream, or unusual attribute on the file being replaced blocks the write. Files extracted from downloads may carry a `Zone.Identifier` stream. Check provenance and local policy before taking any action. Never strip protection automatically. See [GetSecurityInfo](https://learn.microsoft.com/en-us/windows/win32/api/aclapi/nf-aclapi-getsecurityinfo) and [file stream information](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-file_stream_info).
- To install a workspace file, the core [renames it by handle](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-file_rename_info) and refuses to overwrite an existing name. For an append, the journal records both versions first. The core moves the original to a private `*.previous` copy, then moves the prepared file into the vacant path. **The workspace file may briefly disappear.** Avoid opening it directly during writes. If another process creates a file in that gap, the core leaves it in place. Ordinary replacement is confined to locked private state. [ReplaceFileW](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-replacefilew) can merge metadata and leave several possible states on failure. The core checks each move separately.
- Use ordinary directories with consistent inherited permissions. The protocol does not cover SACL auditing, special security labels, extended NTFS attributes, a hostile process running as the owner, permission changes during an operation, or direct edits to private state. Flushing file contents cannot guarantee that every rename survives power loss. Keep an independent backup.

## Troubleshooting and transfers

For `invalid`, `denied`, or `inspect_again`, check the physical path, case, permissions, streams, and open editors. The CLI hides details of inaccessible objects.

After an interruption, preserve the entire directory. Inspect the group with `recover` and `action=inspect-conflict`. Close editors and retry `recover` without `action`, using the original IDs and agreed permissions. A prepared group resumes only if versions and dependencies match. If they differ, keep both versions, compare the targets, and follow the [CLI reconciliation procedure](cli.md). Keep the private copies.

When moving completed history between macOS and Windows, check permissions manually. Unix UID/GID values have no direct DACL equivalent. The core compares retained copies by size and SHA-256. A restricted reader may only be able to compare size and modification time. If extraction loses timestamp precision, a group may still need review. Transfers within one platform retain additional permission checks. Moving between Windows owners with different ACLs may also require review.

Preserve the exact bytes of sources and history. Converting LF to CRLF on checkout changes hashes. For demonstrations, use a verified archive without line-ending conversion. Recheck evidence whenever its source changes.

## Native acceptance checks

Run these commands from the cloned repository root in PowerShell under a standard user account. Use a temporary directory on local NTFS.

```powershell
$env:AC_TEST_APP = (Resolve-Path '.\ac.pyz').Path
py -3 -X utf8 -m unittest -v tests.test_windows tests.test_runtime
if ($LASTEXITCODE -ne 0) { throw 'Tests failed' }
```

Check that no native NTFS tests were skipped. Unit tests use the source core. CLI and runtime checks use the specified archive. The tests use a temporary directory with Cyrillic characters and exercise creation, replay, appending, reopening, CRLF, stale evidence, application permissions, concurrent processes, junctions, hard links, held directory handles, open editors, streams, DACL changes, interruption, and competing file creation. The interruption test raises an exception after a real rename.

Separately verify the release ZIP digest, extract it, and check hidden files. Repeat the workflow in a fresh chat. Test OS-level read denial, process termination, recovery, and transfers of a closed workspace in both directions. Record the OS, filesystem, Python and client versions, integration method, commands, and results. Report archive and Desktop results separately from source tests.
