"""Run from the plugin source using python -X utf8 -m unittest tests.test_windows.

No privileged symlink creation, POSIX fixture scripts or real user data required.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from ac import index, paths, publish, workspace, writer
from tests.support import approval, rights, signed_plan


class Names(unittest.TestCase):
    def test_devices_streams_and_normalized_aliases(self):
        for name in ["NUL.txt", "con .md", "COM¹", "Lpt2.csv", "x.", "x ", "x:private",
                     "x/y", "x\\y", ".", "..", "a?", "a*b", "x\x00y"]:
            with self.subTest(name=name), self.assertRaises(paths.Invalid):
                paths.windows_name(name)
        paths.windows_name("Сводка за май.md")

    def test_gap_is_recoverable_only_for_matching_pair(self):
        before, planned = dict(sha="old"), dict(sha="new")
        t = dict(id="one", path="doc", slot="saved", staging="stage", before=before, planned=planned)
        group = dict(targets=[t], completed=[], dependencies={"doc": "old"})
        for actual, saved, staged, expected in [
            (before, None, planned, [t]), (None, before, planned, [t]),
            (planned, before, None, []), (None, None, planned, None),
            (dict(sha="editor"), before, planned, None), (None, before, dict(sha="other"), None),
        ]:
            files = dict(doc=actual, saved=saved, stage=staged)
            with patch.object(writer, "snapshot", lambda ctx, path: files[path]):
                if expected is None:
                    with self.assertRaises(paths.Conflict):
                        writer._verify(None, group)
                else:
                    self.assertEqual(writer._verify(None, group), expected)


class Workspace(unittest.TestCase):
    def setUp(self):
        lab = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(lab).resolve() / "Мой проект"
        (self.root / "inputs").mkdir(parents=True)
        self.source = self.root / "inputs/расчёт.md"
        self.source.write_bytes("## Цена\r\n\r\nСто рублей\r\n".encode())
        self.card = self.root / "product/metrics.md"
        self.ctx = self.enterContext(paths.Access(self.root, rights()))
        workspace.approve(self.ctx, signed_plan(self.ctx, approval()))

    def batch(self, group, evidence=False):
        return dict(run_id="trial", group_id=group, plan_id=self.ctx.plan_id,
                    expected=workspace.revision(self.ctx), questions=[],
                    additions=[dict(path="product/metrics.md", heading=group, text="Цена")],
                    records=[dict(kind="evidence", id="price", path="inputs/расчёт.md",
                                  section="## Цена")] if evidence else [])

    def test_create_repeat_append_reopen_freshness(self):
        first = self.batch("first", True)
        self.assertEqual(writer.apply(self.ctx, first)["state"], "committed")
        self.assertEqual(writer.apply(self.ctx, first)["state"], "unchanged")
        original = self.card.read_bytes()
        writer.apply(self.ctx, self.batch("second"))
        self.assertTrue(self.card.read_bytes().startswith(original))
        index.rebuild(self.ctx, dict(run_id="cache", plan_id=self.ctx.plan_id,
                                    expected=workspace.revision(self.ctx)))
        with paths.Access(self.root, rights(state="read", write=[])) as reader:
            row = index.projection(reader)["price"]
            self.assertEqual(row["freshness"], "current")
            self.assertIn("\r\n", row["text"])
            self.source.write_bytes(self.source.read_bytes().replace(b"\r\n", b"\n"))
            self.assertEqual(index.projection(reader)["price"]["freshness"], "stale")
        with paths.Access(self.root, rights(read=[], share=[], write=[], state="read")) as denied:
            with self.assertRaises(paths.Invalid):
                paths.read_bytes(denied, "inputs/расчёт.md")

    def test_utf8_cli_with_bom(self):
        app = os.environ.get("AC_TEST_APP", Path(__file__).resolve().parents[1] / "core")
        body = json.dumps(dict(v=1, access=rights(), view="current"), ensure_ascii=False)
        result = subprocess.run([sys.executable, "-I", app, "inspect", "--root", self.root],
                                input=body.encode("utf-8-sig"), capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"], "ok")

    def test_readers_share_writer_waits(self):
        code = """import json,sys
