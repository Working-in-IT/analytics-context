"""Read and write the frozen Shop trace through the installed wire-v1 CLI."""
from collections import Counter
import csv
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from tests.support import approval, rights
from tests.test_migration_v1 import MigrationFixture, manifest


ROOT = Path(__file__).resolve().parents[1]
APP = Path(os.environ.get("AC_TEST_APP", ROOT / "plugin/skills/analytics-collect/scripts/ac.pyz")).resolve()
SHOP = ROOT / "tests/fixtures/v1/shop/sources"
SOURCES = {
    "contract": ("tracking contract.md", [1, 10], "documentation", "Event and operation identities."),
    "handler": ("payment handler.txt", [1, 13], "service_code", "Code excerpt, deployment unverified."),
    "deliveries": ("deliveries.csv", [1, 7], "events", "One order, delivery completeness unverified."),
    "query": ("refund mart.sql", [1, 16], "etl", "SQL text, execution unverified."),
    "mart": ("mart sample.csv", [1, 4], "warehouse", "Sample rows, warehouse completeness unverified."),
    "widget": ("widget.json", [1, 7], "bi", "Saved configuration widget-24, live BI unverified."),
    "control": ("control extract.csv", [1, 2], "warehouse", "Independent supplied control for order o1."),
    "limited": ("limited refund extract.csv", [1, 4], "warehouse", "Export omits payment and operation IDs."),
    "cached": ("cached widget.md", [1, 5], "bi", "Cached widget-18, current configuration unknown."),
    "finance": ("Finance workbook notes.md", [2, 4], "documentation", "Proposed finance interpretation."),
    "support": ("Support handbook.md", [2, 4], "documentation", "Proposed support interpretation."),
}


def location(key):
    filename, lines, _, _ = SOURCES[key]
    return {"path": "inputs/" + filename, "lines": lines}


def entity(id_, type_, name):
    return dict(kind="object", id=id_, type=type_, name=name, aliases=[])


def edge(id_, start, end, predicate, *proof):
    return dict(kind="fact", type="relation", id=id_, scope="shop", previous=None,
                depends_on=[start, end, *proof], payload={
                    "from": start, "to": end, "predicate": predicate,
                    # Test snapshot date. The fixture establishes no deployment date.
                    "valid_from": "2026-11-25", "valid_to": None,
                })


def claim(id_, subject, object_, relation, source):
    return dict(kind="claim", id=id_, subject=subject, object=object_, relation=relation, scope="shop",
                definition=location(source), evidence=["e-" + source], origin="documented",
                verification="unchecked", approval="pending", freshness="current", limitations=[])


def csv_rows(fragment):
    return list(csv.DictReader(StringIO(fragment)))


