"""Exercise typed records through the existing writer and authorized reads."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from ac import context, decisions, index, paths, publish, records, workspace, writer
from tests.support import approval, approved, proposal, rights, signed_plan
from tools.store_fixture import reveal


APP = Path(__file__).resolve().parents[1] / "ac.pyz"


class Interrupted(BaseException):
    pass


def relation(id_="edge1", previous=None, extra=(), **payload):
    return dict(kind="fact", id=id_, type="relation", scope="store",
                depends_on=["widget", "weekly", "e4", *extra], previous=previous,
                payload=dict({"from": "widget", "to": "weekly", "predicate": "tracks",
                              "valid_from": "2026-01-01", "valid_to": None}, **payload))


def visible_ids(ctx):
    view = workspace.inspect(ctx, {"view": "current"})
    return {row["id"] for row in view["records"] + view["questions"]}


class Facts(unittest.TestCase):
    def setUp(self):
        lab = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(lab).resolve() / "store"
        self.ctx = self.enterContext(approved(self.root))
        writer.apply(self.ctx, proposal(self.root))
        reveal(self.root, self.root.parent / "store.receipt.json")
        writer.apply(self.ctx, self.batch("reveal", [
            dict(kind="evidence", id="secret-proof", path="inputs/owner.md",
                 section="## S6. Metric owner decision dated 26.10.2026")
        ]))

    def version(self):
        return dict(plan_id=self.ctx.plan_id, expected=workspace.revision(self.ctx))

    def batch(self, group_id, rows, additions=()):
        return dict(run_id="facts", group_id=group_id, additions=list(additions),
                    records=rows, questions=[]) | self.version()

    def restrict(self):
        return self.enterContext(paths.Access(
            self.root, rights(share=["inputs/sources.md", "product/"])
        ))

    def packet(self, ctx, id_="widget", **options):
        return context.assemble(ctx, dict(ids=[id_], scope="store", question="What tracks this?") | options)

    def search(self, ctx, query):
        return index.search(ctx, dict(scope="store", query=query))

    def add_predecessor(self):
        secret_id = "private-edge"
        canary = "restricted-lineage-canary"
        initial = self.batch("first", [
            relation(secret_id, extra=["secret-proof"], predicate=canary)
        ])
        self.assertEqual(writer.apply(self.ctx, initial)["state"], "committed")
        successor = self.batch("successor", [
            relation("public-looking-edge", previous=secret_id, extra=[secret_id])
        ], [dict(path="product/index.md", purpose="navigation", heading="Typed edge", text=canary)])
        self.assertEqual(writer.apply(self.ctx, successor)["state"], "committed")
        return secret_id, canary, successor

    def test_hidden_dependency(self):
        secret_id, canary, successor = self.add_predecessor()
        self.assertIn(secret_id, visible_ids(self.ctx))
        self.assertEqual(
            {r["id"] for r in self.packet(self.ctx)["packet"]["facts"]},
            {secret_id, "public-looking-edge"}
        )
        restricted = self.restrict()
        self.assertNotIn(secret_id, visible_ids(restricted))
        self.assertNotIn("public-looking-edge", visible_ids(restricted))
        # Keep a visible graph entry and a scope so this exercises the scope's
        # packet, back-links and counts instead of an entirely absent scope.
        writer.apply(self.ctx, self.batch("other-edge", [relation("standalone-edge")]))
        packet = self.packet(restricted)
        self.assertNotIn(canary, json.dumps(packet))
        self.assertEqual([r["id"] for r in packet["packet"]["facts"]], ["standalone-edge"])
        self.assertEqual(index.scopes(restricted, {"query": "store"})["scopes"][0]["count"], 1)
        self.assertNotIn(canary, json.dumps(self.search(restricted, "widget")))
        for key in (secret_id, "public-looking-edge", "absent"):
            with self.assertRaisesRegex(paths.Invalid, "^denied$"):
                self.packet(restricted, key)
        narrowed = approval()
        narrowed["run_id"] = "limit"
        narrowed["plan"]["read"] = ["inputs/sources.md", "product/"]
        workspace.approve(self.ctx, signed_plan(self.ctx, narrowed))
        with self.assertRaisesRegex(paths.Invalid, "^denied$"):
            paths.read_bytes(self.ctx, "product/index.md")
        restricted_packet = {k: v for k, v in self.packet(self.ctx)["packet"].items()
                             if k != "checked_at"}
        self.assertNotIn(canary, json.dumps(restricted_packet))
        # The original approval is needed for exact writer replay.
        original = approval()
        original["run_id"] = "restore"
        workspace.approve(self.ctx, signed_plan(self.ctx, original))
        replay = writer.apply(self.ctx, successor)
        self.assertEqual(replay["state"], "unchanged")

    def test_denied_predecessor_in_warm_cache(self):
        secret_id, canary, _ = self.add_predecessor()
        writer.apply(self.ctx, self.batch("others", [
            relation("visible-edge", predicate="independent-public-term")
        ]))
        restricted = self.restrict()
        cold = self.search(restricted, canary)
        self.assertFalse(cold)
        self.assertIn(secret_id, {r["id"] for r in self.search(self.ctx, canary)})
        index.rebuild(self.ctx, {"run_id": "warm"} | self.version())
        cache = self.root / paths.STATE / "cache/search.sqlite"
        before = cache.read_bytes()
        with patch.object(index, "_build", side_effect=AssertionError("owner missed warm index")):
            self.assertIn(secret_id, {r["id"] for r in self.search(self.ctx, canary)})
        warm = self.search(restricted, canary)
        warm_cache_output = json.dumps(warm)
        self.assertEqual(cold, warm)
        self.assertNotIn(canary, warm_cache_output)
        results = self.search(restricted, "independent-public-term")
        self.assertIn("visible-edge", {r["id"] for r in results})
        self.assertNotIn(secret_id, json.dumps(results))
        self.assertNotIn("public-looking-edge", json.dumps(results))
        self.assertEqual(before, cache.read_bytes())

    def test_fact_recovery_covers_records_and_both_documents(self):
        base = relation("initial")
        writer.apply(self.ctx, self.batch("base", [base]))
        batch = self.batch("recover", [relation("revision", "initial", ["initial"])], [
            dict(path="product/metrics.md", heading="Recovered edges", text="Metric relation"),
            dict(path="product/index.md", purpose="navigation", heading="Recovered index", text="Index relation"),
        ])
        published = publish.install
        metrics = self.root / "product/metrics.md"
        nav = self.root / "product/index.md"

        def stop_after_first(ctx, target):
            published(ctx, target)
            raise Interrupted

        key = {k: batch[k] for k in ("plan_id", "run_id", "group_id")}
        with patch.object(publish, "install", stop_after_first), self.assertRaises(Interrupted):
            writer.apply(self.ctx, batch)
        self.assertIn("## Recovered edges", metrics.read_text())
        self.assertFalse(nav.exists())
        self.assertNotIn("revision", visible_ids(self.ctx))
        self.assertEqual(writer.recover(self.ctx, key)["state"], "committed")
        self.assertIn("revision", visible_ids(self.ctx))
        self.assertEqual(writer.recover(self.ctx, key)["state"], "unchanged")
        self.assertEqual(writer.apply(self.ctx, batch)["state"], "unchanged")
        self.assertEqual(metrics.read_text().count("## Recovered edges"), 1)
        self.assertEqual(nav.read_text().count("## Recovered index"), 1)

    def test_fact_recovery_pins_previous_record(self):
        writer.apply(self.ctx, self.batch("base", [relation("initial")]))
        batch = self.batch("recover", [relation("revision", "initial", ["initial"])], [
            dict(path="product/index.md", purpose="navigation", heading="Recovered index", text="Index relation"),
        ])
        published = publish.install

        def stop_after_first(ctx, target):
            published(ctx, target)
            raise Interrupted

        with patch.object(publish, "install", stop_after_first), self.assertRaises(Interrupted):
            writer.apply(self.ctx, batch)
        predecessor = self.root / paths.STATE / "records/initial.json"
        predecessor.write_bytes(predecessor.read_bytes() + b"\n")
        key = {k: batch[k] for k in ("plan_id", "run_id", "group_id")}
        with self.assertRaisesRegex(paths.Conflict, "inspect_conflict"):
            writer.recover(self.ctx, key)
        self.assertFalse((self.root / paths.STATE / "records/revision.json").exists())

    def test_reconcile_cannot_release_fact_after_predecessor_bytes_change(self):
        marker = "predecessor-visibility-metadata"
        writer.apply(self.ctx, self.batch("base", [relation("initial", predicate=marker)]))
        batch = self.batch("reconcile", [relation("revision", "initial", ["initial"])], [
            dict(path="product/index.md", purpose="navigation", heading="Repair", text="Draft"),
        ])
        published = publish.install

        def stop_after_fact(ctx, target):
            published(ctx, target)
            if target["path"].endswith("/revision.json"):
                raise Interrupted

        with patch.object(publish, "install", stop_after_fact), self.assertRaises(Interrupted):
            writer.apply(self.ctx, batch)
        predecessor = self.root / paths.STATE / "records/initial.json"
        predecessor.write_bytes(predecessor.read_bytes() + b"\n")
        key = {k: batch[k] for k in ("plan_id", "run_id", "group_id")}
        observed = writer.recover(self.ctx, key | dict(action="inspect-conflict"))
        self.assertNotIn(marker, json.dumps(observed))
        changed = next(item for item in observed["dependencies"]
                       if item["path"].endswith("/initial.json"))
        self.assertNotEqual(changed["before"], changed["actual"])
        result = writer.recover(self.ctx, key | dict(
            action="reconcile", observed=observed["observed"],
            accept_current=[row["id"] for row in observed["targets"]],
            confirmation=approval()["confirmation"]))
        self.assertEqual(result["quarantined_ids"], ["revision"])
        self.assertEqual(result["released_ids"], [])

    def test_damaged_predecessor_cannot_regain_recovery_visibility(self):
        limited = approval()
        limited["run_id"] = "limit"
        limited["plan"]["read"] = ["inputs/sources.md", "product/"]
        workspace.approve(self.ctx, signed_plan(self.ctx, limited))
        old = proposal(self.root)["records"][-2]
        writer.apply(self.ctx, self.batch("scoped-claim", [dict(old, id="guarded-claim", scope="store")]))
        nav = "product/index.md"
        writer.apply(self.ctx, self.batch("publishing-fact", [
            relation("publishing-fact", extra=["guarded-claim"]),
        ], [dict(path=nav, purpose="navigation", heading="Generated material", text="Material")]))
        writer.apply(self.ctx, self.batch("predecessor", [relation("initial", predicate="documents " + nav)]))
        batch = self.batch("hidden-successor", [relation("hidden-next", "initial", ["initial"])])

        with patch.object(publish, "install", side_effect=Interrupted), self.assertRaises(Interrupted):
            writer.apply(self.ctx, batch)
        key = {k: batch[k] for k in ("plan_id", "run_id", "group_id")}
        observed = writer.recover(self.ctx, key | dict(action="inspect-conflict"))
        copy = observed["targets"][0]["copy_id"]

        broad = approval() | dict(run_id="broader")
        workspace.approve(self.ctx, signed_plan(self.ctx, broad))
        guard = dict(id="late-guard", kind="uncertainty", scope="store", condition="Private caveat",
                     evidence=["secret-proof"], alternatives=[], impact="Requires review",
                     missing_proof="Owner confirmation", depends_on=["guarded-claim"])
        writer.apply(self.ctx, self.batch("new-guard", [guard]))
        limited["run_id"] = "relimit"
        workspace.approve(self.ctx, signed_plan(self.ctx, limited))
        self.assertNotIn("initial", visible_ids(self.ctx))

        inspect = key | dict(action="inspect-conflict", copy_id=copy)
        adjudicate = key | dict(action="reconcile", observed=observed["observed"],
                               accept_current=[row["id"] for row in observed["targets"]],
                               confirmation=approval()["confirmation"])
        for request in (inspect, adjudicate):
            with self.assertRaisesRegex(paths.Invalid, "^denied$"):
                writer.recover(self.ctx, request)
        predecessor = self.root / paths.STATE / "records/initial.json"
        predecessor.write_bytes(predecessor.read_bytes() + b"\n")
        for request in (inspect, adjudicate):
            with self.assertRaisesRegex(paths.Invalid, "^denied$"):
                writer.recover(self.ctx, request)

    def test_replay_does_not_expose_fact_newly_hidden_by_legacy_guard(self):
        limited = approval()
        limited["run_id"] = "limit"
        limited["plan"]["read"] = ["inputs/sources.md", "product/"]
        workspace.approve(self.ctx, signed_plan(self.ctx, limited))
        original = proposal(self.root)["records"][-2]
        claim = dict(original, id="store-claim", scope="store")
        writer.apply(self.ctx, self.batch("claim", [claim]))
        nav = "product/index.md"
        card = "product/metrics.md"
        canary = "owned-fragment-canary"
        public = dict(kind="evidence", id="public-nav", path=nav, section="## Public sibling")
        writer.apply(self.ctx, self.batch("public-nav", [public], [
            dict(path=nav, purpose="navigation", heading="Public sibling", text="Public navigation")
        ]))
        native_in_group = dict(kind="evidence", id="same-group-fragment", path=nav,
                               section="## Generated finding")
        batch = self.batch("hidden-replay", [relation("guarded-edge", extra=["store-claim"]),
                                             native_in_group], [
            dict(path=nav, purpose="navigation", heading="Generated finding", text=canary)
        ])
        self.assertEqual(writer.apply(self.ctx, batch)["state"], "committed")
        secret = dict(kind="evidence", id="generated-fragment", path=nav,
                      section="## Generated finding")
        public_after = dict(public, id="public-nav-after")
        writer.apply(self.ctx, self.batch("bind-hidden-origin", [secret, public_after]))
        projection = index.projection(self.ctx)
        secret_locator = {k: projection[secret["id"]][k] for k in ("path", "section", "fragment_sha256")}
        public_locator = {k: projection[public["id"]][k] for k in ("path", "section", "fragment_sha256")}
        writer.apply(self.ctx, self.batch("copy-generated-fragment", [], [
            dict(path=card, heading="Copied finding", text=canary)
        ]))
        writer.apply(self.ctx, self.batch("bind-copy", [
            dict(kind="evidence", id="copied-fragment", path=card, section="## Copied finding")
        ]))

        broad = approval() | dict(run_id="broader")
        workspace.approve(self.ctx, signed_plan(self.ctx, broad))
        guard = dict(id="guard", kind="uncertainty", scope="store", condition="Private caveat",
                     evidence=["secret-proof"], alternatives=[], impact="Requires review",
                     missing_proof="Owner confirmation", depends_on=["store-claim"])
        writer.apply(self.ctx, self.batch("guard", [guard]))
        limited["run_id"] = "relimit"
        workspace.approve(self.ctx, signed_plan(self.ctx, limited))
        self.assertTrue({"guarded-edge", "generated-fragment", "same-group-fragment", "copied-fragment"}.isdisjoint(
            visible_ids(self.ctx)))
        self.assertNotIn(canary, json.dumps(index.projection(self.ctx)))
        self.assertNotIn(canary, json.dumps(self.search(self.ctx, canary)))
        self.assertIn("Public navigation", records.read_section(self.ctx, public_locator))
        public_rows = index.projection(self.ctx)
        self.assertIn("Public navigation", public_rows["public-nav-after"]["text"])
        with self.assertRaisesRegex(paths.Invalid, "^denied$"):
            records.read_section(self.ctx, secret_locator)
        with self.assertRaisesRegex(paths.Invalid, "^denied$"):
            paths.read_bytes(self.ctx, card)
        key = {k: batch[k] for k in ("plan_id", "run_id", "group_id")}
        for fn, body in [(writer.apply, batch),
                         (writer.recover, key | dict(action="inspect-conflict"))]:
            with self.assertRaisesRegex(paths.Invalid, "^denied$"):
                fn(self.ctx, body)

    def source(self):
        evidence = index.projection(self.ctx)["e4"]
        return dict(kind="fact", id="source-entry", type="source", scope="store",
                    depends_on=["e4"], previous=None,
                    payload=dict(source_type="bi", owner="Reporting team",
                                 locator={"path": evidence["path"], "section": evidence["section"]},
                                 revision=evidence["fragment_sha256"], observed_at=evidence["read_at"],
                                 evidence="e4", limitations=["Widget settings only."],
                                 priority="high", depth="metadata", destination="product/index.md"))

    def test_source_only_replay_and_recovery_require_destination_grants(self):
        batch = self.batch("source", [self.source()])
        narrowed = self.enterContext(paths.Access(self.root, rights(write=[])))
        self.assertEqual(writer.apply(self.ctx, batch)["state"], "committed")
        with self.assertRaisesRegex(paths.Invalid, "^denied$"):
            writer.apply(narrowed, batch)

        source = self.source() | {"id": "interrupted-source"}
        batch = self.batch("source-interrupted", [source])
        installed = publish.install

        def stop_after_record(ctx, target):
            installed(ctx, target)
            raise Interrupted

        with patch.object(publish, "install", stop_after_record), self.assertRaises(Interrupted):
            writer.apply(self.ctx, batch)
        key = {k: batch[k] for k in ("plan_id", "run_id", "group_id")}
        with self.assertRaisesRegex(paths.Invalid, "^denied$"):
            writer.recover(narrowed, key)
        observed = writer.recover(self.ctx, key | dict(action="inspect-conflict"))
        with self.assertRaisesRegex(paths.Invalid, "^denied$"):
            writer.recover(narrowed, key | dict(
                action="reconcile", observed=observed["observed"],
                accept_current=[row["id"] for row in observed["targets"]],
                confirmation=approval()["confirmation"]))
        self.assertNotIn("interrupted-source", visible_ids(self.ctx))
        self.assertEqual(writer.recover(self.ctx, key)["state"], "committed")

    def test_archive_applies_source_descriptor_without_granting_authority(self):
        row = self.source()
        batch = self.batch("source", [row])

        def invoke(op, body):
            proc = subprocess.run(
                [sys.executable, "-I", str(APP), op, "--root", str(self.root)],
                input=json.dumps({"v": 1, "access": rights()} | body), text=True, capture_output=True,
            )
            self.assertEqual(proc.stderr, "")
            data = json.loads(proc.stdout)
            self.assertEqual(proc.returncode, 0, data)
            self.assertEqual(data["v"], 1)
            return data

        # The first draft check exercises the current source before regenerating
        # the archive, so incrementing the archive alone cannot make the test pass.
        self.assertEqual(records.validate(self.ctx, batch)["ids"], ["source-entry"])
        self.assertEqual(invoke("validate", batch)["data"]["ids"], ["source-entry"])
        self.assertEqual(invoke("apply", batch)["data"]["state"], "committed")
        self.assertEqual(invoke("apply", batch)["status"], "unchanged")
        packet = invoke("assemble", dict(ids=["source-entry"], scope="store",
                                         question="Which source is cataloged?"))["data"]["packet"]
        self.assertEqual(packet["facts"][0]["payload"], row["payload"])
        self.assertEqual([item["id"] for item in packet["evidence"]], ["e4"])
        self.assertEqual(packet["decisions"], [])

    def test_reject_unsupported_out_of_scope_or_invalid_versions(self):
        missing_proof = relation() | {"depends_on": ["widget", "weekly"]}
        foreign = relation() | {"scope": "web"}
        cross_scope = relation(extra=["c4"])
        no_endpoint = relation() | {"depends_on": ["e4", "widget"]}
        bad_endpoint = relation(to="e4")
        bad_period = relation(valid_to="2025-01-01")
        absent = relation(extra=["absent"])
        implicit_previous = relation(previous="previous-not-declared")
        illegal_approval = relation() | {"approval": "confirmed"}
        invalid_type = relation() | {"type": ["relation"]}
        invalid_source_type = self.source()
        invalid_source_type["payload"]["source_type"] = {"name": "bi"}
        wrong_version = self.source()
        wrong_version["payload"]["revision"] = "0" * 64
        wrong_locator = self.source()
        wrong_locator["payload"]["locator"] = {"path": "inputs/owner.md", "lines": [1, 1]}
        unapproved_target = self.source()
        unapproved_target["payload"]["destination"] = "product/other.md"
        for row, reason in [
            (missing_proof, "unsupported_fact"), (foreign, "fact_scope"),
            (cross_scope, "fact_scope"), (no_endpoint, "invalid_fact"),
            (bad_endpoint, "invalid_fact"), (bad_period, "invalid_fact"),
            (absent, "^denied$"), (implicit_previous, "invalid_fact"),
            (illegal_approval, "invalid_fact"), (invalid_type, "invalid_fact"),
            (invalid_source_type, "invalid_fact"), (wrong_version, "invalid_fact"),
            (wrong_locator, "invalid_fact"), (unapproved_target, "^denied$")
        ]:
            with self.subTest(reason=reason, row=row):
                before = workspace.revision(self.ctx)
                with self.assertRaisesRegex(paths.Invalid, reason):
                    writer.apply(self.ctx, self.batch("invalid", [row]))
                self.assertEqual(before, workspace.revision(self.ctx))

    def test_decision_backed_fact_inherits_approved_purpose_in_packet(self):
        old = proposal(self.root)
        options = [dict(row, id=row["id"] + "-store", scope="store") for row in old["records"][-2:]]
        question = dict(old["questions"][0], id="store-question", scope="store",
                        options=[row["id"] for row in options])
        writer.apply(self.ctx, self.batch("scoped-question", options) | {"questions": [question]})
        owner_decision = decisions.resolve(self.ctx, {
            "run_id": "facts", "group_id": "rule", "question_id": "store-question",
            "choice": "c4-store", "scope": "store", "applies_to": "monthly board",
            "rule": {"id": "owner-rule", "subject": "weekly", "relation": "tracks", "value": "widget"},
            "rule_evidence": [], "confirmation": approval()["confirmation"],
        } | self.version())
        writer.apply(self.ctx, self.batch("standalone-object", [
            dict(kind="object", id="isolated", type="widget", name="Isolated widget", aliases=[])
        ]))
        row = relation(**{"from": "isolated"}) | {
            "depends_on": ["isolated", "weekly", owner_decision["decision_id"]]
        }
        self.assertEqual(writer.apply(self.ctx, self.batch("decision-edge", [row]))["state"], "committed")
        other = self.packet(self.ctx, "isolated", applies_to="other purpose")["packet"]
        self.assertNotIn("facts", other)
        self.assertNotIn("purposes", other)
        self.assertEqual(other["claims"], [])
        self.assertEqual(other["evidence"], [])
        scoped = self.packet(self.ctx, "isolated", purpose_id=owner_decision["purpose_id"])["packet"]
        self.assertEqual([fact["id"] for fact in scoped["facts"]], ["edge1"])
        self.assertEqual([item["id"] for item in scoped["decisions"]], [owner_decision["decision_id"]])

    def test_immutable_successors_and_semantic_cycles(self):
        first = relation("step")
        reverse = relation("back", **{"from": "weekly", "to": "widget"})
        writer.apply(self.ctx, self.batch("initial", [first, reverse]))
        self.assertEqual({"step", "back"}, {r["id"] for r in self.packet(self.ctx)["packet"]["facts"]})
        for repeated in (first, relation("step", predicate="replaced")):
            before = workspace.revision(self.ctx)
            with self.assertRaisesRegex(paths.Conflict, "id_conflict"):
                writer.apply(self.ctx, self.batch("overwrite", [repeated]))
            self.assertEqual(workspace.revision(self.ctx), before)
        writer.apply(self.ctx, self.batch("next", [relation("v2", "step", ["step"])]))
        with self.assertRaisesRegex(paths.Conflict, "changed_fact"):
            writer.apply(self.ctx, self.batch("fork", [relation("fork", "step", ["step"])]))
        cycle = [relation("x", "y", ["y"]), relation("y", "x", ["x"])]
        with self.assertRaisesRegex(paths.Conflict, "changed_fact"):
            writer.apply(self.ctx, self.batch("cycle", cycle))
