"""Exercise approval migration against actual workspace files and public CLI output."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from ac import paths, workspace, writer
from tests.support import approval, rights, signed_plan
from tests.test_cli import APP, ASK, EX
from tools.store_fixture import prepare, reveal


LEGACY_ZIP = os.environ.get("AC_TEST_LEGACY_061_ZIP")
LEGACY_SHA256 = "204181c912fdec75427655477a31e3b48144fcae9f6a1c435f382b53c9270919"
CURRENT = {"view": "current"}


class Interrupted(BaseException):
    pass


def manifest(root):
    return {
        path.relative_to(root).as_posix(): ("file", sha256(path.read_bytes()).hexdigest())
        if path.is_file() else ("directory", None)
        for path in sorted(root.rglob("*"))
    }


def changed_paths(before, after):
    return sorted(key for key in before.keys() | after.keys() if before.get(key) != after.get(key))


def signed_request(request, view):
    return request | {"fingerprint": view["fingerprint"],
                      "confirmation": request["confirmation"] | {"confirmed": True}}


class MigrationFixture:
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lab = Path(tmp.name).resolve()
        self.root = self.lab / "store with spaces"
        self.receipt = self.lab / "fixture-receipt.json"
        prepare(self.root, self.receipt)
        self.marker = self.root / paths.STATE / "workspace.json"
        self.request = approval()

    def call(self, app, op, body, code=0, *, root=None, access=None):
        result = subprocess.run(
            [sys.executable, "-I" if app.is_file() else "-E", str(app), op,
             "--root", str(root or self.root)],
            input=json.dumps({"v": 1, "access": rights() if access is None else access} | body),
            text=True, capture_output=True, cwd=self.lab,
        )
        self.assertEqual(result.stderr, "")
        envelope = json.loads(result.stdout)
        self.assertEqual(result.returncode, code, (op, envelope))
        self.assertEqual(envelope["v"], 1)
        return envelope

    def approve(self, app, request):
        view = self.call(app, "preview-plan", {"plan": request["plan"]})["data"]
        signed = signed_request(request, view)
        return signed, self.call(app, "approve", signed)["data"]

    def interrupt_approval(self, signed, path):
        write = workspace.state_write

        def stop_after_write(ctx, rel, raw):
            write(ctx, rel, raw)
            if rel == path:
                raise Interrupted

        with paths.Access(self.root, rights()) as ctx:
            with patch.object(workspace, "state_write", stop_after_write):
                with self.assertRaises(Interrupted):
                    workspace.approve(ctx, signed)

    def header(self):
        return json.loads(self.marker.read_bytes())


class Migration(MigrationFixture, unittest.TestCase):
    def test_new_workspace_uses_v3_on_wire_v1(self):
        _, approved = self.approve(APP, self.request)
        self.assertEqual(self.header()["v"], 3)
        observed = self.call(APP, "inspect", CURRENT)["data"]
        self.assertEqual(approved, {key: observed[key] for key in ("plan_id", "revision")})

    def set_legacy_header(self, version):
        self.approve(APP, self.request)
        header = self.header() | {"v": version}
        if version == 1:
            del header["approval_run"]
        self.marker.write_bytes(paths.canonical(header))
        receipt = self.marker.parent / "runs/r1/approval.json"
        receipt.write_bytes(paths.canonical({"plan_id": header["plan_id"],
                                              "confirmation": self.request["confirmation"]}))

    def test_v1_read_and_same_plan_upgrade_rejects_stale_write(self):
        self.set_legacy_header(1)
        before = manifest(self.root)
        old = self.call(APP, "inspect", CURRENT)["data"]
        change = EX[4] | {"plan_id": old["plan_id"], "expected": old["revision"]}
        self.assertEqual(before, manifest(self.root))
        req = self.request | {"run_id": "upgrade"}
        notice = self.call(APP, "preview-plan", {"plan": req["plan"]})["data"].get("migration")
        self.assertIsNotNone(notice)
        self.assertEqual((notice["from_format"], notice["to_format"]), (1, 3))
        self.assertTrue(notice["reader_compatibility"])
        self.assertTrue(notice["rollback"])
        _, upgraded = self.approve(APP, req)
        self.assertEqual(old["plan_id"], upgraded["plan_id"])
        self.assertNotEqual(old["revision"], upgraded["revision"])
        before = manifest(self.root)
        self.assertEqual(self.call(APP, "apply", change, 3)["status"], "conflict")
        self.assertEqual(before, manifest(self.root))
        self.call(APP, "apply", change | {"expected": upgraded["revision"]})

    def test_retry_rejects_changes_to_pending_migration_base(self):
        self.set_legacy_header(2)
        req = self.request | {"run_id": "upgrade"}
        view = self.call(APP, "preview-plan", {"plan": req["plan"]})["data"]
        signed = signed_request(req, view)
        self.interrupt_approval(signed, "runs/upgrade/approval.json")
        card = self.root / "product/metrics.md"
        card.write_bytes(card.read_bytes() + b"\nEdited after the approval receipt.\n")
        before = manifest(self.root)
        renamed = signed | {"run_id": "renamed"}
        for attempt in (signed, renamed):
            self.assertEqual(self.call(APP, "approve", attempt, 3)["status"], "conflict")
            self.assertEqual(before, manifest(self.root))
            self.assertEqual(self.header()["v"], 2)
        fresh_view = self.call(APP, "preview-plan", {"plan": req["plan"]},
                               access=rights(write=[], state="read"))["data"]
        self.assertNotEqual(view["fingerprint"], fresh_view["fingerprint"])
        base = self.call(APP, "inspect", CURRENT)["data"]["revision"]
        self.assertEqual(fresh_view["migration"]["base_revision"], base)
        self.assertEqual(before, manifest(self.root))
        fresh = req | {"run_id": "renamed", "confirmation": req["confirmation"] | {
            "text": "I confirm the revised workspace preview"}}
        self.call(APP, "approve", signed_request(fresh, fresh_view))
        self.assertEqual(self.header()["v"], 3)

    def test_migration_waits_for_unresolved_write(self):
        self.set_legacy_header(2)
        request = self.request | {"run_id": "upgrade"}
        with paths.Access(self.root, rights()) as ctx:
            snap = workspace.inspect(ctx, CURRENT)
            change = EX[4] | {"plan_id": snap["plan_id"], "expected": snap["revision"]}
            save = writer._save

            def stop_after_intent(ctx, group):
                save(ctx, group)
                raise Interrupted

            with patch.object(writer, "_save", stop_after_intent), self.assertRaises(Interrupted):
                writer.apply(ctx, change)
            signed = signed_plan(ctx, request)
        before = manifest(self.root)
        self.assertEqual(self.call(APP, "approve", signed, 3)["status"], "conflict")
        self.assertEqual(before, manifest(self.root))
        self.assertEqual(self.header()["v"], 2)
        key = {name: change[name] for name in ("run_id", "group_id", "plan_id")}
        self.assertEqual(self.call(APP, "recover", key)["data"]["state"], "committed")
        self.approve(APP, request)
        self.assertEqual(self.header()["v"], 3)
        after = manifest(self.root)
        self.assertEqual(self.call(APP, "apply", change)["status"], "unchanged")
        self.assertEqual(self.call(APP, "recover", key)["status"], "unchanged")
        self.assertEqual(after, manifest(self.root))


@unittest.skipUnless(LEGACY_ZIP, "set AC_TEST_LEGACY_061_ZIP to the pinned 0.6.1 release archive")
class PinnedMigration(MigrationFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        source = Path(LEGACY_ZIP)
        if sha256(source.read_bytes()).hexdigest() != LEGACY_SHA256:
            raise AssertionError("Unexpected SHA-256 for the pinned 0.6.1 archive")
        cls.old_app = Path(tmp.name).resolve() / "ac.pyz"
        with ZipFile(source) as bundle:
            cls.old_app.write_bytes(bundle.read("ac.pyz"))

    def _projection(self, app, root):
        data = self.call(app, "inspect", CURRENT, root=root)["data"]
        packet = self.call(app, "assemble", ASK, root=root)["data"]["packet"]
        outside = self.call(app, "assemble", ASK | {"applies_to": "different report"},
                            3, root=root)["data"]["packet"]
        return {
            "ids": sorted(row["id"] for key in ("records", "questions") for row in data[key]),
            "evidence": sorted(packet["evidence"], key=lambda row: row["id"]),
            "decisions": sorted(packet["decisions"], key=lambda row: row["id"]),
            "outside_decisions": outside["decisions"],
        }

    def read_old(self, root):
        return self._projection(self.old_app, root)

    def read_new(self, root):
        return self._projection(APP, root)

    def _closed_store(self):
        self.legacy_approval, first = self.approve(self.old_app, self.request)
        self.batch = EX[4] | {"plan_id": first["plan_id"], "expected": first["revision"]}
        self.call(self.old_app, "apply", self.batch)
        reveal(self.root, self.receipt)
        for op, body in (("apply", EX[5]), ("resolve", EX[6])):
            snap = self.call(self.old_app, "inspect", CURRENT)["data"]
            self.call(self.old_app, op, body | {"plan_id": snap["plan_id"],
                                               "expected": snap["revision"]})
        self.recovery = {name: self.batch[name] for name in ("run_id", "group_id", "plan_id")}
        self.assertEqual(self.header()["v"], 2)
        return shutil.copytree(self.root, self.lab / "closed legacy backup")

    def old_reader_refuses(self, root):
        before = manifest(root)
        for op, body in (("inspect", CURRENT), ("apply", self.batch),
                         ("recover", self.recovery), ("approve", self.legacy_approval)):
            with self.subTest(old_operation=op):
                self.assertEqual(self.call(self.old_app, op, body, 2, root=root)["status"], "invalid")
                self.assertEqual(before, manifest(root))
        return True

    def test_upgrade_interrupted(self):
        before = self._closed_store()
        original = manifest(self.root)
        projection = self.read_old(before)
        self.assertTrue(projection["evidence"])
        self.assertTrue(projection["decisions"])
        self.assertEqual(projection["outside_decisions"], [])
        self.assertEqual(self.read_old(before), self.read_new(before))
        old_data = self.call(self.old_app, "inspect", CURRENT)["data"]
        self.assertEqual(old_data, self.call(APP, "inspect", CURRENT)["data"])
        self.assertEqual(original, manifest(self.root))

        req = self.request | {"run_id": "upgrade",
                              "plan": self.request["plan"] | {"scope": "Same evidence, explicit upgrade"}}
        view = self.call(APP, "preview-plan", {"plan": req["plan"]})["data"]
        migration = view.get("migration")
        self.assertIsNotNone(migration)
        self.assertEqual((migration["from_format"], migration["to_format"]), (2, 3))
        signed = signed_request(req, view)
        old_view = self.call(self.old_app, "preview-plan", {"plan": req["plan"]})["data"]
        self.assertNotEqual(view["fingerprint"], old_view["fingerprint"])
        self.assertEqual(self.call(APP, "approve", signed_request(req, old_view), 3)["status"], "conflict")
        self.assertEqual(self.call(APP, "approve", self.legacy_approval)["data"],
                         {key: old_data[key] for key in ("plan_id", "revision")})
        self.assertEqual(original, manifest(self.root))
        self.interrupt_approval(signed, "runs/upgrade/approval.json")
        pending = manifest(self.root)
        self.assertEqual(self.header()["v"], 2)
        self.assertEqual(changed_paths(original, pending), [
            ".analytics-context/runs/upgrade", ".analytics-context/runs/upgrade/approval.json"])
        self.assertEqual(self.read_old(self.root), projection)
        self.assertEqual(self.read_new(self.root), projection)
        self.assertEqual(self.call(self.old_app, "recover", self.recovery)["status"], "unchanged")
        self.assertEqual(self.call(APP, "apply", self.batch)["status"], "unchanged")
        self.assertEqual(pending, manifest(self.root))

        self.interrupt_approval(signed, "workspace.json")
        upgraded = self.root
        self.assertEqual(self.header()["v"], 3)
        self.assertTrue(self.old_reader_refuses(upgraded))
        self.assertEqual(self.read_new(upgraded), projection)

        def resume():
            receipt = self.call(APP, "approve", signed)["data"]
            return receipt, self.read_new(upgraded), manifest(upgraded)

        resume_once = resume

        def resume_twice():
            resume()
            return resume()

        self.assertEqual(resume_twice(), resume_once())
        self.assertEqual(changed_paths(pending, manifest(upgraded)), [
            f".analytics-context/plans/{view['plan_id']}.json", ".analytics-context/workspace.json"])
        restored = self.lab / "restored store"
        shutil.copytree(before, restored)
        self.assertEqual(original, manifest(restored))
        self.assertEqual(self.read_old(restored), self.read_new(restored))
        self.assertEqual(old_data, self.call(self.old_app, "inspect", CURRENT, root=restored)["data"])
        self.assertEqual(original, manifest(restored))

    def test_interrupted_upgrade_rejects_stale_consent(self):
        self._closed_store()
        req = self.request | {"run_id": "interrupted"}
        view = self.call(APP, "preview-plan", {"plan": req["plan"]})["data"]
        signed = signed_request(req, view)
        self.interrupt_approval(signed, "runs/interrupted/approval.json")
        self.approve(self.old_app, self.request | {"run_id": "legacy-reapproval"})
        before = manifest(self.root)
        self.assertEqual(self.call(APP, "approve", signed, 3)["status"], "conflict")
        self.assertEqual(self.call(APP, "approve", signed | {"run_id": "renamed"}, 3)["status"], "conflict")
        stale_approval_writes = changed_paths(before, manifest(self.root))
        self.assertEqual(stale_approval_writes, [])
        _, upgraded = self.approve(APP, self.request | {"run_id": "fresh"})
        self.assertEqual(self.header()["v"], 3)
        self.assertEqual(self.header()["plan_id"], upgraded["plan_id"])
        self.approve(APP, self.request | {"run_id": "v3-reapproval"})
        before = manifest(self.root)
        self.assertEqual(self.call(APP, "approve", signed, 3)["status"], "conflict")
        self.assertEqual(self.header()["v"], 3)
        self.assertEqual(before, manifest(self.root))
