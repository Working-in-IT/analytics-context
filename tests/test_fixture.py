import csv
import json
import re
import shutil
import statistics
import tempfile
import unittest
from pathlib import Path

from tools.store_fixture import prepare, rebind, reveal


def files(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*")
            if p.is_file() and not p.is_symlink()}


class FixtureTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve(strict=True)
        self.root = self.base / "store project"
        self.receipt = self.base / "private.json"
        self.owner = self.root / "inputs/owner.md"
        prepare(self.root, self.receipt)

    def refused(self, message, operation=reveal, root=None):
        before = files(self.base)
        with self.assertRaisesRegex(ValueError, message):
            operation(root or self.root, self.receipt)
        self.assertEqual(files(self.base), before)

    def test_blind_inputs(self):
        data = files(self.root)
        self.assertEqual(set(data), {"inputs/sources.md", "inputs/weekly/daily.csv",
                                     "product/metrics.md"})
        self.assertFalse(any(p.is_symlink() for p in self.root.rglob("*")))
        self.assertIn("Сохранить заметку владельца", data["product/metrics.md"].decode())
        doc = data["inputs/sources.md"].decode()
        self.assertEqual(re.findall(r"^## S(\d+)\.", doc, re.M), list("12345"))
        self.assertEqual(re.findall(r"\]\((.*?)\)", doc), ["weekly/daily.csv"])
        self.assertIn("недоступ", doc)
        self.assertNotRegex(doc + self.receipt.read_text(), r"S[678]|metrics.json|одинаковый вес|47[.,]14")
        self.refused("not empty", prepare)

    def test_reveal_and_oracle(self):
        with (self.root / "product/metrics.md").open("a") as f:
            f.write("\n## Заметка к следующей проверке\nПроверить поздние оплаты\n")
        before = files(self.root)
        reveal(self.root, self.receipt)
        after = files(self.base)
        reveal(self.root, self.receipt)
        self.assertEqual(files(self.base), after)
        self.assertEqual(files(self.root), before | {"inputs/owner.md": self.owner.read_bytes()})
        self.assertIn("## S6.", self.owner.read_text())
        self.assertNotRegex(self.owner.read_text(), r"S7|metrics.json")
        oracle = json.loads(Path(__file__).with_name("expected").joinpath("store.json").read_text())
        with (self.root / "inputs/weekly/daily.csv").open(newline="") as stream:
            rows = [r for r in csv.DictReader(stream) if "2026-10-19" <= r["date"] <= "2026-10-25"]
        self.assertEqual(len(rows), 7)
        self.assertEqual(len({r["date"] for r in rows}), 7)
        counts = [(int(r["paid_checkouts"]), int(r["checkouts"])) for r in rows]
        totals = tuple(map(sum, zip(*counts)))
        self.assertEqual(totals, (1000, 2000))
        self.assertEqual(totals, (oracle["paid_checkouts"], oracle["checkouts"]))
        mean = statistics.mean(a / b for a, b in counts if b)
        self.assertAlmostEqual(mean, 0.4714285714, delta=1e-9)
        self.assertAlmostEqual(mean, oracle["mean_daily"], delta=1e-9)

    def test_reveal_rejects_foreign_copy(self):
        copy = shutil.copytree(self.root, self.base / "copy")
        self.refused("inactive", root=copy)
        extra = copy / "extra"
        extra.touch()
        self.refused("snapshot", rebind, copy)
        extra.unlink()
        rebind(copy, self.receipt)
        self.refused("inactive")
        reveal(copy, self.receipt)

    def test_reveal_refuses_links_and_changed_owner(self):
        reveal(self.root, self.receipt)
        self.owner.chmod(0o600)
        self.owner.write_text("ручная правка")
        self.refused("owner")
        outside = self.owner.rename(self.base / "outside")
        self.owner.symlink_to(outside)
        self.refused("link")
        self.owner.unlink()
        inputs = self.root / "inputs"
        inputs.symlink_to(inputs.rename(self.base / "outside inputs"), target_is_directory=True)
        self.refused("link")

    def test_unconfirmed_identical_owner(self):
        other = self.base / "other"
        receipt = self.base / "other.json"
        prepare(other, receipt)
        reveal(other, receipt)
        shutil.copyfile(other / "inputs/owner.md", self.owner)
        self.refused("owner")

    def test_changed_source(self):
        path = self.root / "inputs/sources.md"
        path.chmod(0o600)
        path.write_text("изменение")
        self.refused("inputs")

    def test_physical_temp_root(self):
        self.assertEqual(json.loads(self.receipt.read_text())["root"], str(self.root))
        alias = self.base / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        self.refused("link", root=alias)
        with self.assertRaisesRegex(ValueError, "outside"):
            prepare(self.base / "new", self.base / "new/private")
        self.assertFalse((self.base / "new").exists())
