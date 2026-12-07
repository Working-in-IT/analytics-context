"""Publish permitted navigation with the normal CLI, then read the Markdown offline."""
import os
from pathlib import Path
import re
import tempfile
import unittest
from urllib.parse import unquote, urlsplit
from unittest.mock import patch

from ac import paths, publish, writer
from tests.support import approval, rights
from tests.test_migration_v1 import MigrationFixture, manifest, signed_request
from tools.check_links import links


ROOT = Path(__file__).resolve().parents[1]
APP = Path(os.environ.get("AC_TEST_APP", ROOT / "plugin/skills/analytics-context/scripts/ac.pyz")).resolve()
MANUAL = "merchant/Рабочие заметки/Payments.md"
INDEX = "product/index.md"
METRICS = "product/metrics.md"
GUIDE = ("- [Карточка](metrics.md#платежи)\n"
         "- [Словарь](Словарь%20событий.md#события)\n"
         "- [Проверки](checks.md#проверка-источника)\n"
         "- [Открытые вопросы](questions.md#открытый-вопрос)\n"
         "- [Заметка владельца](../merchant/Рабочие%20заметки/Payments.md#сверка-кассы)")
PRIVATE = "reviewer/Private basis.md"


class Interrupted(BaseException):
    pass


def broken_links(root):
    """Resolve the small fixture's links using only its Markdown files."""
    broken = []
    for source in root.rglob("*.md"):
        for _, href in links(source):
            url = urlsplit(href)
            target = source.parent / unquote(url.path) if url.path else source
            anchors = set()
            if target.is_file() and target.resolve().is_relative_to(root):
                text = target.read_text(encoding="utf-8-sig")
                titles = re.findall(r"^#{1,6} (.+)$|^([^\n]+)\n^[=-]+$", text, re.M)
                anchors = {(atx or setext).lower().replace(" ", "-") for atx, setext in titles}
                if not url.scheme and not url.netloc and (not url.fragment or unquote(url.fragment) in anchors):
                    continue
            broken.append((source.relative_to(root).as_posix(), href))
    return broken


