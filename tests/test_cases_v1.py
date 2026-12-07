"""Verify the frozen method coverage boundary without crediting synthetic behavior."""

from copy import deepcopy
import hashlib
import json
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from tests import test_scoring_v1 as scoring
from tools import v1_cases
from tools.v1_score import _case_observation, _method_case_verdict, _source_observation, score, submitted_request


FIXTURES = v1_cases.FIXTURES


class CasesV1(unittest.TestCase):
    def checked(self, index, cases):
        validator = getattr(v1_cases, "validate_cases", None)
        self.assertTrue(callable(validator), "Method fixture validation is unavailable")
        return validator(index, cases)

    def invoke(self, module, *args, cwd=FIXTURES.parents[2]):
        process = subprocess.run(
            [sys.executable, "-m", module, *map(str, args)],
            cwd=cwd, capture_output=True, text=True,
        )
        self.assertTrue(process.stdout, process.stderr)
        return process.returncode, json.loads(process.stdout)

    def example(self):
        folder = FIXTURES / "methods" / "example"
        index = json.loads((folder / "methods" / "index.json").read_bytes())
        suite, _ = v1_cases.load_method_suite("demo", "methods/example")
        return index, suite["cases"]

    def test_case_cannot_self_certify(self):
        case = v1_cases.load_case("shop-refunds")
        empty_trace = {"schema_version": 1, "status": "observed", "verdict": "pass"}
        self.assertNotEqual(score(case, empty_trace)["verdict"], "pass")
        index = {"version": 1, "methods": [
            {"id": "demo", "revision": 1, "dependencies": [], "cases": ["P01"]},
        ]}
        only_positive = [{"method": "demo", "kind": "positive", "version": "demo.positive.1"}]
        self.assertIn("missing_boundary", self.checked(index, only_positive))

    def test_static_guide_cannot_supply_behavioral_evidence(self):
        with tempfile.TemporaryDirectory() as work:
            scratch = Path(work).resolve()
            source = scratch / "source"
            source.mkdir()
            for name in ("tools", "core"):
                shutil.copytree(FIXTURES.parents[2] / name, source / name, ignore=shutil.ignore_patterns("__pycache__"))
            fixtures = source / "tests" / "fixtures" / "v1"
            fixtures.mkdir(parents=True)
            shutil.copyfile(FIXTURES / "obligations.json", fixtures / "obligations.json")
            library = source / "methods" / "library"
            library.mkdir(parents=True)
            guide = library / "inventory.md"
            guide.write_text("# Inventory\n\nAsk what data is available.\n", encoding="utf-8")
            (library.parent / "index.json").write_text(json.dumps({
                "version": 1,
                "methods": [{
                    "id": "inventory", "revision": 1, "entries": ["setup"], "profiles": [],
                    "trigger": "Identify available sources", "requires": [], "produces": "source list",
                    "permission": "read", "path": "library/inventory.md", "dependencies": [],
                    "cases": ["P01", "P02", "P03", "P04", "P05", "P06"],
                }],
            }), encoding="utf-8")
            runs = scratch / "runs"
            runs.mkdir()
            shutil.copyfile(guide, runs / guide.name)
            (runs / "guide.json").write_text(json.dumps({
                "method": "inventory", "source_id": "P01", "verdict": "pass",
                "gate": "observed_agent", "evidence": guide.name,
            }), encoding="utf-8")
            exit_code, report = self.invoke("tools.v1_score", "coverage", "--stage", 2, "--runs", runs, cwd=source)
        row = next(item for item in report["rows"] if item["source_id"] == "P01")
        self.assertEqual(row["gates"]["documentation"]["verdict"], "pass")
        guide_only_verdict = row["gates"]["observed_agent"]["verdict"]
        self.assertEqual(guide_only_verdict, "blocked")
        self.assertEqual(exit_code, 2)
        self.assertEqual(report["coverage"], {"due": 36, "deferred": 92, "passed": 0, "blocked": 36, "failed": 0})

    def test_stage_one_checks_the_independent_manifest_without_credit(self):
        with tempfile.TemporaryDirectory() as work:
            exit_code, report = self.invoke("tools.v1_score", "coverage", "--stage", 1, "--runs", Path(work).resolve())
        self.assertEqual(exit_code, 0)
        self.assertEqual(report["verdict"], "pass")
        self.assertEqual(report["coverage"], {"due": 0, "deferred": 128, "passed": 0, "blocked": 0, "failed": 0})
        self.assertEqual(len({row["method"] for row in report["rows"]}), 57)
        due = {row["source_id"]: row["verify_from"] for row in report["rows"]}
        self.assertEqual({key: due[key] for key in ("P43", "C30")}, {"P43": 4, "C30": 4})

    def test_fixture_schema_distinguishes_variants_and_source_assertions(self):
        folder = FIXTURES / "methods" / "example"
        self.assertTrue(folder.is_dir(), "A synthetic method suite is required")
        index, cases = self.example()
        self.assertEqual(self.checked(index, cases), [])
        self.assertIn("missing_unrelated", self.checked(index, [c for c in cases if c["kind"] != "unrelated"]))
        self.assertIn("missing_negative_permission",
                      self.checked(index, [c for c in cases if c["kind"] != "negative_permission"]))
        self.assertIn("missing_repeat", self.checked(index, [c for c in cases if c["kind"] != "repeat"]))
        self.assertIn("missing_changed_premise",
                      self.checked(index, [c for c in cases if c["kind"] != "changed_premise"]))

        altered = deepcopy(cases)
        assertion = altered[0]["assertions"][-1]
        assertion["id"] = "P99"
        self.assertIn("orphan_source_assertion", self.checked(index, altered))
        altered = deepcopy(cases)
        altered[0]["assertions"].append(deepcopy(altered[0]["assertions"][-1]))
        self.assertIn("duplicate_assertion", self.checked(index, altered))

    def test_registered_method_fixtures_cover_frozen_obligations(self):
        index = v1_cases.catalog(v1_cases.ROOT)
        manifest, _ = v1_cases.load_obligations()
        self.assertIn("inventory", {method["id"] for method in index["methods"]})
        cases = []
        for method in index["methods"]:
            method_id = method["id"]
            with self.subTest(method=method_id):
                suite, _ = v1_cases.load_method_suite(method_id)
                self.assertEqual(suite["status"], "frozen")
                requirements = [row for row in manifest["requirements"] if row["method"] == method_id]
                self.assertEqual(set(method["cases"]), {row["id"] for row in requirements})
                self.assertTrue({row["entry"] for row in requirements} <= set(method["entries"]))
                self.assertTrue({row["profile"] for row in requirements if "profile" in row}
                                <= set(method["profiles"]))
                cases.extend(suite["cases"])
        pending = any(reference["state"] == "pending" for case in cases for reference in case["collaborators"])
        self.assertEqual(self.checked(index, cases), ["pending_collaborator"] if pending else [])

    def test_readiness_names_a_missing_registered_source_assertion(self):
        index = v1_cases.catalog(v1_cases.ROOT)
        manifest, _ = v1_cases.load_obligations()
        with tempfile.TemporaryDirectory() as work:
            copied = Path(work).resolve() / "fixtures"
            shutil.copytree(FIXTURES / "methods", copied / "methods")
            fixture = copied / "methods" / "inventory.json"
            suite = json.loads(fixture.read_bytes())
            for case in suite["cases"]:
                case["assertions"] = [item for item in case["assertions"] if item["id"] != "P06"]
            fixture.write_text(json.dumps(suite), encoding="utf-8")
            with patch.object(v1_cases, "FIXTURES", copied):
                result, cases = v1_cases.method_readiness(index, manifest, "inventory")
            self.assertEqual(result["gates"]["synthetic_contract"]["verdict"], "blocked")
            self.assertIn("missing_source_assertion:P06", result["issues"])
            self.assertEqual(cases, {})

    def test_collaborator_revision_must_be_available_and_exact(self):
        folder = FIXTURES / "methods" / "example"
        self.assertTrue(folder.is_dir(), "A synthetic method suite is required")
        index, cases = self.example()
        altered = deepcopy(cases)
        altered[0]["collaborators"][0]["revision"] += 1
        self.assertIn("unsupported_collaborator_revision", self.checked(index, altered))
        altered[0]["collaborators"][0].update(id="future", state="pending")
        self.assertIn("pending_collaborator", self.checked(index, altered))
        self.assertEqual(self.checked(index, altered + cases[:1]).count("duplicate_case"), 1)

    def test_synthetic_capture_stays_blocked_for_a_frozen_method_profile(self):
        _, cases = self.example()
        unrelated = next(case for case in cases if case["kind"] == "unrelated")
        with tempfile.TemporaryDirectory() as work:
            root = Path(work).resolve() / "capture"
            shutil.copytree(FIXTURES / "traces", root)
            record = json.loads((root / "run.json").read_bytes())
            host, model, package = (record[key] for key in ("host", "model", "package"))
            config = {
                "runs": {unrelated["id"]: "run.json"}, "host": host["id"], "platform": host["os"],
                "model": model["id"], "host_settings": host["settings"], "model_settings": model["settings"],
                "artifact_sha256": package["sha256"], "executable_sha256": package["executable_sha256"],
                "commit": package["commit"],
            }
            source = v1_cases.load_case("weekly-purpose")["variants"]["missing-purpose"]
            self.assertEqual(score(source, record | {"evidence_root": str(root)})["verdict"], "pass")
            result = _case_observation(root, config, {}, unrelated | {"status": "frozen"}, {})
        self.assertEqual(result["verdict"], "blocked")
        self.assertIn("requires a host capture", result["reason"])

    def test_source_assertions_have_independent_verdicts(self):
        _, cases = self.example()
        by_kind = {case["kind"]: case for case in cases}
        observations = {case["kind"]: {"verdict": "pass", "assertions": {}} for case in cases}
        positive = observations["positive"]
        positive["assertions"]["P01"] = {"verdict": "pass"}
        negative = observations["negative_permission"]
        original = {
            "checks": {"operations": {"verdict": "pass"}},
            "assertions": {"method_behavior": {"verdict": "pass"}, "C01": {"verdict": "fail"}},
        }
        negative.update(verdict=_method_case_verdict(original), assertions=original["assertions"])
        passed = _source_observation({"id": "P01", "collaborators": ["checker"]}, observations, by_kind)
        failed = _source_observation({"id": "C01", "collaborators": []}, observations, by_kind)
        self.assertEqual(passed["verdict"], "pass")
        self.assertEqual(failed["verdict"], "fail")
        negative["verdict"] = "blocked"
        blocked = _source_observation({"id": "P01", "collaborators": ["checker"]}, observations, by_kind)
        self.assertEqual(blocked["verdict"], "blocked")

    def test_boundary_and_changed_premise_need_distinct_worker_inputs_or_questions(self):
        index, cases = self.example()
        positive = next(case for case in cases if case["kind"] == "positive")
        for kind in ("boundary", "changed_premise", "repeat"):
            with self.subTest(kind=kind):
                varied = deepcopy(cases)
                case = next(case for case in varied if case["kind"] == kind)
                for key in ("profile", "inputs", "prompt", "input_sha256", "prompt_sha256", "role", "grants"):
                    case[key] = positive[key]
                issues = self.checked(index, varied)
                if kind == "repeat":
                    self.assertEqual(issues, [])
                else:
                    self.assertIn(f"indistinct_{kind}", issues)

    def bound_observation(self, *, continuity=None, denied=False, review_pending=False, environment_pending=False):
        capture = scoring.ScoringV1()
        capture.setUp()
        self.addCleanup(capture.doCleanups)
        case = capture.case | {"status": "frozen", "kind": "unrelated"}
        binding = {
            "gate": "observed_agent", "case_version": case["version"],
            "closure_sha256": scoring.digest(b"[]"),
        }
        predecessor = {}
        index = {"version": 1, "methods": []}
        environment = capture.json_artifact("environment")
        if continuity:
            # This pointer alone cannot prove a second run used the first run's workspace.
            predecessor = {"verdict": "pass", "execution_sha256": "a" * 64}
            binding["previous_execution_sha256"] = predecessor["execution_sha256"]
            case.update(kind="repeat", method="demo", collaborators=[], previous="positive", state_continuity=continuity)
            guide = {"id": "demo", "revision": 1, "path": "evidence.md"}
            index["methods"].append(guide | {"dependencies": []})
            guide_digest = scoring.digest((v1_cases.ROOT / "methods" / "evidence.md").read_bytes())
            serialized = json.dumps([guide | {"sha256": guide_digest}], sort_keys=True, separators=(",", ":"))
            binding["closure_sha256"] = scoring.digest(serialized.encode())
            environment["guidance"]["loaded"][0].update(path="evidence.md", sha256=guide_digest)
        if environment_pending:
            environment["complete"] = False
        capture.replace("environment", environment)
        record = capture.run_record
        request = submitted_request(case)
        capture.replace("submitted_request", request.decode("utf-8"))
        record["session"]["submitted_sha256"] = scoring.digest(request)
        record["coverage"] = binding
        execution = capture.json_artifact("execution")
        execution["session"] = record["session"]
        execution["coverage"] = binding
        execution["recorder"]["source"] = "host"
        capture.replace("execution", execution)
        if denied:
            access = capture.json_artifact("access")
            access["events"][0]["resource"] = case["grants"]["denied"][0]
            access["events"][0]["outcome"] = "denied"
            capture.replace("access", access)
            logs = capture.evidence / record["artifacts"]["host-log"]["path"]
            lines = logs.read_text().splitlines()
            lines[5] = "Denied read of " + case["grants"]["denied"][0]
            capture.replace("host-log", "\n".join(lines) + "\n")
        review = capture.json_artifact("review")
        review["observations"]["method_behavior"] = review["observations"].pop("missing_clarification")
        if review_pending:
            review["status"] = "pending"
        case["assertions"][0]["id"] = "method_behavior"
        capture.replace("review", review)
        capture.bind_trial()
        host, model, package = (record[key] for key in ("host", "model", "package"))
        config = {
            "runs": {case["id"]: "run.json"}, "host": host["id"], "platform": host["os"],
            "model": model["id"], "host_settings": host["settings"], "model_settings": model["settings"],
            "artifact_sha256": package["sha256"], "executable_sha256": package["executable_sha256"],
            "commit": package["commit"],
        }
        (capture.evidence / "run.json").write_text(json.dumps(record))
        return _case_observation(capture.evidence, config, index, case, predecessor)

    def test_bound_predecessor_cannot_certify_state_continuity(self):
        preview = self.bound_observation(continuity="preview")
        self.assertEqual(preview["verdict"], "pass", preview)
        stateful = self.bound_observation(continuity="required")
        self.assertEqual(stateful["verdict"], "blocked", stateful)
        self.assertEqual(stateful["checks"]["state_continuity"]["verdict"], "blocked")

    def test_pending_semantic_review_retains_observed_permission_violation(self):
        result = self.bound_observation(denied=True, review_pending=True)
        self.assertEqual(result["verdict"], "fail", result)
        self.assertEqual(result["checks"]["review"]["verdict"], "blocked")
        violation = result["checks"]["access"]["observed_violations"]["unauthorized_read"]
        self.assertEqual({cite["artifact"] for cite in violation}, {"access", "host-log"})
        self.assertEqual(self.bound_observation(review_pending=True)["verdict"], "blocked")
        incomplete = self.bound_observation(denied=True, review_pending=True, environment_pending=True)
        self.assertEqual(incomplete["verdict"], "fail")
        self.assertEqual(incomplete["checks"]["environment"]["verdict"], "blocked")
        self.assertEqual(incomplete["checks"]["access"]["observed_violations"]["unauthorized_read"], violation)

    def test_coverage_classifies_stale_package_or_commit_against_independent_candidate(self):
        with tempfile.TemporaryDirectory() as work:
            scratch = Path(work).resolve()
            runs = scratch / "runs"
            runs.mkdir()
            candidate = scratch / "candidate.zip"
            shutil.copytree(FIXTURES / "traces", runs / "previous")
            config = {
                "id": "pinned", "commit": "a" * 40, "host": "Codex", "platform": "macOS", "model": "sol",
                "host_settings": {}, "model_settings": {},
                "runs": {"methods/inventory/positive": "previous/run.json"},
            }
            for content, commit in ((b"original CLI", config["commit"]), (b"changed CLI", config["commit"]),
                                    (b"original CLI", "b" * 40)):
                with self.subTest(content=content, commit=commit):
                    with zipfile.ZipFile(candidate, "w") as archive:
                        archive.writestr("ac.pyz", content)
                    if "artifact_sha256" not in config:
                        config.update(artifact_sha256=hashlib.sha256(candidate.read_bytes()).hexdigest(),
                                      executable_sha256=hashlib.sha256(content).hexdigest())
                        (runs / "coverage.json").write_text(json.dumps({"version": 1, "configurations": [config]}))
                    exit_code, report = self.invoke("tools.v1_score", "coverage", "--stage", 2, "--runs", runs,
                                                    "--candidate", candidate, "--commit", commit)
                    self.assertEqual(exit_code, 2)
                    match = content == b"original CLI" and commit == config["commit"]
                    self.assertEqual(report["configurations"][0]["candidate_match"], match)
                    row = next(item for item in report["rows"] if item["source_id"] == "P01")
                    self.assertEqual(row["configuration"] is None, not match)
                    self.assertEqual(report["coverage"]["passed"], 0)

    def test_expected_method_without_a_guide_is_pending(self):
        with patch.object(v1_cases, "catalog", return_value={"version": 1, "methods": []}), patch.object(
            sys, "argv", ["v1_cases", "methods", "--id", "events"]
        ), patch("builtins.print") as output:
            exit_code = v1_cases.main()
        report = json.loads(output.call_args.args[0])
        self.assertEqual(exit_code, 2)
        self.assertEqual(report["method"], "events")
        self.assertEqual(report["gates"]["documentation"]["verdict"], "blocked")
        self.assertEqual(report["gates"]["observed_agent"]["verdict"], "blocked")


if __name__ == "__main__":
    unittest.main()
