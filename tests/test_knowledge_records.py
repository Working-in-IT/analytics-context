import json
from pathlib import Path
import tempfile
import unittest

from ac import paths, records, workspace, writer
from tests.support import approved, proposal


class KnowledgeRecords(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "store"
        self.ctx = self.enterContext(approved(self.root))
        self.batch = proposal(self.root)
        self.claim = self.batch["records"][-2]
        self.item = dict(level="stated", text="Weekly window", reasoning="Explicit in spec", evidence=["e4"])
        self.claim["knowledge"] = [self.item]
        self.check = dict(subject="widget", method="inspect query", at="2026-10-26T12:00:00Z", scope="web")

    def test_mixed_levels_persist_and_replay(self):
        self.claim.update(origin="code", verification="verified", check=self.check, evidence=["e4", "e5"])
        self.claim["knowledge"].extend([
            dict(level="derived", text="Counts can differ", reasoning="Different windows", evidence=["e4", "e5"]),
            dict(level="implemented", text="Rolling week", reasoning="Read predicate", evidence=["e5"]),
        ])
        writer.apply(self.ctx, self.batch)
        self.assertEqual(writer.apply(self.ctx, self.batch)["state"], "unchanged")
        self.assertEqual(json.loads(paths.state_read(self.ctx, "records/c4.json"))["knowledge"],
                         self.claim["knowledge"])
        self.assertNotIn("knowledge", json.loads(paths.state_read(self.ctx, "records/c5.json")))
        self.batch.update(expected=workspace.revision(self.ctx), additions=[], questions=[], records=[self.claim])
        records.validate(self.ctx, self.batch)
        self.item["reasoning"] = "Changed"
        with self.assertRaisesRegex(paths.Conflict, "id_conflict"):
            records.validate(self.ctx, self.batch)

    def test_knowledge_shape_and_local_references(self):
        for bad in ([], None, self.item, [None], [{}],
                    *[[self.item | patch] for patch in (
                        dict(level="approved"), dict(level="unknown"), dict(level=[]), dict(approval="approved"),
                        dict(text=" "), dict(reasoning=""), dict(evidence=[]), dict(evidence=["e4", "e4"]),
                        dict(evidence=["e5"]), dict(evidence=["private-id"]), dict(evidence=[{}]),
                    )]):
            with self.subTest(bad=bad):
                self.claim["knowledge"] = bad
                with self.assertRaises(records.SchemaError) as caught:
                    records.validate(self.ctx, self.batch)
                self.assertTrue(caught.exception.detail["pointer"].startswith("/records/5/knowledge"))
                self.assertNotIn("private-id", str(caught.exception.detail))

    def test_implemented_needs_verified_code_or_observation(self):
        self.item["level"] = "implemented"
        self.claim.update(origin="observed", verification="verified", check=self.check)
        records.validate(self.ctx, self.batch)
        for patch in (dict(origin="documented"), dict(verification="unchecked"),
                      dict(verification="refuted"), dict(check=dict(self.check, scope="app")), dict(check=None)):
            with self.subTest(patch=patch), self.assertRaises(records.SchemaError):
                self.batch["records"][-2] = self.claim | patch
                records.validate(self.ctx, self.batch)

    def test_closure_classification_requires_pair_and_independent_proof(self):
        self.batch["records"].append(dict(
            id="gap", kind="uncertainty", scope="web", condition="Retries", alternatives=[],
            depends_on=["c4"], evidence=["e4"], impact="Double counts", missing_proof="Raw IDs"))
        self.root.joinpath("inputs/raw.csv").write_text("id\n1\n1\n")
        self.batch["expected"] = workspace.revision(self.ctx)
        proof = dict(id="raw", kind="evidence", path="inputs/raw.csv")
        update = dict(id="done", kind="uncertainty_update", scope="web", uncertainty_id="gap",
                      previous="gap", status="closed", evidence=["raw"], text="IDs repeat",
                      level="implemented", reasoning="Observed duplicate IDs in raw log")
        self.batch["records"].extend([proof, update])
        derived = update | dict(level="derived")
        for level in ("stated", "derived"):
            self.batch["records"][-1] = derived | dict(level=level)
            records.validate(self.ctx, self.batch)
        implemented = update | dict(origin="observed", check=self.check)
        for bad in (derived | dict(status="open"), derived | dict(level="approved"),
                    derived | dict(level="unknown"), derived | dict(reasoning=" "),
                    {k: v for k, v in derived.items() if k != "level"},
                    {k: v for k, v in derived.items() if k != "reasoning"},
                    update, update | dict(origin="code"), update | dict(check=self.check),
                    implemented | dict(origin="expert"), implemented | dict(level="derived"),
                    implemented | dict(check=self.check | dict(scope="app")),
                    implemented | dict(check=self.check | dict(at="yesterday"))):
            with self.subTest(bad=bad), self.assertRaises(records.SchemaError):
                self.batch["records"][-1] = bad
                records.validate(self.ctx, self.batch)
        self.batch["records"][-1] = implemented | dict(evidence=["e4"])
        with self.assertRaisesRegex(paths.Invalid, "independent_evidence_required"):
            records.validate(self.ctx, self.batch)
        self.batch["records"][-1] = implemented
        writer.apply(self.ctx, self.batch)
        self.assertEqual(json.loads(paths.state_read(self.ctx, "records/done.json")), implemented)
