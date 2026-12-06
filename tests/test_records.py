import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ac import paths, records, workspace
from tests.support import approved, proposal, rights


def snapshot(root):
    return {p: p.read_bytes() if p.is_file() else None for p in root.rglob("*")}


class Records(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "with spaces"
        self.ctx = self.enterContext(approved(self.root))
        self.batch = proposal(self.root)
        self.source = self.root / "inputs/sources.md"
        self.source.chmod(0o600)  # Simulate source edits only in this disposable copy.

    def reject(self, error, message):
        before = snapshot(self.root)
        with self.assertRaisesRegex(error, message):
            records.validate(self.ctx, self.batch)
        self.assertEqual(snapshot(self.root), before)

    def refresh(self):
        self.batch["expected"] = workspace.revision(self.ctx)

    def install(self):
        # Simulate a completed write to test rebinding independently of writer.
        with paths.locked(self.ctx, write=True):
            writes, labels, ids = records.prepare(self.ctx, self.batch)
            for rel, data in writes.items():
                path = self.root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            paths.state_write(self.ctx, "visibility.json", paths.canonical(labels))
        self.batch["additions"] = []
        self.refresh()
        return labels

    def test_two_supported_alternatives(self):
        before = snapshot(self.root)
        data = records.validate(self.ctx, self.batch)
        self.assertEqual(data["targets"], ["product/metrics.md"])
        self.assertEqual(data["ids"], ["weekly", "widget", "legacy", "e4", "e5", "c4", "c5", "q1"])
        self.assertEqual(snapshot(self.root), before)
        labels = self.install()
        self.assertIn("inputs/sources.md", labels["q1"]["paths"])
        self.assertIn("inputs/sources.md", labels["weekly"]["paths"])
        self.assertEqual(labels["e4"]["paths"], ["inputs/sources.md"])
        self.batch["records"][0]["name"] = "different"
        self.reject(paths.Conflict, "id_conflict")

    def test_dangling_or_ambiguous_evidence(self):
        records.validate(self.ctx, self.batch)
        claim = self.batch["records"][-1]
        claim["evidence"] = ["missing"]
        self.reject(paths.Invalid, "reference")
        claim["evidence"] = ["weekly"]
        self.reject(paths.Invalid, "reference")
        claim["evidence"] = ["e5"]
        claim["definition"]["section"] = "## Missing"
        self.reject(paths.Conflict, "section")
        claim["definition"]["section"] = "## Архивный запрос"
        self.batch["records"][3]["path"] = "private/closed.md"
        self.reject(paths.Invalid, "denied")

    def test_wrong_question_scope(self):
        self.batch["questions"][0]["scope"] = "elsewhere"
        self.reject(paths.Invalid, "scope")

    def test_no_self_approval(self):
        records.validate(self.ctx, self.batch)
        claim = self.batch["records"][-1]
        claim["approval"] = "approved"
        self.reject(paths.Invalid, "approval")
        claim["approval"] = "pending"
        claim["definition"]["sha256"] = "forged"
        self.reject(paths.Invalid, "locator")

    def test_hypothesis(self):
        claim = self.batch["records"][-1]
        claim.update(origin="inferred", evidence=[], explanation="Analogy")
        records.validate(self.ctx, self.batch)
        claim["limitations"] = []
        self.reject(paths.Invalid, "hypothesis")
        claim["limitations"] = ["uncertain"]
        del claim["explanation"]
        self.reject(paths.Invalid, "hypothesis")

    def test_untrusted_text(self):
        marker = self.root / "must not exist"
        self.source.write_text(f"# A\n~~~sh\n# A\ntouch '{marker}'\n~~~\n## B\ntext\n# End\n")
        loc = {"path": "inputs/sources.md", "section": "# A"}
        fragment = records.read_section(self.ctx, loc)
        self.assertIn("touch", fragment)
        self.assertIn("## B", fragment)
        self.assertNotIn("# End", fragment)
        self.assertFalse(marker.exists())
        self.assertEqual(records.read_section(self.ctx, {"path": loc["path"], "lines": [1, 1]}).strip(), "# A")
        with self.assertRaises(paths.Conflict):
            records.read_section(self.ctx, {"path": loc["path"], "lines": [1, 99]})

    def test_same_section_new_file_version(self):
        self.install()
        old = json.loads(paths.state_read(self.ctx, "records/e4.json"))
        self.source.write_text("# Extra\n\n" + self.source.read_text())
        self.refresh()
        with paths.locked(self.ctx):
            writes, _, _ = records.prepare(self.ctx, self.batch)
        new = json.loads(writes[".analytics-context/records/e4.json"])
        self.assertEqual(new["id"], old["id"])
        self.assertEqual(new["fragment_sha256"], old["fragment_sha256"])
        self.assertNotEqual(new["sha256"], old["sha256"])
        self.assertEqual(new["history"][-1]["sha256"], old["sha256"])
        self.assertTrue(old["text"])

    def test_changed_or_ambiguous_section(self):
        self.install()
        records.validate(self.ctx, self.batch)
        original = self.source.read_text()
        heading = self.batch["records"][3]["section"]
        self.source.write_text(original.replace(heading, heading + "\nChanged"))
        self.refresh()
        self.reject(paths.Conflict, "fragment")
        self.source.write_text(original + "\n" + heading + "\n")
        self.refresh()
        self.reject(paths.Conflict, "section")

    def test_restricted(self):
        self.install()
        with paths.Access(self.root, rights(share=["product/"])) as ctx:
            self.assertEqual(paths.visible(ctx), {})
            with patch.object(workspace, "revision", side_effect=AssertionError):
                with self.assertRaisesRegex(paths.Invalid, "denied"):
                    records.validate(ctx, self.batch)

    def test_only_verified_visible_fragment_of_mixed_document(self):
        self.install()
        definition = json.loads(paths.state_read(self.ctx, "records/c4.json"))["definition"]
        card = self.root / definition["path"]
        card.write_text(card.read_text() + "\n## Secret\nHidden text\n")
        with paths.Access(self.root, rights(share=["product/", "inputs/sources.md"])) as ctx:
            self.assertEqual(records.read_section(ctx, definition), definition["text"])
            with self.assertRaisesRegex(paths.Invalid, "denied"):
                records.read_section(ctx, definition | {"section": "## Secret"})
            card.write_text(card.read_text().replace("Виджет\n", "Виджет\nchanged\n"))
            with self.assertRaisesRegex(paths.Conflict, "changed_fragment"):
                records.read_section(ctx, definition)

    def test_csv_and_bad_types(self):
        csv = "inputs/weekly/daily.csv"
        self.assertEqual(records.read_section(self.ctx, {"path": csv}), (self.root / csv).read_text())
        records.validate(self.ctx, self.batch)
        self.batch["questions"][0]["options"] = "c4"
        self.reject(paths.Invalid, "invalid_list")

    def test_stale_existing_reference(self):
        self.install()
        self.batch.update(records=[], questions=[self.batch["questions"][0] | {"id": "q2"}])
        records.validate(self.ctx, self.batch)
        heading = proposal(self.root)["records"][3]["section"]
        self.source.write_text(self.source.read_text().replace(heading, heading + "\nChanged"))
        self.refresh()
        self.reject(paths.Conflict, "changed_fragment")

    def test_append_inside_unclosed_fence_cannot_reuse_old_heading(self):
        records.validate(self.ctx, self.batch)
        card = self.root / "product/metrics.md"
        card.write_text("## Виджет\nOld text\n~~~\n")
        self.refresh()
        self.reject(paths.Conflict, "unbound_section")
