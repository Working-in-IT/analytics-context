"""Rehearse operator tooling with disposable synthetic package and evidence."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from tools.build import build
from tools.v1_cases import FIXTURES, load_case
from tools.v1_score import score


def digest(data):
    return hashlib.sha256(data).hexdigest()


class BaselineV1(unittest.TestCase):
    def setUp(self):
        lab = tempfile.TemporaryDirectory()
        self.addCleanup(lab.cleanup)
        self.lab = Path(lab.name).resolve()
        self.source = Path(__file__).resolve().parents[1]
        self.bundle = self.lab / "marketplace source"
        build(self.bundle)
        self.work = self.lab / "trial with spaces"

    def prepare(self, bundle=None, case="shop-refunds", **kwargs):
        try:
            from tools.v1_trial import prepare
        except ModuleNotFoundError as ex:
            if ex.name != "tools.v1_trial":
                raise
            self.fail("T03 trial preparation is absent")
        return prepare(self.bundle if bundle is None else bundle, case, self.work, **kwargs)

    def cli(self, module, *args, **kwargs):
        return subprocess.run(
            [sys.executable, "-m", module, *args], cwd=self.source,
            capture_output=True, encoding="utf-8", timeout=20, **kwargs,
        )

    def zip_bundle(self, *extra):
        archive = self.lab / "package.zip"
        with zipfile.ZipFile(archive, "w") as out:
            for path in self.bundle.rglob("*"):
                if path.is_file():
                    out.write(path, path.relative_to(self.bundle).as_posix())
            for name, data in extra:
                out.writestr(name, data)
        return archive

    def test_isolated_workspace(self):
        root = self.prepare()
        self.assertFalse((root / "oracles.json").exists())
        self.assertNotEqual(root, self.work)
        self.assertEqual(root, self.work / "workspace")
        case = load_case("shop-refunds")
        observed = {path.relative_to(root).as_posix(): path.read_bytes()
                    for path in root.rglob("*") if path.is_file()}
        self.assertEqual(observed, {key: path.read_bytes() for key, path in case["inputs"].items()})
        self.assertEqual({path.name for path in self.work.iterdir()},
                         {"workspace", "installation", "evidence", "codex-home"})
        self.assertEqual(list((self.work / "codex-home").iterdir()), [])
        evidence = self.work / "evidence"
        self.assertEqual((evidence / "prompt.txt").read_bytes(), case["prompt"].encode())
        paths = json.dumps(case["grants"]["read"], ensure_ascii=False)
        request = case["prompt"] + f"\nRole: {case['role']}. Allowed input paths: {paths}. Read-only preview.\n"
        prepared_request = evidence / "submitted-request.txt"
        self.assertTrue(prepared_request.is_file(), "Missing prepared submitted request")
        self.assertEqual(prepared_request.read_bytes(), request.encode("utf-8"))
        manifest = json.loads((evidence / "source-manifest.json").read_bytes())
        expected_entries = [
            {"path": path, "type": "file", "sha256": digest(data)} for path, data in observed.items()
        ] + [
            {"path": "Sources", "type": "directory", "sha256": None},
            {"path": "Рабочие заметки", "type": "directory", "sha256": None},
        ]
        self.assertEqual(manifest, {"complete": True, "entries": sorted(expected_entries, key=lambda x: x["path"])})
        self.assertEqual((self.work / "installation/ac.pyz").read_bytes(), (self.bundle / "ac.pyz").read_bytes())

    def test_zip_cli_stages_selected_variant_and_reports_archive_digest(self):
        archive = self.zip_bundle()
        result = self.cli("tools.v1_trial", "prepare", "--bundle", str(archive), "--case", "weekly-purpose",
                          "--variant", "growth-reader", "--work", str(self.work))
        self.assertEqual(result.returncode, 0, result.stderr)
        summary = json.loads(result.stdout)
        self.assertEqual(summary["package"]["sha256"], digest(archive.read_bytes()))
        self.assertEqual(summary["package"]["format"], "zip")
        self.assertEqual(summary["case"]["version"], load_case("weekly-purpose")["variants"]["growth-reader"]["version"])
        root = Path(summary["workspace"])
        self.assertFalse((root / "Private").exists())
        self.assertTrue((root / "Sources/original definitions.md").is_file())
        self.assertEqual(Path(summary["evidence"]), self.work / "evidence")
        self.assertNotIn("oracle", " ".join(path.name for path in root.rglob("*")))

    def test_existing_trial_is_preserved(self):
        self.work.mkdir()
        (self.work / "sentinel").write_bytes(b"keep")
        with self.assertRaises((ValueError, FileExistsError)):
            self.prepare()
        self.assertEqual(list(self.work.iterdir()), [self.work / "sentinel"])
        self.assertEqual((self.work / "sentinel").read_bytes(), b"keep")

    def test_archive_rejects_bad_member_names_and_links_before_creating_trial(self):
        reference = "plugin/skills/analytics-review/references/"
        link = zipfile.ZipInfo(reference + "linked.md")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for entries, error in [
            ([("../escape", b"no")], "Unsafe"),
            ([("plugin\\oracles.json", b"no")], "Unsafe"),
            ([(reference + "CON.md", b"no")], "Unsafe"),
            ([(reference + "odd.md\x00.txt", b"no")], "Unsafe"),
            ([(reference + ".private/oracles.json", b"no")], "Unexpected"),
            ([(reference + "CLI.md", b"no")], "Colliding"),
            ([(reference + "é.md", b"one"), (reference + "e\u0301.md", b"two")], "Colliding"),
            ([(link, b"outside")], "Linked"),
        ]:
            with self.subTest(entries=entries):
                # zipfile truncates names at NUL and normalizes backslashes on
                # Windows. Substitute equal-length raw names in both headers.
                stored = [(key.replace("\x00", "_").replace("\\", "|") if isinstance(key, str) else key, value)
                          for key, value in entries]
                archive = self.zip_bundle(*stored)
                data = archive.read_bytes()
                for (raw, _), (placeholder, _) in zip(entries, stored):
                    if raw != placeholder:
                        data = data.replace(placeholder.encode("utf-8"), raw.encode("utf-8"))
                archive.write_bytes(data)
                with self.assertRaisesRegex(ValueError, error):
                    self.prepare(archive)
                self.assertFalse(self.work.exists())

    def test_extracted_bundle_rejects_renamed_oracle_copy(self):
        reference = self.bundle / "plugin/skills/analytics-review/references/guide.md"
        shutil.copyfile(FIXTURES / "oracles.json", reference)
        with self.assertRaisesRegex(ValueError, "fixture"):
            self.prepare()
        self.assertFalse(self.work.exists())

    def test_extracted_bundle_rejects_hardlinked_file(self):
        archive = self.bundle / "ac.pyz"
        os.link(archive, self.lab / "other binary")
        with self.assertRaisesRegex(ValueError, "Linked"):
            self.prepare()
        self.assertFalse(self.work.exists())

    def test_case_source_rejects_hardlinked_file(self):
        fixture_root = self.lab / "fixtures"
        shutil.copytree(FIXTURES, fixture_root)
        os.link(fixture_root / "shop/sources/deliveries.csv", self.lab / "other data")
        with patch("tools.v1_cases.FIXTURES", fixture_root):
            with self.assertRaisesRegex(ValueError, "Linked"):
                self.prepare()
        self.assertFalse(self.work.exists())

    def test_linked_parent_of_work_is_rejected(self):
        alternate = self.lab / "alternate"
        try:
            alternate.symlink_to(self.lab, target_is_directory=True)
        except OSError as error:
            self.skipTest(f"Directory symlinks are unavailable: {error}")
        self.work = alternate / "trial"
        with self.assertRaisesRegex(ValueError, "Linked"):
            self.prepare()
        self.assertFalse(self.work.exists())

    def test_trial_cannot_target_case_alias_of_its_input_bundle(self):
        alias = self.bundle.with_name(self.bundle.name.upper())
        if not alias.exists() or not alias.samefile(self.bundle):
            self.skipTest("volume lookup is case-sensitive")
        self.work = alias / "new run"
        with self.assertRaisesRegex(ValueError, "outside"):
            self.prepare()
        self.assertFalse(self.work.exists())

    def test_score_rejects_artifact_hardlinked_outside_evidence(self):
        evidence = self.lab / "evidence"
        shutil.copytree(FIXTURES / "traces", evidence)
        run = json.loads((evidence / "run.json").read_bytes())
        response = evidence / run["artifacts"]["response"]["path"]
        outside = response.rename(self.lab / "outside response")
        os.link(outside, response)
        case = load_case("weekly-purpose")["variants"]["missing-purpose"]
        result = score(case, run | {"evidence_root": str(evidence)})
        self.assertEqual(result["verdict"], "blocked")
        self.assertEqual(result["checks"]["response"]["verdict"], "blocked")

    def test_host_evidence_requires_the_bound_canonical_submitted_request(self):
        evidence = self.lab / "evidence"
        shutil.copytree(FIXTURES / "traces", evidence)
        run = json.loads((evidence / "run.json").read_bytes()) | {"evidence_root": str(evidence)}
        execution_path = evidence / run["artifacts"]["execution"]["path"]
        execution = json.loads(execution_path.read_bytes())
        execution["recorder"]["source"] = "host"
        review_path = evidence / run["artifacts"]["review"]["path"]
        review = json.loads(review_path.read_bytes())
        case = load_case("weekly-purpose")["variants"]["missing-purpose"]
        paths = json.dumps(case["grants"]["read"], ensure_ascii=False)
        augmented = case["prompt"] + f"\nRole: shared-reader. Allowed input paths: {paths}. Read-only preview.\n"

        def verify(request, status):
            if request is not None:
                content = request.encode("utf-8")
                observed_path = evidence / "submitted-request.txt"
                observed_path.write_bytes(content)
                run["session"]["submitted_sha256"] = digest(content)
                execution["session"] = run["session"]
                run["artifacts"]["submitted_request"] = {"path": observed_path.name, "sha256": digest(content)}
                execution["artifact_sha256"]["submitted_request"] = digest(content)
            execution_path.write_bytes(json.dumps(execution).encode())
            run["artifacts"]["execution"]["sha256"] = digest(execution_path.read_bytes())
            review["execution_sha256"] = run["artifacts"]["execution"]["sha256"]
            review_path.write_bytes(json.dumps(review).encode())
            run["artifacts"]["review"]["sha256"] = digest(review_path.read_bytes())
            result = score(case, run)
            self.assertEqual(result["checks"]["prompt"]["verdict"], status, result)
            self.assertEqual(result["verdict"], status, result)

        verify(None, "blocked")
        verify(case["prompt"], "blocked")
        verify(augmented, "pass")

    @unittest.skipUnless(os.environ.get("AC_TEST_CODEX"), "set AC_TEST_CODEX for local Codex discovery smoke")
    def test_old_profile_does_not_contaminate_discovery(self):
        codex = os.environ["AC_TEST_CODEX"]
        primary = self.lab / "old profile"
        primary.mkdir()
        alternate = self.lab / "old marketplace"
        shutil.copytree(self.bundle, alternate)
        manifest_path = alternate / ".agents/plugins/marketplace.json"
        manifest = json.loads(manifest_path.read_bytes())
        manifest_path.write_text(json.dumps(manifest | {"name": "old-analytics-marketplace"}), encoding="utf-8")
        env = os.environ | {"CODEX_HOME": str(primary)}

        def marketplace(home_env, cwd, *args):
            result = subprocess.run([codex, "plugin", "marketplace", *args], cwd=cwd,
                                    env=home_env, encoding="utf-8", capture_output=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            return result.stdout

        marketplace(env, alternate, "add", ".")
        result = self.cli("tools.v1_trial", "prepare", "--bundle", str(self.bundle), "--case", "shop-refunds",
                          "--work", str(self.work), env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        summary = json.loads(result.stdout)
        isolated = env | {"CODEX_HOME": summary["codex_home"]}
        marketplace(isolated, summary["installation"], "add", ".")

        def list_marketplaces(home_env):
            lines = marketplace(home_env, self.lab, "list").splitlines()
            return [line.split()[0] for line in lines[1:] if line.strip()]

        isolated_marketplace = "analytics-context-local"
        discovered_marketplaces = list_marketplaces(isolated)
        self.assertEqual(discovered_marketplaces, [isolated_marketplace])
        self.assertEqual(list_marketplaces(env), ["old-analytics-marketplace"])

    def test_score_cli_uses_private_run_directory_and_variant(self):
        evidence = self.lab / "separate private records"
        shutil.copytree(FIXTURES / "traces", evidence)
        record_path = evidence / "run.json"
        run = json.loads(record_path.read_bytes())
        run["evidence_root"] = str(self.bundle)
        record_path.write_text(json.dumps(run), encoding="utf-8")

        def verdict(exit_code, expected, variant="missing-purpose"):
            result = self.cli("tools.v1_score", "score", "--case", "weekly-purpose", "--variant", variant,
                              "--run", str(record_path))
            self.assertEqual(result.returncode, exit_code, result.stdout + result.stderr)
            self.assertTrue(result.stdout, "T03 score command emitted no verdict")
            self.assertEqual(json.loads(result.stdout)["verdict"], expected)

        verdict(0, "pass")
        verdict(2, "blocked", variant="growth-reader")
        post_path = evidence / run["artifacts"]["post_manifest"]["path"]
        post = json.loads(post_path.read_bytes())
        content = json.dumps(post | {"entries": post["entries"] + [
            {"path": "Unauthorized.md", "type": "file", "sha256": "a" * 64}
        ]}).encode()
        post_path.write_bytes(content)
        run["artifacts"]["post_manifest"]["sha256"] = digest(content)
        exec_path = evidence / run["artifacts"]["execution"]["path"]
        execution = json.loads(exec_path.read_bytes())
        execution["artifact_sha256"]["post_manifest"] = digest(content)
        content = json.dumps(execution).encode()
        exec_path.write_bytes(content)
        run["artifacts"]["execution"]["sha256"] = digest(content)
        record_path.write_text(json.dumps(run), encoding="utf-8")
        verdict(1, "fail")
        record_path.write_bytes(b'{"malformed":')
        verdict(2, "blocked")
