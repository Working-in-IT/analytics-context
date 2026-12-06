from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from ac import paths, publish, workspace, writer
from ac.paths import Access, Conflict, Invalid
from tests.support import signed_plan, approval, approved, proposal, rights


class Crash(BaseException):
    pass


class Writer(unittest.TestCase):
    def setUp(self):
        lab = tempfile.TemporaryDirectory()
        self.addCleanup(lab.cleanup)
        self.root = Path(lab.name).resolve() / "store"
        self.ctx = self.enterContext(approved(self.root))
        self.card = self.root / "product/metrics.md"
        self.batch = proposal(self.root)
        self.key = {k: self.batch[k] for k in ("plan_id", "run_id", "group_id")}

    def apply(self):
        return writer.apply(self.ctx, self.batch)

    def inspect(self, **kw):
        return writer.recover(self.ctx, self.key | dict(action="inspect-conflict", **kw))

    def interrupt(self, marked=False):
        original = writer._save if marked else publish.install

        def stop(*args):
            original(*args)
            if not marked or args[-1].get("completed"):
                raise Crash

        with patch.object(writer if marked else publish, "_save" if marked else "install", stop):
            with self.assertRaises(Crash):
                self.apply()
        self.assertFalse(paths.visible(self.ctx))

    def test_partial_cli_after_interruption(self):
        import json
        from ac.cli import run
        self.interrupt()
        for op, body in [('inspect',dict(view='current')), ('pending',{}),
                         ('search',dict(query='payment',scope='web'))]:
            code,status,data,issues = run(op,self.root,json.dumps(dict(v=1,access=rights())|body))
            self.assertEqual((code,status),(3,'partial'))
            self.assertIn('unfinished_group',issues)
            self.assertNotIn('product/metrics.md',str(data))

    def test_repeat_is_noop(self):
        before = self.card.read_bytes()
        mode = self.card.stat().st_mode
        self.assertEqual(self.apply()["state"], "committed")
        after = self.card.read_bytes()
        self.assertEqual(self.card.stat().st_mode, mode)
        self.assertTrue(after.startswith(before) and after != before)
        self.assertEqual(self.apply()["state"], "unchanged")
        self.assertEqual(self.card.read_bytes(), after)
        with Access(self.root, rights(write=[])) as ctx, self.assertRaises(Invalid):
            writer.apply(ctx, self.batch)
        with self.assertRaises(Conflict):
            writer.apply(self.ctx, self.batch | dict(expected="other"))

    def test_changed_card_and_swapped_symlink(self):
        self.card.write_text("mine")
        with self.assertRaises(Conflict):
            self.apply()
        outside = self.root.parent / "other"
        self.card.rename(outside)
        self.card.symlink_to(outside)
        with self.assertRaises((Conflict, Invalid)):
            self.apply()
        self.assertEqual(outside.read_text(), "mine")

    def test_two_writers(self):
        def run(_):
            with Access(self.root, rights()) as ctx:
                return writer.apply(ctx, self.batch)["state"]
        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(run, range(2)), ["committed", "unchanged"])
        self.assertEqual(self.card.read_text().count("## Widget\n"), 1)

    def test_resume_after_first_replace(self):
        self.interrupt()
        after = self.card.read_bytes()
        with self.assertRaises(Conflict):
            self.apply()
        with Access(self.root, rights(write=[])) as ctx, self.assertRaises(Invalid):
            writer.recover(ctx, self.key)
        self.assertEqual(writer.recover(self.ctx, self.key)["state"], "committed")
        self.assertEqual(after, self.card.read_bytes())
        self.assertIn("weekly", paths.visible(self.ctx))

    def test_resume_after_mark(self):
        self.interrupt(True)
        self.assertEqual(writer.recover(self.ctx, self.key)["state"], "committed")

    def test_resume_changed_source(self):
        self.interrupt()
        source = self.root / "inputs/sources.md"
        source.chmod(0o600)
        source.write_text("changed")
        with self.assertRaises(Conflict):
            writer.recover(self.ctx, self.key)

    def test_resume_changed_plan(self):
        self.interrupt()
        req = approval()
        req["plan"]["scope"] += " updated"
        req.update(run_id="next")
        workspace.approve(self.ctx, signed_plan(self.ctx, req))
        with self.assertRaises(Conflict):
            writer.recover(self.ctx, self.key | dict(plan_id=self.ctx.plan_id))

    def test_resume_preserves_manual_edit(self):
        self.interrupt()
        self.card.write_text("mine")
        with self.assertRaises(Conflict):
            writer.recover(self.ctx, self.key)
        self.assertEqual(self.card.read_text(), "mine")
        new = proposal(self.root) | dict(group_id="other")
        with self.assertRaises((Invalid, Conflict)):
            writer.apply(self.ctx, new)
        new.update(additions=[], records=[dict(kind="evidence", id="other",
                        path="inputs/sources.md", section=self.batch["records"][3]["section"])], questions=[])
        self.assertEqual(writer.apply(self.ctx, new)["state"], "committed")
        self.assertEqual(set(paths.visible(self.ctx)), {"other"})

    def test_reconcile_public_token(self):
        with self.card.open("ab") as old:
            self.apply()
            old.write(b"late")
        self.assertFalse(paths.visible(self.ctx))
        report = self.inspect()
        saved = report["targets"][0]["copy_id"]
        self.assertIn("late", self.inspect(copy_id=saved)["text"])
        req = self.key | dict(action="reconcile", observed=report["observed"],
                              accept_current=[t["id"] for t in report["targets"]],
                              confirmation=approval()["confirmation"])
        data = self.card.read_bytes()
        self.card.write_bytes(data + b"changed")
        with self.assertRaises(Conflict):
            writer.recover(self.ctx, req)
        self.card.write_bytes(data)
        req["observed"] = self.inspect()["observed"]
        result = writer.recover(self.ctx, req)
        self.assertEqual(result["state"], "reconciled")
        self.assertFalse(result["quarantined_ids"])
        self.assertIn("weekly", paths.visible(self.ctx))

    def test_racing_editor(self):
        original = publish.rename
        def race(src, name, dst, target, swap):
            if target == self.card.name:
                new = self.card.with_suffix(".tmp")
                new.write_text("editor")
                new.replace(self.card)
            original(src, name, dst, target, swap)
        with patch.object(publish, "rename", race), self.assertRaises(Conflict):
            self.apply()
        saved = self.inspect()["targets"][0]["copy_id"]
        self.assertEqual(self.inspect(copy_id=saved)["text"], "editor")

    def test_racing_parent(self):
        outside = self.root.parent / "outside"
        outside.mkdir()
        other = outside / self.card.name
        other.write_text("untouched")
        original = publish.rename
        def race(src, name, dst, target, swap):
            if target == self.card.name:
                self.card.parent.rename(self.root / "moved")
                self.card.parent.symlink_to(outside)
            original(src, name, dst, target, swap)
        with patch.object(publish, "rename", race), self.assertRaises((Conflict, Invalid)):
            self.apply()
        self.assertEqual(other.read_text(), "untouched")

    def test_no_fallback(self):
        before = self.card.read_bytes()
        with patch.object(publish, "rename", side_effect=Conflict()), self.assertRaises(Conflict):
            self.apply()
        self.assertEqual(before, self.card.read_bytes())

    def test_retention_requires_consent(self):
        req = approval()
        req.update(run_id="no-copies")
        req["plan"]["retain_displaced"] = False
        workspace.approve(self.ctx, signed_plan(self.ctx, req))
        self.batch = proposal(self.root)
        before = self.card.read_bytes()
        with self.assertRaises(Invalid):
            self.apply()
        self.assertEqual(self.card.read_bytes(), before)

    def test_read_only_review_requires_fresh_write_token(self):
        self.interrupt()
        with Access(self.root, rights(state="read", write=[])) as ctx:
            report = writer.recover(ctx, self.key | dict(action="inspect-conflict"))
        with self.assertRaises(Conflict):
            writer.recover(self.ctx, self.key | dict(action="reconcile", observed=report["observed"],
                accept_current=[t["id"] for t in report["targets"]], confirmation=approval()["confirmation"]))
        report = self.inspect()
        result = writer.recover(self.ctx, self.key | dict(action="reconcile", observed=report["observed"],
            accept_current=[t["id"] for t in report["targets"]], confirmation=approval()["confirmation"]))
        self.assertTrue(result["quarantined_ids"])
        self.assertFalse(paths.visible(self.ctx))

    def test_copied_workspace_keeps_committed_versions(self):
        self.apply()
        moved = shutil.copytree(self.root, self.root.parent / "moved")
        with Access(moved, rights()) as ctx:
            self.assertIn("weekly", paths.visible(ctx))
            self.assertEqual(writer.apply(ctx, self.batch)["state"], "unchanged")

    def test_partial_reader_does_not_open_retained_contents(self):
        self.apply()
        original = publish.snapshot
        def guarded(ctx, path, **kwargs):
            if "/saved-" in path:
                self.assertTrue(kwargs.get("metadata_only"))
            return original(ctx, path, **kwargs)
        with patch.object(publish, "snapshot", guarded), Access(
                self.root, rights(read=["inputs/sources.md", "product/"], state="read")) as ctx:
            self.assertIn("weekly", paths.visible(ctx))
