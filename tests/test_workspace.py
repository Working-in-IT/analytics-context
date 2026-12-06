import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from ac import paths, workspace
from ac.paths import Access, Invalid, Conflict, allowed
from tests.support import rights, approval, signed_plan


def snapshot(root):
    return {p.relative_to(root): os.readlink(p) if p.is_symlink() else
            p.read_bytes() if p.is_file() else None for p in root.rglob("*")}


class Workspace(unittest.TestCase):
    def setUp(self):
        lab = tempfile.TemporaryDirectory()
        self.addCleanup(lab.cleanup)
        self.root = Path(lab.name).resolve(strict=True) / "with spaces"
        for name in ("inputs/a.md", "product/metrics.md"):
            p = self.root / name
            p.parent.mkdir(parents=True)
            p.write_text("original")
        self.ctx = self.enterContext(Access(self.root, rights()))

    def test_inspect_without_writes(self):
        before = snapshot(self.root)
        with Access(self.root, rights(state="none", read=[], write=[])) as ctx:
            with patch.object(paths, "_read", side_effect=AssertionError):
                names = workspace.inspect(ctx, {"view": "metadata"})["files"]
            self.assertIn({"path": "inputs/a.md", "type": "file"}, names)
            with self.assertRaises(Invalid):
                workspace.inspect(ctx, {"view": "current"})
        with Access(self.root, rights(state="none", share=[])) as ctx:
            self.assertEqual(workspace.inspect(ctx, {"view": "metadata"})["files"], [])
        self.assertEqual(before, snapshot(self.root))

    def test_bad_rights(self):
        for access in ({}, rights(recipient="unknown"), rights(read=["../"]),
                       rights(other=[]), rights(state="unknown"), rights(share=None)):
            with self.assertRaises(Invalid):
                Access(self.root, access)
        self.assertFalse((self.root / ".analytics-context").exists())

    def test_approval_bound_to_plan(self):
        request = signed_plan(self.ctx, approval())
        result = workspace.approve(self.ctx, request)
        self.assertEqual(result["plan_id"], paths.digest(paths.canonical(request["plan"])))
        before = snapshot(self.root)
        self.assertEqual(workspace.approve(self.ctx, request), result)
        request["plan"]["scope"] += " changed"
        with self.assertRaises(Conflict):
            workspace.approve(self.ctx, request)
        with self.assertRaises(Invalid):
            workspace.approve(self.ctx, request | {"confirmation": {}})
        self.assertEqual(before, snapshot(self.root))

    def test_resume_with_narrower_read(self):
        result = workspace.approve(self.ctx, signed_plan(self.ctx, approval()))
        moved = self.root.parent / "moved"
        shutil.copytree(self.root, moved)
        before = snapshot(moved)
        with Access(moved, rights(state="read")) as ctx:
            current = workspace.inspect(ctx, {"view": "current"})
            self.assertEqual(current["revision"], result["revision"])
            self.assertEqual(paths.read_bytes(ctx, "inputs/a.md"), b"original")
        with Access(moved, rights(read=["product/"])) as ctx:
            data = workspace.inspect(ctx, {"view": "current"})
            self.assertNotIn("revision", data)
            self.assertNotIn("inputs", str(data))
            with self.assertRaises(Invalid):
                paths.read_bytes(ctx, "inputs/a.md")
            with self.assertRaises(Invalid):
                allowed(ctx, "product/metrics.md", True)
        self.assertEqual(before, snapshot(moved))

    def test_escape_and_future_version(self):
        workspace.approve(self.ctx, signed_plan(self.ctx, approval()))
        (self.root / "inputs/link").symlink_to(self.root / "product")
        before = snapshot(self.root)
        for rel in ("/tmp", "../a", "inputs//a.md", "inputs/link/metrics.md",
                    "inputs/../product/metrics.md", ".analytics-context/workspace.json",
                    "inputs/A.md"):
            with self.assertRaises(Invalid, msg=rel):
                allowed(self.ctx, rel)
        with self.assertRaises(Invalid):
            Access(self.root / "inputs/link", rights())
        self.assertEqual(before, snapshot(self.root))
        p = self.root / ".analytics-context/workspace.json"
        p.write_text(json.dumps(json.loads(p.read_text()) | {"v": 99}))
        before = snapshot(self.root)
        with self.assertRaises(Invalid):
            workspace.approve(self.ctx, signed_plan(self.ctx, approval()))
        self.assertEqual(before, snapshot(self.root))

    def test_exact_targets_and_actions(self):
        request = approval()
        request["plan"]["actions"].remove("create")
        with Access(self.root, rights(write=["product/"])) as ctx:
            workspace.approve(ctx, signed_plan(ctx, request))
            self.assertEqual(allowed(ctx, "product/metrics.md", True),
                             self.root / "product/metrics.md")
            for path in ("product/other.md", "product/index.md", "inputs/a.md"):
                with self.assertRaises(Invalid, msg=path):
                    allowed(ctx, path, True)

    def test_hard_link_and_missing_lock(self):
        workspace.approve(self.ctx, signed_plan(self.ctx, approval()))
        os.link(self.root / "inputs/a.md", self.root / "inputs/b.md")
        with self.assertRaises(Invalid):
            paths.read_bytes(self.ctx, "inputs/a.md")
        (self.root / ".analytics-context/lock").unlink()
        before = snapshot(self.root)
        with Access(self.root, rights(state="read")) as ctx:
            with self.assertRaises(Invalid):
                workspace.inspect(ctx, {"view": "current"})
        self.assertEqual(before, snapshot(self.root))

    def test_visibility_before_payload_and_mixed_card(self):
        workspace.approve(self.ctx, signed_plan(self.ctx, approval()))
        with paths.locked(self.ctx, write=True):
            paths.state_write(self.ctx, "records/one.json", paths.canonical(
                {"id": "one", "kind": "object", "name": "visible", "aliases": []}))
            paths.state_write(self.ctx, "records/two.json", b"not JSON")
            paths.state_write(self.ctx, "visibility.json", paths.canonical({
                "one": {"file": "records/one.json", "paths": ["inputs/a.md", "product/metrics.md"],
                        "targets": ["product/metrics.md"]},
                "two": {"file": "records/two.json", "paths": ["inputs/private.md"],
                        "targets": ["product/metrics.md"]}}))
        with Access(self.root, rights(share=["inputs/a.md", "product/"])) as ctx:
            data = workspace.inspect(ctx, {"view": "current"})
            self.assertEqual([r["id"] for r in data["records"]], ["one"])
            self.assertNotIn("mixed", str(data))
            self.assertNotIn("product/metrics.md", str(data))
            self.assertNotIn("plan_id", data)

    def test_revision_inputs_and_cache(self):
        first = workspace.approve(self.ctx, signed_plan(self.ctx, approval()))["revision"]
        with paths.locked(self.ctx, write=True):
            paths.state_write(self.ctx, "cache/index", b"derived")
        self.assertEqual(first, workspace.revision(self.ctx))
        (self.root / "product/index.md").write_text("new")
        self.assertNotEqual(first, workspace.revision(self.ctx))

    def test_preview_before_grants_and_reject_unshown_scope_without_writes(self):
        request = approval()
        plan = request["plan"]
        plan["read"] = ["inputs/a.md", "product/"]
        before = snapshot(self.root)
        with Access(self.root, rights(state="none", read=[], share=[], write=[])) as ctx:
            with patch.object(paths, "_read", side_effect=AssertionError):
                view = workspace.preview_plan(ctx, {"plan": plan})
        self.assertIsNone(view["previous_plan_id"])
        self.assertEqual(view["read_files"], ["inputs/a.md"])
        self.assertEqual(view["read_directories"], ["product/"])
        self.assertEqual(view["plan"], plan)
        with self.assertRaises(Invalid):
            workspace.approve(self.ctx, request)
        signed = request | dict(fingerprint=view["fingerprint"])
        for flag in (None, False, 1, "yes"):
            with self.assertRaises(Invalid):
                workspace.approve(self.ctx, signed | dict(
                    confirmation=request["confirmation"] | dict(confirmed=flag)))
        signed["confirmation"]["confirmed"] = True
        for change in (dict(read=["inputs/", "product/"]), dict(retain_displaced=False),
                       dict(read=["inputs/a.md", "inputs/new.md", "product/"])):
            with self.assertRaises(Conflict):
                workspace.approve(self.ctx, signed | dict(plan=plan | change))
        self.assertEqual(before, snapshot(self.root))
        self.assertEqual(workspace.approve(self.ctx, signed)["plan_id"], view["plan_id"])

    def test_diff_stale_base_and_narrow_reader(self):
        req = approval()
        plan = req["plan"] | dict(read=["inputs/a.md", "product/"])
        first = workspace.approve(self.ctx, signed_plan(self.ctx, req | dict(plan=plan)))
        before = snapshot(self.root)
        with Access(self.root, rights(state="read", write=[])) as ctx:
            view = workspace.preview_plan(ctx, {"plan": req["plan"]})
        self.assertEqual(view["previous_plan_id"], first["plan_id"])
        self.assertEqual(view["changes"]["read"]["added"], ["inputs/"])
        self.assertEqual(view["changes"]["read"]["removed"], ["inputs/a.md"])
        with Access(self.root, rights(share=["product/"])) as ctx:
            with self.assertRaises(Invalid):
                workspace.preview_plan(ctx, {"plan": req["plan"]})
        self.assertEqual(snapshot(self.root), before)
        stale = signed_plan(self.ctx, req | dict(run_id="expand"))
        workspace.approve(self.ctx, signed_plan(self.ctx, req | dict(
            run_id="other", plan=plan | dict(scope="changed"))))
        before = snapshot(self.root)
        with self.assertRaises(Conflict):
            workspace.approve(self.ctx, stale)
        self.assertEqual(snapshot(self.root), before)
        fresh = signed_plan(self.ctx, req | dict(run_id="expand"))
        workspace.approve(self.ctx, fresh)
        receipt = json.loads((self.root/".analytics-context/runs/expand/approval.json").read_text())
        self.assertEqual(receipt["fingerprint"], fresh["fingerprint"])

    def test_obsolete_run_cannot_reinstall_after_return_to_same_base(self):
        base = approval()
        workspace.approve(self.ctx, signed_plan(self.ctx, base))
        change = signed_plan(self.ctx, base | dict(run_id="change",
            plan=base["plan"] | dict(scope="other")))
        workspace.approve(self.ctx, change)
        workspace.approve(self.ctx, signed_plan(self.ctx, base | dict(run_id="restore")))
        before = snapshot(self.root)
        with self.assertRaises(Conflict):
            workspace.approve(self.ctx, change)
        self.assertEqual(before, snapshot(self.root))
        with self.assertRaises(Conflict):
            workspace.approve(self.ctx, change | dict(run_id="different"))
        self.assertEqual(before, snapshot(self.root))
        fresh = signed_plan(self.ctx, approval() | dict(run_id="different", plan=change["plan"]))
        self.assertNotEqual(change["fingerprint"], fresh["fingerprint"])
        workspace.approve(self.ctx, fresh)