sys.path.insert(0,sys.argv[1])
from ac.paths import Access,locked
with Access(sys.argv[2],json.loads(sys.argv[3])) as ctx:
 print('ready',flush=True)
 with locked(ctx,write=sys.argv[4]=='write'):
  print('entered',flush=True)
"""
        module = Path(paths.__file__).resolve().parents[1]
        args = [sys.executable, "-c", code, module, self.root, json.dumps(rights())]
        with paths.locked(self.ctx):
            self.assertIn(b"entered", subprocess.check_output(args + ["read"], timeout=20))
            proc = subprocess.Popen(args + ["write"], stdout=subprocess.PIPE)
            self.addCleanup(proc.stdout.close)
            self.addCleanup(proc.wait, 10)
            self.addCleanup(proc.kill)
            self.assertEqual(proc.stdout.readline().strip(), b"ready")
            with self.assertRaises(subprocess.TimeoutExpired):
                proc.wait(.3)
        self.assertEqual(proc.wait(20), 0)
        self.assertEqual(proc.stdout.read().strip(), b"entered")


@unittest.skipUnless(os.name == "nt", "requires native NTFS")
class Native(unittest.TestCase):
    setUp = Workspace.setUp
    batch = Workspace.batch

    def test_reparse_case_hardlink_and_pinned_parent(self):
        link = self.root / "inputs/junction"
        subprocess.run(["cmd", "/d", "/c", "mklink", "/J", str(link), str(self.root)], check=True)
        with self.assertRaises((paths.Invalid, OSError)):
            paths._read(self.ctx, "inputs/junction/inputs/расчёт.md", False)
        link.rmdir()
        with self.assertRaises(paths.Invalid):
            paths._read(self.ctx, "INPUTS/расчёт.md", False)
        with paths.parent(self.ctx, "inputs/расчёт.md"):
            with self.assertRaises(OSError):
                self.source.parent.rename(self.root / "moved")
        os.link(self.source, self.root / "extra")
        with self.assertRaises(paths.Invalid):
            paths._read(self.ctx, "inputs/расчёт.md", False)

    def test_open_editor_stream_and_custom_acl(self):
        writer.apply(self.ctx, self.batch("first"))
        old = self.card.read_bytes()
        with self.card.open("ab"), self.assertRaises((paths.Conflict, OSError)):
            writer.apply(self.ctx, self.batch("open"))
        ads = Path(str(self.card) + ":extra")
        ads.write_bytes(b"private")
        with self.assertRaises(paths.Conflict):
            publish.snapshot(self.ctx, "product/metrics.md", plain=True)
        self.assertEqual(ads.read_bytes(), b"private")
        ads.unlink()
        subprocess.run(["icacls", str(self.card), "/inheritance:d"], check=True)
        with self.assertRaises(paths.Conflict):
            writer.apply(self.ctx, self.batch("acl"))
        self.assertEqual(self.card.read_bytes(), old)

    def interrupt(self, editor=False):
        writer.apply(self.ctx, self.batch("first"))
        second = self.batch("second")
        original = paths.windows.move
        class Crash(BaseException):
            pass
        def stop(h, target, **kw):
            original(h, target, **kw)
            if target.name.endswith(".previous"):
                if editor:
                    self.card.write_bytes(b"editor")
                else:
                    raise Crash
        with patch.object(paths.windows, "move", stop), self.assertRaises(paths.Conflict if editor else Crash):
            writer.apply(self.ctx, second)
        return {k: second[k] for k in ("run_id", "group_id", "plan_id")}

    def test_resume_between_moves(self):
        key = self.interrupt()
        self.assertFalse(self.card.exists())
        with paths.Access(self.root, rights()) as fresh:
            self.assertEqual(writer.recover(fresh, key)["state"], "committed")
        self.assertIn(b"second", self.card.read_bytes())

    def test_competing_create_preserves_both(self):
        key = self.interrupt(editor=True)
        self.assertEqual(self.card.read_bytes(), b"editor")
        report = writer.recover(self.ctx, key | dict(action="inspect-conflict", copy_id="saved-0"))
        self.assertIn("first", report["text"])