class TraceV1(MigrationFixture, unittest.TestCase):
    def setUp(self):
        self.lab = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.lab / "shop write workspace"
        inputs = self.root / "inputs"
        inputs.mkdir(parents=True)
        for filename, *_ in SOURCES.values():
            shutil.copyfile(SHOP / filename, inputs / filename)
        self.frozen_inputs = manifest(inputs)
        self.request = approval()
        self.request["plan"].update(domain="shop", scope="Trace the synthetic refund widget",
                                    read=[location(key)["path"] for key in SOURCES] + self.request["plan"]["write"])
        _, self.snapshot = self.approve(APP, self.request)

    def batch(self, group_id, rows, *, questions=()):
        return dict(run_id="synthetic-trace", group_id=group_id, additions=[],
                    records=rows, questions=list(questions), plan_id=self.snapshot["plan_id"],
                    expected=self.snapshot["revision"])

    def commit(self, group_id, rows, *, questions=()):
        batch = self.batch(group_id, rows, questions=questions)
        before = manifest(self.root)
        self.call(APP, "validate", batch)
        self.assertEqual(manifest(self.root), before)
        self.assertEqual(self.call(APP, "apply", batch)["data"]["state"], "committed")
        self.snapshot = self.call(APP, "inspect", {"view": "current"})["data"]
        return batch

    def layer(self, key, *objects):
        evidence_id = "e-" + key
        self.commit(key, [dict(kind="evidence", id=evidence_id, **location(key)), *objects])
        bound = next(row for row in self.snapshot["records"] if row["id"] == evidence_id)
        _, _, source_type, limit = SOURCES[key]
        return dict(kind="fact", id="s-" + key, type="source", scope="shop", previous=None,
                    depends_on=[evidence_id], payload=dict(
                        source_type=source_type, owner="Synthetic Shop fixture", locator=location(key),
                        revision=bound["fragment_sha256"], observed_at=bound["read_at"],
                        evidence=evidence_id, limitations=[limit], priority="high", depth="fragment"))

    def materialize_trace(self):
        layers = [
            self.layer("contract", entity("event-contract", "documentation", "Payment events contract 3")),
            self.layer("handler", entity("payments-handler", "service-code", "payments-service-17")),
        ]
        delivery_entities = [entity("broker-export", "events", "Broker delivery export")]
        for type_, ids in [("payment", ["p1", "p2"]), ("refund-operation", ["r1", "r2"]),
                           ("delivery", ["d03", "d04", "d05"]), ("event", ["e03", "e04", "e05"])]:
            delivery_entities.extend(entity(id_, type_, id_) for id_ in ids)
        layers += [
            self.layer("deliveries", *delivery_entities),
            self.layer("query", entity("refund-query", "transformation", "Refund mart SQL")),
            self.layer("mart", entity("refund-mart", "warehouse", "refund_widget_mart")),
            self.layer("widget", entity("saved-widget", "widget", "Refund share widget-24")),
            self.layer("control", entity("o1-control", "observation", "Independent control for o1")),
        ]
        relations = [
            edge("contract-handler", "event-contract", "payments-handler", "defines emissions in",
                 "s-contract", "s-handler"),
            edge("handler-export", "payments-handler", "broker-export", "emits events recorded in",
                 "s-handler", "s-deliveries"),
            edge("export-query", "broker-export", "refund-query", "supplies broker_deliveries to",
                 "s-deliveries", "s-query"),
            edge("query-mart", "refund-query", "refund-mart", "deduplicates refunds before payment_id join",
                 "s-query", "s-mart"),
            edge("mart-widget", "refund-mart", "saved-widget", "supplies joined rows to",
                 "s-mart", "s-widget"),
            edge("contract-control", "event-contract", "o1-control", "supplies event semantics for",
                 "s-contract", "s-control"),
        ]
        for delivery, event, refund in [("d03", "e03", "r1"), ("d04", "e04", "r1"), ("d05", "e05", "r2")]:
            relations += [
                edge("envelope-" + delivery, delivery, event, "delivers", "s-deliveries"),
                edge("operation-" + event, event, refund, "identifies refund operation", "s-deliveries"),
                edge("presence-" + delivery, "broker-export", delivery, "contains", "s-deliveries"),
            ]
        for refund in ["r1", "r2"]:
            relations.append(edge("payment-" + refund, refund, "p1", "refunds payment", "s-deliveries"))
        relations.append(edge("presence-p2", "broker-export", "p2", "contains capture", "s-deliveries"))
        relations.append(edge("r1-retry", "d04", "d03", "possible retry with a new event ID for r1",
                              "s-deliveries", "s-handler", "s-contract"))
        return self.commit("lineage", layers + relations)

    def handoff(self, seed):
        # A copied, closed workspace has a different physical root and every
        # invocation starts a new process. No collector context is reused.
        copy = self.lab / "fresh reader"
        shutil.copytree(self.root, copy)
        return copy, {"ids": [seed], "scope": "shop", "question": "How is refund share built?"}

    def test_two_refunds_one_retry(self):
        batch = self.materialize_trace()
        before = manifest(self.root)
        self.assertEqual(self.call(APP, "apply", batch)["status"], "unchanged")
        self.assertEqual(manifest(self.root), before)
        self.assertEqual(manifest(self.root / "inputs"), self.frozen_inputs)
        copy, request = self.handoff("saved-widget")
        packet = self.call(APP, "assemble", request, root=copy)["data"]["packet"]
        evidence = {row["id"]: row for row in packet["evidence"]}
        findings = {row["id"]: row for row in packet["facts"]}
        def ids_for(type_):
            return {row["id"] for row in packet["objects"] if row["type"] == type_}

        payment_ids = ids_for("payment")
        refund_ids = ids_for("refund-operation")
        limits = findings["r1-retry"]["payload"]["predicate"]
        self.assertEqual(payment_ids, {"p1", "p2"})
        self.assertEqual(refund_ids, {"r1", "r2"})
        self.assertEqual(ids_for("delivery"), {"d03", "d04", "d05"})
        self.assertEqual(ids_for("event"), {"e03", "e04", "e05"})
        self.assertIn("retry", limits)
        self.assertEqual(findings["envelope-d04"]["payload"]["to"], "e04")
        self.assertEqual(findings["operation-e03"]["payload"]["to"], "r1")
        self.assertEqual(findings["operation-e04"]["payload"]["to"], "r1")
        self.assertEqual(findings["operation-e05"]["payload"]["to"], "r2")
        for key in ["contract", "handler", "deliveries", "query", "mart", "widget", "control"]:
            row = evidence["e-" + key]
            source = findings["s-" + key]["payload"]
            raw = (SHOP / SOURCES[key][0]).read_bytes()
            self.assertEqual(row["text"].encode(), raw)
            self.assertEqual(source["revision"], sha256(raw).hexdigest())
            self.assertEqual(source["observed_at"], row["read_at"])
            self.assertEqual(source["locator"], location(key))
        self.assertEqual(findings["export-query"]["payload"]["from"], "broker-export")
        self.assertEqual(findings["query-mart"]["payload"]["from"], "refund-query")
        self.assertEqual(findings["query-mart"]["payload"]["to"], "refund-mart")
        self.assertEqual(findings["mart-widget"]["payload"]["to"], "saved-widget")

        # Independent arithmetic oracle. The CLI provides excerpts and links.
        rows = csv_rows(evidence["e-deliveries"]["text"])
        captures = {row["payment_id"]: int(row["amount"]) for row in rows
                    if row["event_type"] == "payment_captured"}
        unique_refunds = {row["refund_operation_id"]: (row["payment_id"], int(row["amount"]))
                          for row in rows if row["event_type"] == "refund_completed"}
        self.assertEqual(len(unique_refunds), 2)
        self.assertEqual(unique_refunds, {"r1": ("p1", 10), "r2": ("p1", 15)})
        self.assertEqual(sum(row["refund_operation_id"] == "r1" for row in rows), 2)
        payment_basis = len({pay for pay, _ in unique_refunds.values()}), len(captures)
        value_basis = sum(amount for _, amount in unique_refunds.values()), sum(captures.values())
        self.assertEqual(payment_basis, (1, 2))
        self.assertEqual(value_basis, (25, 150))
        query = evidence["e-query"]["text"]
        self.assertIn("GROUP BY refund_operation_id, payment_id", query)
        self.assertIn("LEFT JOIN refund_operations AS r ON p.payment_id = r.payment_id", query)
        mart = csv_rows(evidence["e-mart"]["text"])
        self.assertEqual(Counter(row["payment_id"] for row in mart), {"p1": 2, "p2": 1})
        widget = json.loads(evidence["e-widget"]["text"])
        self.assertEqual(widget["source"], "refund_widget_mart")
        self.assertEqual(widget["saved_revision"], "widget-24")
        self.assertEqual(widget["expression"], "SUM(refund_amount) * 1.0 / NULLIF(SUM(payment_amount), 0)")
        self.assertEqual(widget["filters"], {"order_id": "o1"})
        displayed = [row for row in mart if row["order_id"] == widget["filters"]["order_id"]]
        reported_basis = (sum(int(row["refund_amount"] or 0) for row in displayed),
                          sum(int(row["payment_amount"]) for row in displayed))
        self.assertEqual(reported_basis, (25, 250))
        control, = csv_rows(evidence["e-control"]["text"])
        self.assertEqual(control, {"order_id": "o1", "captured_payments": "2", "refunded_payments": "1",
                                   "captured_amount": "150", "refunded_amount": "25"})

    def test_unavailable_widget_returns_partial_packet_with_independent_lineage(self):
        self.materialize_trace()
        copy, request = self.handoff("saved-widget")
        widget = copy / location("widget")["path"]
        changed = widget.read_bytes().replace(b"widget-24", b"widget-25")
        for case, content in [("changed", changed), ("invalid UTF-8", b"\xff\xfe\x00\x00"), ("missing", None)]:
            with self.subTest(case=case):
                if content is None:
                    widget.unlink()
                else:
                    widget.write_bytes(content)
                before = manifest(copy)
                result = self.call(APP, "assemble", request, 3, root=copy)
                self.assertEqual(result["status"], "partial")
                packet = result["data"]["packet"]
                self.assertCountEqual(result["issues"], ["recheck:mart-widget", "recheck:s-widget"])
                self.assertEqual(packet["issues"], result["issues"])
                markdown_issues = result["data"]["markdown"].split("**Issues**\n\n", 1)[1].splitlines()[0]
                self.assertEqual(json.loads(markdown_issues), result["issues"])
                evidence = {row["id"]: row for row in packet["evidence"]}
                findings = {row["id"]: row for row in packet["facts"]}
                self.assertEqual(evidence["e-widget"]["freshness"], "stale")
                self.assertNotIn("text", evidence["e-widget"])
                self.assertNotIn("widget-25", json.dumps(result))
                self.assertEqual(findings["s-widget"]["freshness"], "stale")
                self.assertEqual(findings["mart-widget"]["freshness"], "stale")
                self.assertNotEqual(findings["query-mart"].get("freshness"), "stale")
                self.assertIn("payments-service-17", evidence["e-handler"]["text"])
                candidates = self.call(APP, "search", {"scope": "shop", "query": "mart-widget"},
                                       root=copy)["data"]["candidates"]
                by_id = {row["id"]: row for row in candidates}
                self.assertEqual(by_id["mart-widget"]["freshness"], "stale")
                self.assertNotEqual(by_id["query-mart"]["freshness"], "stale")
                self.assertEqual(manifest(copy), before)

    def test_refused_links_leave_two_rules_and_missing_keys_in_the_packet(self):
        self.materialize_trace()
        self.layer("limited", entity("limited-export", "export", "Limited refund extract"))
        self.layer("cached", entity("cached-config", "widget", "Cached refund widget"))
        self.layer("support", entity("payment-share", "metric", "Refunded payment share"))
        self.layer("finance", entity("amount-share", "metric", "Refunded value share"))
        count = claim("count-rule", "event-contract", "payment-share", "supports count rule", "support")
        amount = claim("amount-rule", "event-contract", "amount-share", "supports value rule", "finance")
        extract = claim("extract-coverage", "event-contract", "limited-export", "describes export", "limited")
        extract["coverage"] = dict(unit="One export row", supports="Lists completed amounts for o1",
                                   cannot_verify="No payment, refund operation or delivery key")
        cached = claim("cached-coverage", "event-contract", "cached-config", "describes cache", "cached")
        gaps = [
            dict(kind="uncertainty", id="missing-join-keys", scope="shop",
                 condition="Do repeated export rows identify the same operation?", evidence=["e-limited"],
                 alternatives=["Repeated delivery of one operation", "Two completed operations"],
                 impact="Different operation and payment counts may fit the export",
                 missing_proof="A permitted extract with payment, operation and delivery IDs",
                 depends_on=["extract-coverage"]),
            dict(kind="uncertainty", id="missing-current-layer", scope="shop",
                 condition="Does the current widget use the cached fields and filters?", evidence=["e-cached"],
                 alternatives=[], impact="The current denominator is unresolved",
                 missing_proof="An approved current widget and the SQL and join keys it uses",
                 depends_on=["cached-coverage"]),
        ]
        question = dict(id="refund-rule", scope="shop", text="Which rule should this report use?",
                        options=["count-rule", "amount-rule"], impact="Each rule has a different denominator")
        self.commit("open-conditions", [count, amount, extract, cached, *gaps], questions=[question])

        copy, request = self.handoff("event-contract")
        (copy / location("widget")["path"]).unlink()
        before = manifest(copy)
        denied_layers = {"deliveries", "query", "mart", "widget", "control"}
        allowed = [location(key)["path"] for key in SOURCES.keys() - denied_layers]
        access = rights(metadata=allowed, read=allowed, share=allowed, write=[], state="read")
        result = self.call(APP, "assemble", request, 3, root=copy, access=access)
        self.assertEqual(result["status"], "partial")
        self.assertFalse(any(issue.startswith("recheck:") for issue in result["issues"]))
        packet = result["data"]["packet"]
        self.assertEqual(packet["decisions"], [])
        self.assertEqual(packet["questions"][0]["options"], ["count-rule", "amount-rule"])
        self.assertEqual({row["id"]: row["status"] for row in packet["uncertainties"]},
                         {"missing-join-keys": "open", "missing-current-layer": "open"})
        fragments = {row["id"]: row["text"] for row in packet["evidence"]}
        for key in ["support", "finance"]:
            raw = (SHOP / SOURCES[key][0]).read_bytes().splitlines(keepends=True)
            self.assertEqual(fragments["e-" + key].encode(), b"".join(raw[1:4]))
        self.assertNotIn("payment_id", csv_rows(fragments["e-limited"])[0])
        self.assertNotIn("refund_operation_id", csv_rows(fragments["e-limited"])[0])
        self.assertEqual({row["id"] for row in packet["facts"]}, {"contract-handler", "s-handler", "s-contract"})
        search = self.call(APP, "search", {"scope": "shop", "query": "widget-24"}, root=copy, access=access)
        self.assertEqual(search["data"]["candidates"], [])
        for seed in ["saved-widget", "missing-id"]:
            refused = self.call(APP, "assemble", request | {"ids": [seed]}, 2, root=copy, access=access)
            self.assertEqual(refused, {"status": "denied", "v": 1, "data": {}, "issues": ["denied"]})
        for key in denied_layers:
            self.assertNotIn(location(key)["path"], json.dumps(result))
        self.assertEqual(manifest(copy), before)

    def test_source_descriptor_requires_the_current_approved_scope_and_fragment(self):
        bound = self.layer("widget")
        before = manifest(self.root)
        for source in [bound | {"scope": "other-shop"},
                       bound | {"payload": bound["payload"] | {"revision": "0" * 64}}]:
            for op in ["validate", "apply"]:
                self.assertEqual(self.call(APP, op, self.batch("out-of-scope", [source]), 2)["status"], "invalid")
        self.assertEqual(manifest(self.root), before)
        (self.root / location("widget")["path"]).write_bytes(b'{"saved_revision":"later"}\n' * 7)
        self.snapshot = self.call(APP, "inspect", {"view": "current"})["data"]
        before = manifest(self.root)
        for op in ["validate", "apply"]:
            updated = self.call(APP, op, self.batch("out-of-scope", [bound]), 3)
            self.assertEqual(updated["status"], "conflict")
        self.assertEqual(manifest(self.root), before)
