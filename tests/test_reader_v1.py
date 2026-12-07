"""Read the frozen weekly definitions through separate installed CLI processes."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from tests.support import rights
from tests.test_cli import EX
from tests.test_migration_v1 import MigrationFixture, manifest
from tools.check_store import fragment, parse_markdown

ROOT = Path(__file__).resolve().parents[1]
APP = Path(os.environ.get("AC_TEST_APP", ROOT / "plugin/skills/analytics-context/scripts/ac.pyz")).resolve()
WEEKLY = ROOT / "tests/fixtures/v1/weekly"
SHARED = ["inputs/sources.md", "inputs/report context.md", "product/"]
READ_ONLY = rights(write=[], state="read")
GROWTH = READ_ONLY | dict.fromkeys(("metadata", "read", "share"), SHARED)
METHODS = {"c4": "checkout", "c5": "daily"}


class ReaderV1(MigrationFixture, unittest.TestCase):
    def setUp(self):
        self.lab = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.lab / "weekly collector"
        (self.root / "inputs").mkdir(parents=True)
        (self.root / "product").mkdir()
        fixtures = WEEKLY / "sources"
        for original, relative in [("original definitions.md", "sources.md"),
                                   ("report context.md", "report context.md")]:
            shutil.copyfile(fixtures / original, self.root / "inputs" / relative)
        self.approval = json.loads((fixtures / "finance approval.json").read_bytes())
        owner_locator = {"path": "inputs/owner.md", "section": f"## Finance approval dated {self.approval['date']}"}
        (self.root / owner_locator["path"]).write_text(
            f"{owner_locator['section']}\n\n{self.approval['approved_text']}\n", encoding="utf-8")
        (self.root / "product/metrics.md").write_text("# Metrics\n\nKeep the owner note.\n", encoding="utf-8")
        self.inputs = manifest(self.root / "inputs")
        plan = EX[2]["plan"] | {"domain": "web"}
        _, approved = self.approve(APP, EX[2] | {"plan": plan})
        self.save(EX[4], approved)
        self.save(EX[5] | {"records": [EX[5]["records"][0] | owner_locator]})

        self.rule = EX[6]["rule"] | {"id": "rule.finance.day-weighted", "value": self.approval["approved_text"]}
        request = EX[6] | self.version() | {
            "choice": "c5", "applies_to": self.approval["purpose"], "rule": self.rule,
            "confirmation": {"actor": self.approval["approver_role"], "at": self.approval["date"] + "T00:00:00Z",
                             "text": self.approval["approved_text"]},
        }
        self.resolved = self.call(APP, "resolve", request)["data"]
        self.confirmation = request["confirmation"]
        before = manifest(self.root)
        replay = self.call(APP, "resolve", request)
        self.assertEqual(replay["status"], "unchanged")
        self.assertEqual(replay["data"]["purpose_id"], self.resolved["purpose_id"])
        self.assertEqual(manifest(self.root), before)
        self.assertEqual(manifest(self.root / "inputs"), self.inputs)

    def version(self):
        snapshot = self.call(APP, "inspect", {"view": "current"})["data"]
        return {"plan_id": snapshot["plan_id"], "expected": snapshot["revision"]}

    def save(self, request, receipt=None):
        version = ({"plan_id": receipt["plan_id"], "expected": receipt["revision"]}
                   if receipt else self.version())
        batch = request | version
        self.call(APP, "validate", batch)
        self.call(APP, "apply", batch)

    def question(self, audience):
        return {"ids": ["weekly"], "scope": "web",
                "question": (WEEKLY / "prompts" / (audience + ".md")).read_text(encoding="utf-8").strip()}

    def read_packet(self, body, code=0, *, access=READ_ONLY, root=None):
        response = self.call(APP, "assemble", body, code, root=root, access=access)
        self.assertEqual(response["status"], "partial" if code == 3 else "ok")
        packet = response["data"]["packet"]
        self.assertEqual(response["issues"], packet["issues"])
        self.assertEqual(parse_markdown(response["data"]["markdown"]), packet)
        return response, packet

    def observed_methods(self, packet):
        choices = [d["choice"] for d in packet["decisions"]]
        self.assertLessEqual(len(choices), 1)
        return {"selected": METHODS[choices[0]] if choices else None,
                "alternatives": [METHODS[c["id"]] for c in packet["claims"] if c["id"] in METHODS]}

    def test_finance_does_not_choose_growth(self):
        before = manifest(self.root)
        finance_question = self.question("finance")
        _, finance_packet = self.read_packet(finance_question | {"applies_to": self.approval["purpose"]})
        finance = self.observed_methods(finance_packet)
        self.assertEqual(finance["selected"], "daily")
        self.assertCountEqual(finance["alternatives"], ["checkout", "daily"])
        decision, = finance_packet["decisions"]
        self.assertEqual(decision["id"], self.resolved["decision_id"])
        self.assertEqual(decision["confirmation"], self.confirmation)
        self.assertFalse(finance_packet["questions"])
        _, by_id = self.read_packet(finance_question | {"purpose_id": self.resolved["purpose_id"]})
        self.assertEqual(by_id["decisions"], finance_packet["decisions"])

        copy = self.lab / "fresh Growth reader"
        shutil.copytree(self.root, copy)
        growth_before = manifest(copy)
        result, growth_packet = self.read_packet(self.question("growth") | {"applies_to": "growth"}, 3,
                                                 access=GROWTH, root=copy)
        growth = self.observed_methods(growth_packet)
        self.assertIsNone(growth["selected"])
        self.assertEqual(len(growth["alternatives"]), 2)
        self.assertEqual(growth_packet["questions"][0]["options"], ["c4", "c5"])
        self.assertEqual(result["issues"], ["q1"])
        self.assertNotIn("purposes", growth_packet)
        for hidden in [self.resolved["purpose_id"], self.resolved["decision_id"], self.rule["id"],
                       self.approval["approver_role"], self.approval["approved_text"], "inputs/owner.md"]:
            self.assertNotIn(hidden, json.dumps(result))
        self.assertEqual(manifest(copy), growth_before)
        self.assertEqual(manifest(self.root), before)

    def test_missing_purpose_keeps_original_english_quotes_with_russian_question(self):
        before = manifest(self.root)
        _, discover = self.read_packet(self.question("missing-purpose"), 3)
        self.assertFalse(discover["decisions"])
        listed, = discover["purposes"]
        self.assertEqual(listed["id"], self.resolved["purpose_id"])
        self.assertEqual(listed["label"], self.approval["purpose"])

        body = self.question("missing-purpose") | {
            "question": "Как взвешивать недельную долю оплат? Приведи исходные формулировки."}
        _, packet = self.read_packet(body, 3, access=GROWTH)
        self.assertEqual(packet["question"], body["question"])
        self.assertIsNone(self.observed_methods(packet)["selected"])
        for source in packet["evidence"]:
            with self.subTest(evidence=source["id"]):
                self.assertEqual(source["path"], "inputs/sources.md")
                locator = next(row for row in EX[4]["records"] if row["id"] == source["id"])
                self.assertEqual(source["section"], locator["section"])
                raw = (WEEKLY / "sources/original definitions.md").read_bytes()
                original_quote = fragment(raw, locator)
                saved_quote = source["text"]
                self.assertEqual(saved_quote, original_quote)
                self.assertEqual(source["fragment_sha256"], sha256(original_quote.encode()).hexdigest())
                self.assertEqual(source["sha256"], sha256(raw).hexdigest())
        self.assertCountEqual([row["id"] for row in packet["evidence"]], ["e4", "e5"])

        selection = body | {"purpose_id": self.resolved["purpose_id"]}
        _, selected = self.read_packet(selection)
        approved, = [k for k in selected["knowledge"] if k["level"] == "approved"]
        self.assertEqual(approved["text"], self.approval["approved_text"])
        rule = next(row for row in selected["claims"] if row["id"] == self.rule["id"])
        conclusion = {"text": approved["text"], "level": approved["level"], "knowledge_ids": [approved["id"]],
                      "claim_ids": approved["claim_ids"], "evidence": approved["evidence"], "status": "fact",
                      "uncertainties": [], "limitations": rule["limitations"]}
        check = {"context": selection, "conclusions": [conclusion]}
        self.assertEqual(self.call(APP, "check-answer", check, access=READ_ONLY)["data"]["text_match"], "exact")
        changed = conclusion | {"text": "У каждого дня одинаковый вес."}
        refusal = self.call(APP, "check-answer", check | {"conclusions": [changed]}, 2, access=READ_ONLY)
        self.assertEqual(refusal["issues"][1]["pointer"], "/conclusions/0/text")
        self.assertEqual(manifest(self.root), before)

    def test_gap_depending_on_finance_rule_applies_only_to_finance(self):
        gap = {"kind": "uncertainty", "id": "finance-rule-check", "scope": "web",
               "condition": "Does the Finance operations report implement its selected rule?",
               "depends_on": [self.rule["id"]], "evidence": ["e6"], "alternatives": [],
               "impact": "The published Finance result may use different weights.",
               "missing_proof": "The current Finance operations report SQL."}
        self.save(EX[5] | {"group_id": "finance-check", "records": [gap]})
        before = manifest(self.root)
        _, finance = self.read_packet(self.question("finance") | {"applies_to": self.approval["purpose"]}, 3)
        self.assertEqual(finance["issues"], ["uncertainty:" + gap["id"]])
        self.assertEqual(finance["uncertainties"][0]["depends_on"], [self.rule["id"]])
        self.assertEqual(self.observed_methods(finance)["selected"], "daily")
        # Even with file permissions sufficient to discover Finance as an
        # available purpose, an answer for a different use cannot inherit its checks.
        for body in [self.question("growth") | {"applies_to": "growth"}, self.question("missing-purpose")]:
            with self.subTest(purpose=body.get("applies_to")):
                _, packet = self.read_packet(body, 3)
                self.assertIsNone(self.observed_methods(packet)["selected"])
                self.assertNotIn("uncertainties", packet)
                self.assertNotIn("uncertainty:" + gap["id"], packet["issues"])
                self.assertNotIn("e6", {e["id"] for e in packet["evidence"]})
                self.assertEqual(packet["questions"][0]["options"], ["c4", "c5"])
        self.assertEqual(manifest(self.root), before)

    def test_inapplicable_gap_cannot_reach_an_unrelated_approval(self):
        option = next(row for row in EX[4]["records"] if row["id"] == "c4")
        report = {"kind": "evidence", "id": "e-other", "path": "inputs/report context.md", "lines": [7, 8]}
        objects = [{"kind": "object", "id": key, "name": key, "type": "metric", "aliases": []}
                   for key in ["staffing-source", "staffing-metric"]]
        other_option = option | {"id": "staffing-option", "subject": "staffing-source", "object": "staffing-metric",
                                 "definition": {"path": report["path"], "lines": report["lines"]},
                                 "evidence": ["e-other"]}
        question = {"id": "staffing-question", "scope": "web", "text": "Settle the staffing metric for Growth",
                    "options": [other_option["id"]], "impact": "A different Growth report changes."}
        self.save(EX[5] | {"group_id": "staffing-subject", "records": [report, *objects, other_option],
                           "questions": [question]})
        decision = EX[6] | self.version() | {
            "group_id": "staffing-rule", "question_id": question["id"], "applies_to": "growth",
            "choice": other_option["id"], "evidence": [],
            "rule": {"id": "staffing-rule", "subject": "staffing-metric", "relation": "weights_by",
                     "value": "Use the separate staffing method for the Growth staffing metric."},
        }
        resolved = self.call(APP, "resolve", decision)["data"]
        gap = {"kind": "uncertainty", "id": "finance-staffing-check", "scope": "web",
               "condition": "Does the staffing source explain the Finance-specific implementation?",
               "depends_on": [self.rule["id"]], "evidence": ["e6", report["id"]], "alternatives": [],
               "impact": "Finance implementation check.", "missing_proof": "The current Finance SQL."}
        self.save(EX[5] | {"group_id": "finance-check", "records": [gap]})

        before = manifest(self.root)
        staffing = {"ids": ["staffing-metric"], "scope": "web", "question": question["text"], "applies_to": "growth"}
        for body in [self.question("growth") | {"applies_to": "growth"}, self.question("missing-purpose")]:
            with self.subTest(purpose=body.get("applies_to")):
                _, weekly = self.read_packet(body, 3)
                self.assertEqual([d["id"] for d in weekly["decisions"]], [])
                self.assertEqual([q["id"] for q in weekly["questions"]], ["q1"])
                self.assertCountEqual([c["id"] for c in weekly["claims"]], ["c4", "c5"])
                self.assertEqual([p["id"] for p in weekly["purposes"]], [self.resolved["purpose_id"]])
        _, direct = self.read_packet(staffing)
        self.assertEqual([d["id"] for d in direct["decisions"]], [resolved["decision_id"]])
        self.assertEqual(manifest(self.root), before)

    def test_published_evidence_retains_origin_purpose(self):
        page = "product/index.md"
        public = {"kind": "evidence", "id": "report-index", "path": page, "section": "## Shared report guide"}
        public_text = "The checkout report lists the original weekly definitions."
        self.save(EX[5] | {"group_id": "public-index", "records": [public], "additions": [
            {"path": page, "purpose": "navigation", "heading": "Shared report guide", "text": public_text}]})

        def relation(key, proof, predicate):
            return {"kind": "fact", "type": "relation", "id": key, "scope": "web", "previous": None,
                    "depends_on": ["widget", "weekly", proof],
                    "payload": {"from": "widget", "to": "weekly", "predicate": predicate,
                                "valid_from": self.approval["date"], "valid_to": None}}

        finance = relation("finance-report-path", self.resolved["decision_id"], "selected approach for Finance")
        finance_text = "Finance reviews the day-weighted report with its own month-end worksheet."
        self.save(EX[5] | {"group_id": "publish-finance", "records": [finance], "additions": [
            {"path": page, "purpose": "navigation", "heading": "Finance report guide", "text": finance_text}]})
        entry = {"kind": "evidence", "id": "finance-index", "path": page, "section": "## Finance report guide"}
        self.save(EX[5] | {"group_id": "bind-finance", "records": [entry]})
        cited = relation("finance-report-index", entry["id"], "documents the selected Finance approach")
        shared = relation("shared-report-index", public["id"], "documents the original weekly definitions")
        self.save(EX[5] | {"group_id": "report-indexes", "records": [cited, shared]})

        before = manifest(self.root)
        finance_body = self.question("finance") | {"applies_to": self.approval["purpose"]}
        selected = self.call(APP, "assemble", finance_body, access=READ_ONLY)["data"]
        self.assertCountEqual([row["id"] for row in selected["packet"]["facts"]],
                              [finance["id"], cited["id"], shared["id"]])
        quote = next(row["text"] for row in selected["packet"]["evidence"] if row["id"] == entry["id"])
        self.assertEqual(quote, entry["section"] + "\n\n" + finance_text)
        self.assertIn(finance_text, selected["markdown"])

        growth_body = self.question("growth") | {"applies_to": "growth"}
        for access, body in [(READ_ONLY, growth_body), (GROWTH, growth_body),
                             (READ_ONLY, self.question("missing-purpose"))]:
            with self.subTest(purpose=body.get("applies_to"), restricted=access == GROWTH):
                result = self.call(APP, "assemble", body, 3, access=access)["data"]
                self.assertEqual([row["id"] for row in result["packet"]["facts"]], [shared["id"]])
                self.assertIn(public_text, result["markdown"])
                self.assertNotIn(finance_text, result["markdown"])
                self.assertNotIn(entry["id"], {row["id"] for row in result["packet"]["evidence"]})
        for access in [READ_ONLY, GROWTH]:
            hidden = self.call(APP, "assemble", growth_body | {"ids": [cited["id"]]}, 2, access=access)
            absent = self.call(APP, "assemble", growth_body | {"ids": ["absent"]}, 2, access=access)
            self.assertEqual(hidden, absent)
        self.assertEqual(manifest(self.root), before)

    def test_finance_check_preserves_shared_alternative_for_growth(self):
        gap = {"kind": "uncertainty", "id": "finance-comparison", "scope": "web",
               "condition": "Does the Finance implementation follow its selected rule instead of S4?",
               "depends_on": [self.rule["id"], "c4"], "evidence": ["e6"], "alternatives": [],
               "impact": "The published Finance result may use different weights.",
               "missing_proof": "The current Finance operations report SQL."}
        self.save(EX[5] | {"group_id": "finance-comparison", "records": [gap]})

        before = manifest(self.root)
        finance_body = self.question("finance") | {"purpose_id": self.resolved["purpose_id"]}
        _, finance = self.read_packet(finance_body, 3)
        self.assertEqual(self.observed_methods(finance)["selected"], "daily")
        self.assertEqual([u["id"] for u in finance["uncertainties"]], [gap["id"]])

        for body in [self.question("growth") | {"applies_to": "growth"}, self.question("missing-purpose")]:
            with self.subTest(purpose=body.get("applies_to")):
                # The reader can see the sources. The rule's purpose governs
                # which checks apply to this particular request.
                _, packet = self.read_packet(body, 3)
                self.assertCountEqual([row["id"] for row in packet["claims"]], ["c4", "c5"])
                question, = packet["questions"]
                self.assertEqual(question["id"], "q1")
                self.assertCountEqual(question["options"], ["c4", "c5"])
                self.assertFalse(packet["decisions"])
                self.assertNotIn("uncertainties", packet)
                self.assertCountEqual([row["id"] for row in packet["evidence"]], ["e4", "e5"])
        self.assertEqual(manifest(self.root), before)
