import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ac import decisions, index, paths, publish, workspace, writer
from tests.support import approved, proposal, rights
from tools.store_fixture import reveal


class Interrupted(BaseException):
    pass


class Index(unittest.TestCase):
    def setUp(self):
        lab = tempfile.TemporaryDirectory()
        self.addCleanup(lab.cleanup)
        self.root = Path(lab.name).resolve() / "store"
        self.ctx = self.enterContext(approved(self.root))
        self.cache = self.root / ".analytics-context/cache/search.sqlite"
        self.batch = proposal(self.root)
        self.examples = json.loads(Path(__file__).with_name("expected").joinpath("contract.json").read_text())

    def version(self):
        return dict(plan_id=self.ctx.plan_id, expected=workspace.revision(self.ctx))

    def build(self):
        return index.rebuild(self.ctx, dict(run_id="idx") | self.version())

    def find(self, query, scope="web", ctx=None, **kw):
        return index.search(ctx or self.ctx, dict(query=query, scope=scope, **kw))

    def owner(self, marker=None):
        writer.apply(self.ctx, self.batch)
        reveal(self.root, self.root.parent / "store.receipt.json")
        if marker:
            source = self.root / "inputs/owner.md"
            source.chmod(0o600)
            with source.open("a") as stream:
                stream.write("\n" + marker + "\n")
            self.examples[5]["records"].append(dict(kind="object", id="restricted",
                                                    name=marker, type="note", aliases=[]))
            self.examples[6]["confirmation"]["text"] += " " + marker
            self.examples[6]["rule"]["value"] += " " + marker
        writer.apply(self.ctx, self.examples[5] | self.version())
        decisions.resolve(self.ctx, self.examples[6] | self.version())
        self.build()

    def test_exact_identifier(self):
        self.batch["records"].extend(dict(kind="object", id=i, name=n, aliases=[], type="event")
                                     for i,n in [("checkout_paid","Покупка"),("other","checkout paid")])
        writer.apply(self.ctx, self.batch)
        hits = self.find("checkout_paid")
        self.assertEqual([(r["id"],r["reason"]) for r in hits], [("checkout_paid","id")])
        self.assertEqual(self.find("checkout paid")[0]["id"], "other")
        self.assertEqual(self.find("ПОКУПКА")[0]["id"], "checkout_paid")
        self.assertEqual(self.find('" OR *'), [])

    def test_alias_and_scope(self):
        writer.apply(self.ctx, self.batch)
        hits = self.find("PAYMENT")
        self.assertEqual(hits[0]["reason"], "alias")
        self.assertEqual(next(r["path"] for r in hits if r["id"]=="c4"), ["weekly","c4"])
        self.assertEqual(hits, self.find("absent", variants=["payment"]))
        self.assertNotIn("c4", [r["id"] for r in self.find("payment", "mobile")])
        self.assertEqual(self.find("ratio of sums")[0]["reason"], "text")

    def test_cycle_and_conflict(self):
        writer.apply(self.ctx, self.batch)
        rows = index.related(self.ctx, ["c4","weekly"])
        self.assertCountEqual([r["id"] for r in rows],
                              ["c4","c5","e4","e5","widget","legacy","weekly","q1"])
        self.assertIn("The purpose of the old SQL is unknown", str(rows))

    def test_rebuild_after_move(self):
        writer.apply(self.ctx, self.batch)
        before = self.build()
        expected = self.find("payment")
        with patch.object(index, "_build", side_effect=AssertionError("cache miss")):
            self.assertEqual(expected, self.find("payment"))
        self.cache.unlink()
        self.root = self.root.rename(self.root.parent / "new home")
        self.ctx = self.enterContext(paths.Access(self.root, rights()))
        self.assertEqual(before, self.build())
        self.assertEqual(expected, self.find("payment"))
        (self.root / ".analytics-context/cache/search.sqlite").write_bytes(b"corrupt")
        self.assertEqual(expected, self.find("payment"))

    def test_revoked_or_changed_source(self):
        self.owner()
        source = self.root / "inputs/sources.md"
        source.chmod(0o600)
        source.write_text(source.read_text().replace("The page selects web","Changed"))
        rows = index.projection(self.ctx)
        for key in ["e4","c4"]:
            self.assertEqual(rows[key]["freshness"], "stale")
        self.assertNotIn("text", rows["e4"])
        self.assertNotEqual(rows["c5"]["freshness"], "stale")
        self.assertNotEqual(rows["rule.weekly.weight"]["freshness"], "stale")
        self.assertEqual(self.find("c4")[0]["freshness"], "stale")
        owner = self.root / "inputs/owner.md"
        owner.chmod(0o600)
        owner.write_text("removed")
        rows = index.projection(self.ctx)
        self.assertEqual(rows["rule.weekly.weight"]["freshness"], "stale")
        self.assertEqual(next(r for r in rows.values() if r["kind"]=="decision")["freshness"], "stale")

    def test_hide_interrupted_graph_from_old_index(self):
        writer.apply(self.ctx, self.batch)
        self.build()
        self.assertIn("q1",index.projection(self.ctx))
        batch = self.batch | self.version() | dict(group_id="extra",records=[],questions=[],
            additions=[dict(path="product/metrics.md",heading="Appendix",text="Example")])
        install = publish.install
        def stop(*args):
            install(*args)
            raise Interrupted
        with patch.object(publish, "install", stop), self.assertRaises(Interrupted):
            writer.apply(self.ctx, batch)
        self.assertFalse(self.find("q1"))
        self.assertTrue({"q1","c4","c5"}.isdisjoint(index.projection(self.ctx)))

    def test_revoked_source_all_outputs(self):
        marker = "private_unique_tag"
        self.owner(marker)
        self.assertTrue(self.find(marker))
        before = self.cache.read_bytes()
        self.assertTrue(self.find("refunds"))
        for field in ("share","read"):
            with paths.Access(self.root, rights(**{field:["inputs/sources.md","product/"]})) as ctx:
                rows = index.projection(ctx)
                self.assertIn("text", rows["c4"]["definition"])
                self.assertNotIn("sha256", rows["c4"]["definition"])
                self.assertIn("fragment_sha256", rows["c4"]["definition"])
                for hidden in (marker,"owner.md","refunds","rule.weekly.weight","product/metrics.md"):
                    self.assertNotIn(hidden,str(rows))
                self.assertFalse(self.find("refunds",ctx=ctx))
                self.assertFalse(self.find(marker,ctx=ctx))
                for key in ("e6","absent"):
                    with self.assertRaisesRegex(paths.Invalid,"^denied$"):
                        index.related(ctx,[key])
        self.assertEqual(before,self.cache.read_bytes())

    def test_read_only_and_rebuild_guards(self):
        writer.apply(self.ctx, self.batch)
        req = dict(run_id="idx") | self.version()
        index.rebuild(self.ctx, req)
        before = self.cache.read_bytes()
        with self.assertRaisesRegex(paths.Conflict, "changed_snapshot"):
            index.rebuild(self.ctx, req | dict(expected="wrong"))
        with paths.Access(self.root, rights(state="read", write=[])) as ctx:
            with self.assertRaisesRegex(paths.Invalid, "denied"):
                index.rebuild(ctx, req)
            self.assertTrue(self.find("payment",ctx=ctx))
        self.assertEqual(before,self.cache.read_bytes())