class NavigationV1(MigrationFixture, unittest.TestCase):
    def setUp(self):
        self.lab = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.lab / "Merchant workspace"
        fixture = ROOT / "tests/fixtures/v1/shop" / MANUAL
        self.files = {
            MANUAL: (fixture.read_bytes().replace(b"\n", b"\r\n")
                     + "\r\nСверка кассы\r\n------------\r\n\r\nСопоставить кассу и журнал платежей.\r\n".encode()),
            INDEX: (b"# Merchant guide\r\n\r\n## Manual entry\r\n\r\n"
                    b"[Existing manual entry](metrics.md#payments)\r\n"),
            METRICS: "# Payments\n\n## Платежи\n\nУчитываются оплаченные операции.\n".encode(),
            "product/Словарь событий.md": "# События\n\nПлатёж принят.\n".encode(),
            "product/checks.md": "# Проверка источника\n\nСверить журнал с выпиской.\n".encode(),
            "product/questions.md": "# Открытый вопрос\n\nКто подтверждает закрытие дня?\n".encode(),
            PRIVATE: b"# Private test canary\n",
            "AGENTS.md": b"# Owner instructions\n\nKeep this file unchanged.\n",
        }
        for name, content in self.files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        read = ["product/", MANUAL]
        self.access = rights(metadata=read, read=read, share=read)
        self.request = approval()
        self.request["plan"]["read"] = read

    def approve_navigation(self, *, allow=True):
        plan = dict(self.request["plan"])
        if not allow:
            plan.update(mapping={"metric": METRICS}, write=[METRICS])
        request = self.request | {"plan": plan}
        view = self.call(APP, "preview-plan", {"plan": plan}, access=self.access)["data"]
        return self.call(APP, "approve", signed_request(request, view), access=self.access)["data"]

    def batch(self, revision, additions, group_id="navigation"):
        return {"run_id": "navigation", "plan_id": revision["plan_id"], "expected": revision["revision"],
                "group_id": group_id, "additions": additions, "records": [], "questions": []}

    def test_navigation_relocated(self):
        manual_before = (self.root / MANUAL).read_bytes()
        self.assertEqual(broken_links(self.root), [])
        revision = self.approve_navigation()
        change = self.batch(revision, [{"purpose": "navigation", "path": INDEX,
                                        "heading": "Справочник", "text": GUIDE}])
        for operation in ("validate", "apply"):
            self.call(APP, operation, change, access=self.access)
        published_state = manifest(self.root)
        self.assertEqual(self.call(APP, "apply", change, access=self.access)["status"], "unchanged")
        self.assertEqual(manifest(self.root), published_state)
        moved = self.root.rename(self.lab / "Перенос проекта с пробелами")
        self.assertFalse(self.root.exists())
        self.assertEqual(broken_links(moved), [])
        manual_after = (moved / MANUAL).read_bytes()
        self.assertEqual(manual_before, manual_after)
        published = (moved / INDEX).read_bytes()
        self.assertTrue(published.startswith(self.files[INDEX]))
        self.assertIn(GUIDE.encode(), published)
        self.assertNotIn(str(self.root).encode(), published)
        self.assertNotIn(str(moved).encode(), published)
        for name, original in self.files.items():
            if name != INDEX:
                self.assertEqual((moved / name).read_bytes(), original)
        self.assertFalse((moved / "plugin").exists())

        revision = self.call(APP, "inspect", {"view": "current"}, root=moved, access=self.access)["data"]
        followup = self.batch(revision, [{"purpose": "navigation", "path": INDEX, "heading": "Продолжение",
                                          "text": "[К справочнику](#справочник)"}], group_id="followup")
        for operation in ("validate", "apply"):
            self.call(APP, operation, followup, root=moved, access=self.access)
        self.assertEqual(broken_links(moved), [])
        self.assertTrue((moved / INDEX).read_bytes().startswith(published))
        self.assertEqual((moved / MANUAL).read_bytes(), manual_before)

    def test_refused_navigation_leaves_bytes_and_does_not_block_approved_work(self):
        revision = self.approve_navigation(allow=False)
        before = manifest(self.root)
        for path in (INDEX, "AGENTS.md"):
            proposal = self.batch(revision, [{"purpose": "navigation", "path": path,
                                              "heading": "Справочник", "text": GUIDE}])
            for operation in ("validate", "apply"):
                self.call(APP, operation, proposal, 2, access=self.access)
                self.assertEqual(manifest(self.root), before)
        approved = self.batch(revision, [{"path": METRICS, "heading": "Сверка",
                                          "text": "Сопоставить сумму платежей с кассой."}], group_id="metrics")
        for operation in ("validate", "apply"):
            self.call(APP, operation, approved, access=self.access)
        self.assertIn("## Сверка".encode(), (self.root / METRICS).read_bytes())
        for name, original in self.files.items():
            if name != METRICS:
                self.assertEqual((self.root / name).read_bytes(), original)

    def test_private_path_is_rejected_without_exposing_its_name(self):
        revision = self.approve_navigation()
        before = manifest(self.root)
        responses = []
        for target in ("../reviewer/Private%20basis.md", "../reviewer/Missing%20basis.md"):
            proposal = self.batch(revision, [{"purpose": "navigation", "path": INDEX, "heading": "Справочник",
                                              "text": f"[Материал]({target})"}])
            for operation in ("validate", "apply"):
                rejected = self.call(APP, operation, proposal, 2, access=self.access)
                self.assertEqual(rejected["issues"][1]["pointer"], "/additions/0/text")
                self.assertNotIn("reviewer", str(rejected))
                self.assertEqual(manifest(self.root), before)
                responses.append(rejected)
        self.assertTrue(all(response == responses[0] for response in responses))

    def test_navigation_and_its_bound_evidence_follow_source_revocation(self):
        revision = self.approve_navigation()
        change = self.batch(revision, [{"purpose": "navigation", "path": INDEX, "heading": "Справочник",
                                        "text": "[Материал](../merchant/Рабочие%20заметки/Payments.md"
                                                "#merchant-operations)"},
                                       {"path": METRICS, "heading": "Сверка", "text": "Independent metric check."}])
        change["records"] = [
            {"kind": "evidence", "id": "guide", "path": INDEX, "section": "## Справочник"},
            {"kind": "evidence", "id": "check", "path": "product/checks.md", "section": "# Проверка источника"},
        ]
        for operation in ("validate", "apply"):
            self.call(APP, operation, change, access=self.access)
        revision = self.call(APP, "inspect", {"view": "current"}, access=self.access)["data"]
        binding = self.batch(revision, [], group_id="bind-existing")
        binding["records"] = [
            {"kind": "evidence", "id": "later-guide", "path": INDEX, "section": "## Справочник"},
            {"kind": "evidence", "id": "manual-sibling", "path": INDEX, "section": "## Manual entry"},
        ]
        for operation in ("validate", "apply"):
            self.call(APP, operation, binding, access=self.access)
        amendment = self.request | {"run_id": "remove-manual", "plan": self.request["plan"] | {"read": ["product/"]}}
        view = self.call(APP, "preview-plan", {"plan": amendment["plan"]}, access=self.access)["data"]
        self.call(APP, "approve", signed_request(amendment, view), access=self.access)

        before = manifest(self.root)
        restricted = self.access | dict.fromkeys(("metadata", "read", "share"), ["product/"])
        current = self.call(APP, "inspect", {"view": "current"}, access=restricted)["data"]
        files = {row["path"] for row in current["files"]}
        self.assertNotIn(INDEX, files)
        self.assertIn(METRICS, files)
        records = {row["id"]: row for row in current["records"]}
        self.assertEqual(records.keys(), {"check", "manual-sibling"})
        self.assertIn("[Existing manual entry](metrics.md#payments)", records["manual-sibling"]["text"])
        self.assertNotIn("Payments.md", str(current))
        self.assertEqual(manifest(self.root), before)

    def test_interrupted_navigation_pins_its_linked_source(self):
        revision = self.approve_navigation()
        change = self.batch(revision, [{"purpose": "navigation", "path": INDEX, "heading": "Справочник",
                                        "text": "[Материал](../merchant/Рабочие%20заметки/Payments.md"
                                                "#merchant-operations)"}])
        change["records"] = [{"kind": "evidence", "id": "check", "path": "product/checks.md",
                              "section": "# Проверка источника"}]
        self.call(APP, "validate", change, access=self.access)
        with paths.Access(self.root, self.access) as ctx:
            with patch.object(publish, "install", side_effect=Interrupted):
                with self.assertRaises(Interrupted):
                    writer.apply(ctx, change)

        key = {field: change[field] for field in ("run_id", "group_id", "plan_id")}
        before = manifest(self.root)
        restricted = self.access | dict.fromkeys(("metadata", "read", "share"), ["product/"])
        self.call(APP, "recover", key, 2, access=restricted)
        self.assertEqual(manifest(self.root), before)
        manual = self.root / MANUAL
        edited = manual.read_bytes() + b"\r\nManual edit after interruption.\r\n"
        manual.write_bytes(edited)
        result = self.call(APP, "recover", key, 3, access=self.access)
        self.assertEqual(result["status"], "conflict")
        self.assertEqual((self.root / INDEX).read_bytes(), self.files[INDEX])
        self.assertEqual(manual.read_bytes(), edited)
