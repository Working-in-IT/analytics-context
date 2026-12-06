from pathlib import Path
import tempfile
import unittest

from ac import index, paths, writer
from tests.support import approved, proposal, rights


class Scopes(unittest.TestCase):
    def setUp(self):
        lab = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(lab).resolve() / "store"
        self.ctx = self.enterContext(approved(self.root))
        batch = proposal(self.root)
        for r in batch["records"] + batch["questions"]:
            if "scope" in r:
                r["scope"] = "Недельный web-отчёт"
        other = next(r for r in batch["records"] if r["id"] == "c5")
        batch["records"].append(dict(other, id="daily", scope="web"))
        writer.apply(self.ctx, batch)

    def test_discover_and_select(self):
        entries = index.scopes(self.ctx, {"query":"WEB"})["scopes"]
        self.assertCountEqual([(e["label"], e["count"]) for e in entries],
                              [("Недельный web-отчёт",3), ("web",1)])
        label = "Недельный web-отчёт"
        selector = next(e["id"] for e in entries if e["label"] == label)
        hits = index.search(self.ctx,dict(query="payment",scope=selector))
        self.assertEqual(hits,index.search(self.ctx,dict(query="payment",scope="недельный")))
        self.assertIn("q1",[h["id"] for h in hits])
        self.assertNotIn("daily",[h["id"] for h in hits])
        name, rows = index.scoped_related(self.ctx,["weekly"],selector)
        self.assertEqual(name,label)
        self.assertNotIn("daily",[r["id"] for r in rows])
        with paths.Access(self.root, rights(state="read",write=[])) as reader:
            self.assertEqual(entries,index.scopes(reader,{})["scopes"])

    def test_never_guess_even_when_one_label_matches_exactly(self):
        with self.assertRaisesRegex(paths.Invalid,"ambiguous_scope"):
            index.search(self.ctx,dict(query="daily",scope="web"))
        with self.assertRaisesRegex(paths.Invalid,"ambiguous_scope"):
            index.scoped_related(self.ctx,["daily"],"web")
        self.assertEqual([],index.search(self.ctx,dict(query="weekly",scope="unknown")))
        for req in ({"query":""},{"query":[]},{"scope":"web"}):
            with self.assertRaises(paths.Invalid):
                index.scopes(self.ctx,req)

    def test_hidden_labels_and_ids_are_indistinguishable_from_absent(self):
        selector = index.scopes(self.ctx,{})["scopes"][0]["id"]
        with paths.Access(self.root, rights(share=["product/"])) as reader:
            self.assertEqual(index.scopes(reader,{}),{"scopes":[]})
            for value in [selector,"web","absent"]:
                self.assertEqual(index.search(reader,dict(query="weekly",scope=value)),[])
                with self.assertRaisesRegex(paths.Invalid,"denied"):
                    index.scoped_related(reader,["weekly"],value)
