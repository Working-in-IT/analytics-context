# Development and release checks

One build serves macOS and Windows. Edit the sources in `core/`, `skills/`, `methods/`, `docs/cli.md`, and `packaging/`. Clients install the generated files in `plugin/`. The marketplace manifests live in `.agents/` and `.claude-plugin/`. The root `ac.pyz` contains the same Python code as the copies bundled with each skill.

## Build from a checkout

Run these commands from the repository root on macOS.

```sh
python3 ac.pyz doctor
python3 -m unittest discover -s tests -t .
python3 -m tools.check_links
python3 -m tools.release
```

The link checker validates relative paths, case and heading links offline. Run `python3 -m tools.check_links --online` to request each distinct web URL after release assets are available. The release command compares the installable files with a clean build, writes a ZIP to `dist/`, verifies its contents, and prints its SHA-256 digest.

After changing the sources, run `python3 -m tools.release --sync` to refresh generated files. Review the diff. If a file has dropped out of the build, check it and remove the obsolete copy manually. Repeat the checks above and commit the updated installable files. Keep the core and manifest versions in sync.

The copies in `skills/*/references/` make skill instructions readable on GitHub. Edit the originals in `methods/` and `docs/cli.md`. The sync command updates both the source references and the installation bundle. A regular build checks that the copies match. To install a single skill, take it from `plugin/skills/` so it includes the executable.

## Rehearse writes and recovery

Use a temporary directory outside the repository.

```sh
work="$(mktemp -d)"
python3 -m tools.rehearse_store --archive "$PWD/ac.pyz" --out "$work/store"
```

This exercise uses fictional data and simulated consent. Run the [native NTFS checks](windows.md) separately. For each release, record the digest of the same ZIP and the results on each platform. Test writes and workspace transfers independently of plugin registration and runtime checks.
