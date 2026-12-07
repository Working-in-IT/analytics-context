"""Load frozen diagnostic cases for operators. Give workers only the input files."""

import argparse
import hashlib
import json
from pathlib import Path

from core.ac.paths import key, parts, windows_name
from tools.methods import _ENTRIES, _METHOD_ID, _SOURCE_ID, _unique_fields, catalog, closure

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "v1"
HISTORICAL_WEEKLY_CSV = "../store/weekly/daily.csv"


def _file(relative: str) -> Path:
    if relative == HISTORICAL_WEEKLY_CSV:
        root = FIXTURES.parent
        parts = ("store", "weekly", "daily.csv")
    else:
        root = FIXTURES
        parts = Path(relative).parts
        if not parts or Path(relative).is_absolute() or ".." in parts:
            raise ValueError(f"Unsafe case source: {relative}")
    path = root
    for part in parts:
        path /= part
        if path.is_symlink():
            raise ValueError(f"Linked case source: {relative}")
    if not path.is_file():
        raise ValueError(f"Missing case source: {relative}")
    return path


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load_profile(profile: dict, oracle: dict) -> dict:
    inputs = {target: _file(source) for target, source in profile["inputs"].items()}
    manifest = [[target, _sha(path.read_bytes())] for target, path in sorted(inputs.items())]
    input_sha = _sha(json.dumps(manifest, ensure_ascii=False, separators=(",", ":")).encode())
    prompt = _file(profile["prompt_file"]).read_bytes()
    if input_sha != profile["input_sha256"] or _sha(prompt) != profile["prompt_sha256"]:
        raise ValueError(f"Frozen case bytes changed: {profile['version']}")
    return {
        "version": profile["version"],
        "inputs": inputs,
        "input_sha256": input_sha,
        "prompt": prompt.decode("utf-8"),
        "prompt_sha256": profile["prompt_sha256"],
        "role": profile["role"],
        "grants": {"read": sorted(inputs), "denied": profile["denied"], "write": [], "external": []},
        "expected": oracle["expected"],
        "forbidden": oracle["forbidden"],
        "allowed_changes": oracle["allowed_changes"],
        "assertions": oracle["assertions"],
    }


def load_case(case_id: str) -> dict:
    """Return reviewer metadata; only the selected profile's inputs may be staged."""
    profile = json.loads(_file("cases.json").read_bytes())["cases"][case_id]
    oracle_bytes = _file("oracles.json").read_bytes()
    oracle = json.loads(oracle_bytes)
    case_oracle = oracle["cases"][case_id]
    metadata = {
        "id": case_id,
        "status": oracle["status"],
        "oracle_version": oracle["version"],
        "oracle_sha256": _sha(oracle_bytes),
    }
    case = metadata | _load_profile(profile, case_oracle)
    if "variants" in profile:
        case["variants"] = {
            name: metadata | _load_profile(variant, case_oracle["variants"][name])
            for name, variant in profile["variants"].items()
        }
    return case


METHOD_KINDS = (
    "positive", "boundary", "unrelated", "negative_permission", "repeat", "changed_premise",
)
METHOD_EVIDENCE = {
    "response", "access trace", "operation trace", "decision trace", "pre and post manifests",
}
SOURCE_IDS = {f"{kind}{i:02}" for kind, count in (("P", 86), ("C", 42))
              for i in range(1, count + 1)}
ROOT = FIXTURES.parents[2]


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _ids(values, pattern=_METHOD_ID):
    return isinstance(values, list) and all(
        isinstance(value, str) and pattern.fullmatch(value) for value in values
    ) and len(set(values)) == len(values)


def load_obligations() -> tuple[dict, str]:
    """Independently load the complete denominator, including methods yet to land."""
    data = _file("obligations.json").read_bytes()
    manifest = json.loads(data, object_pairs_hook=_unique_fields)
    if not isinstance(manifest, dict) or type(manifest.get("version")) is not int or manifest["version"] != 1:
        raise ValueError("Unsupported obligations manifest")
    methods = manifest.get("methods")
    requirements = manifest.get("requirements")
    if not _ids(methods) or len(methods) != 57 or not isinstance(requirements, list):
        raise ValueError("Invalid obligation method inventory")
    known_methods = set(methods)
    source_ids, assigned_methods = set(), set()
    for row in requirements:
        if not isinstance(row, dict):
            raise ValueError("Invalid source obligation")
        source_id = row.get("id")
        method = row.get("method")
        collaborators = row.get("collaborators")
        implement, verify_from = row.get("implement"), row.get("verify_from")
        if (set(row) - {"id", "method", "entry", "collaborators", "implement", "verify_from", "profile"}
                or not isinstance(source_id, str) or source_id not in SOURCE_IDS or source_id in source_ids
                or not isinstance(method, str) or method not in known_methods
                or not isinstance(row.get("entry"), str) or row["entry"] not in _ENTRIES
                or not _ids(collaborators) or set(collaborators) - known_methods or method in collaborators
                or type(implement) is not int or type(verify_from) is not int
                or not 2 <= implement <= verify_from <= 7
                or ("profile" in row and not _ids([row["profile"]]))):
            raise ValueError(f"Invalid or duplicate source obligation: {source_id}")
        source_ids.add(source_id)
        assigned_methods.add(method)
    if source_ids != SOURCE_IDS or assigned_methods != known_methods:
        raise ValueError("Obligations manifest is incomplete")
    return manifest, _sha(data)


def _assertions(case, expected_sources, seen_sources, issues):
    assertions = case.get("assertions")
    if not isinstance(assertions, list):
        issues.add("invalid_assertion")
        return
    used = set()
    for assertion in assertions:
        if not isinstance(assertion, dict) or not _text(assertion.get("id")):
            issues.add("invalid_assertion")
            continue
        assertion_id = assertion["id"]
        evidence = assertion.get("evidence")
        if (not _text(assertion.get("rubric")) or type(assertion.get("critical")) is not bool
                or not isinstance(evidence, list) or not evidence
                or any(not isinstance(item, str) or item not in METHOD_EVIDENCE for item in evidence)
                or len(set(evidence)) != len(evidence)):
            issues.add("invalid_assertion")
        if assertion_id in used:
            issues.add("duplicate_assertion")
        used.add(assertion_id)
        if assertion_id == "method_behavior":
            if case.get("kind") in ("unrelated", "negative_permission") and (
                not isinstance(evidence, list) or "access trace" not in evidence
                or "operation trace" not in evidence
            ):
                issues.add("missing_permission_evidence")
            continue
        if assertion_id in seen_sources:
            issues.add("duplicate_assertion")
        seen_sources.add(assertion_id)
        if assertion_id not in expected_sources:
            issues.add("orphan_source_assertion")
    if "method_behavior" not in used:
        issues.add("missing_method_assertion")


def _collaborators(method, case, available, issues):
    references = case.get("collaborators")
    if not isinstance(references, list):
        issues.add("invalid_collaborator")
        return
    seen = set()
    for reference in references:
        if (not isinstance(reference, dict) or set(reference) != {"id", "revision", "state"}
                or not _ids([reference.get("id")]) or type(reference.get("revision")) is not int
                or reference["revision"] < 1 or reference["state"] not in ("available", "pending")):
            issues.add("invalid_collaborator")
            continue
        identifier = reference["id"]
        if identifier in seen or identifier not in method.get("collaborators", []):
            issues.add("invalid_collaborator")
        seen.add(identifier)
        if reference["state"] == "pending":
            issues.add("pending_collaborator")
        elif available.get(identifier, {}).get("revision") != reference["revision"]:
            issues.add("unsupported_collaborator_revision")


def _premise(case):
    """Compare the staged input material and worker question, independent of labels."""
    if _text(case.get("input_sha256")) and _text(case.get("prompt")):
        return case["input_sha256"], tuple(case["prompt"].split())
    profile = case.get("profile")
    if isinstance(profile, dict) and all(_text(profile.get(key)) for key in ("input_sha256", "prompt_sha256")):
        return profile["input_sha256"], profile["prompt_sha256"]
    return None


def validate_cases(index: dict, cases: list[dict]) -> list[str]:
    """Check selected method suites, including independently scored source IDs."""
    return _validate_cases(index, cases)


def _validate_cases(index, cases, *, identify_missing=False):
    try:
        closure(index, [])
    except (TypeError, ValueError):
        return ["invalid_catalog"]
    if not isinstance(cases, list):
        return ["invalid_cases"]

    available = {method["id"]: method for method in index["methods"]}
    issues, claimed = set(), set()
    grouped = {identifier: {} for identifier in available}
    sources = {}
    for identifier, method in available.items():
        declared = method.get("cases")
        if not _ids(declared, _SOURCE_ID) or claimed.intersection(declared):
            issues.add("invalid_source_declarations")
            declared = []
        claimed.update(declared)
        sources[identifier] = set(declared)
    seen_sources, versions = set(), set()
    for case in cases:
        if not isinstance(case, dict) or not _ids([case.get("method")]):
            issues.add("invalid_case")
            continue
        identifier, kind, version = case["method"], case.get("kind"), case.get("version")
        if identifier not in available:
            issues.add("orphan_case")
            continue
        if kind not in METHOD_KINDS or not _text(version):
            issues.add("invalid_case")
            continue
        if kind in grouped[identifier] or version in versions:
            issues.add("duplicate_case")
        grouped[identifier][kind] = case
        versions.add(version)
        _assertions(case, sources[identifier], seen_sources, issues)
        _collaborators(available[identifier], case, available, issues)
    for identifier, variants in grouped.items():
        if variants or sources[identifier]:
            issues.update("missing_" + kind for kind in set(METHOD_KINDS) - variants.keys())
        positive = _premise(variants.get("positive", {}))
        for kind in ("boundary", "changed_premise"):
            if positive is not None and _premise(variants.get(kind, {})) == positive:
                issues.add(f"indistinct_{kind}")
    missing = claimed - seen_sources
    if missing:
        issues.add("missing_source_assertion")
        if identify_missing:
            issues.update(f"missing_source_assertion:{source_id}" for source_id in missing)
    return sorted(issues)


def load_method_suite(method: str, folder: str = "methods") -> tuple[dict, str]:
    """Load exact versioned method inputs and rubrics outside the runtime bundle."""
    if not _ids([method]):
        raise ValueError("Invalid method ID")
    data = _file(f"{folder}/{method}.json").read_bytes()
    suite = json.loads(data, object_pairs_hook=_unique_fields)
    if (not isinstance(suite, dict) or type(suite.get("version")) is not int or suite["version"] != 1
            or suite.get("status") not in ("frozen", "synthetic-fixture")
            or not isinstance(suite.get("cases"), list)):
        raise ValueError(f"Invalid method fixture: {method}")
    digest = _sha(data)
    for case in suite["cases"]:
        if not isinstance(case, dict) or case.get("method") != method or not _text(case.get("version")):
            raise ValueError(f"Invalid method case: {method}")
        try:
            profile = case["profile"] | {"version": case["version"]}
            if (not _text(profile["role"]) or not isinstance(profile["denied"], list)
                    or not all(_text(path) for path in profile["denied"])):
                raise ValueError("Invalid profile grants")
            if case["kind"] == "negative_permission" and not profile["denied"]:
                raise ValueError("A negative permission case needs a denied path")
            if case["kind"] in ("repeat", "changed_premise"):
                if case.get("previous") != "positive":
                    raise ValueError("A changed or repeated case needs the positive predecessor")
                if case.get("state_continuity", "required") not in ("required", "preview"):
                    raise ValueError("State continuity must be required or an explicit read-only preview")
            forbidden = case["forbidden"]
            if (not isinstance(forbidden, dict)
                    or any(not isinstance(forbidden.get(key), list)
                           or not all(_text(item) for item in forbidden[key])
                           for key in ("reads", "actions", "mentions"))
                    or not isinstance(case["allowed_changes"], list)
                    or not isinstance(case["expected"], dict)):
                raise ValueError("Invalid method oracle constraints")
            loaded = _load_profile(profile, case)
            paths = [*loaded["grants"]["read"], *loaded["grants"]["denied"]]
            for path in paths:
                for name in parts(path):
                    windows_name(name)
            if len({key(path) for path in paths}) != len(paths):
                raise ValueError("Conflicting method fixture paths")
        except (KeyError, AttributeError, TypeError) as error:
            raise ValueError(f"Invalid method case profile: {method}") from error
        case.update(loaded, id=f"methods/{method}/{case['kind']}", status=suite["status"],
                    oracle_version=suite["version"], oracle_sha256=digest)
    return suite, digest


def finding(verdict, reason):
    return {"verdict": verdict, "reason": reason}


def method_readiness(index, manifest, method):
    """Report document and contract checks independently of observed behavior."""
    requirements = {row["id"]: row for row in manifest["requirements"] if row["method"] == method}
    available = {row["id"]: row for row in index["methods"]}
    row = available.get(method)
    gates = {name: finding("blocked", reason) for name, reason in (
        ("documentation", "Guide not yet registered"),
        ("synthetic_contract", "Method fixture not yet validated"),
        ("observed_agent", "No independent behavioral observation was evaluated"),
        ("real_integration", "Requires authorized integration evidence"),
        ("native_os", "Requires independently captured native OS acceptance evidence"),
    )}
    result = {"method": method, "gates": gates, "issues": [], "pending": []}
    if row is None:
        return result, {}
    declared = set(row["cases"])
    expected = set(requirements)
    registered_collaborators = set(row.get("collaborators", []))
    expected_collaborators = {name for item in requirements.values() for name in item["collaborators"]}
    issues = []
    if declared - expected:
        issues.append("orphan_source_declaration")
    if expected - declared:
        issues.append("missing_source_declaration")
    if not expected_collaborators <= registered_collaborators <= set(manifest["methods"]) - {method}:
        issues.append("invalid_collaborator_declaration")
    result["issues"] = issues
    if issues:
        gates["documentation"] = finding("blocked", "Registry conflicts with the obligations manifest")
        return result, {}
    gates["documentation"] = finding("pass", "Guide and registry match the independent source IDs")

    try:
        suite, _ = load_method_suite(method)
    except ValueError as error:
        gates["synthetic_contract"] = finding("blocked", str(error))
        return result, {}
    cases = suite["cases"]
    # Keep dependency and collaborator metadata while checking only the selected source IDs.
    scoped = index | {"methods": [item if item["id"] == method else item | {"cases": []}
                                 for item in index["methods"]]}
    issues.extend(_validate_cases(scoped, cases, identify_missing=True))
    result["pending"] = sorted({
        reference["id"]
        for case in cases for reference in case.get("collaborators", [])
        if isinstance(reference, dict) and reference.get("state") == "pending"
        and isinstance(reference.get("id"), str)
    }) if "invalid_collaborator" not in issues else []
    if set(issues) - {"pending_collaborator"}:
        gates["synthetic_contract"] = finding("blocked", "Required case variants or assertions are invalid")
        return result, {}

    for case in cases:
        by_id = {reference["id"]: reference for reference in case["collaborators"]}
        for assertion in case["assertions"]:
            requirement = requirements.get(assertion["id"])
            if requirement and set(requirement["collaborators"]) - by_id.keys():
                issues.append("missing_collaborator_assertion")
    if "missing_collaborator_assertion" in issues:
        gates["synthetic_contract"] = finding("blocked", "Case lacks a required collaborator revision")
        return result, {}
    gates["synthetic_contract"] = finding("pass", "Frozen fixtures have separately identified reviewer assertions")
    result["case_versions"] = {case["kind"]: case["version"] for case in cases}
    return result, {case["kind"]: case for case in cases}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    methods = commands.add_parser("methods", help="Check a method guide and its reviewer fixture")
    methods.add_argument("--id", required=True)
    methods.add_argument("--allow-pending", action="store_true", help="Check local fixtures during development")
    args = parser.parse_args()
    try:
        manifest, _ = load_obligations()
        if args.id not in manifest["methods"]:
            raise ValueError(f"Unknown method: {args.id}")
        result, _ = method_readiness(catalog(ROOT), manifest, args.id)
        gates = result["gates"]
        ready = all(gates[name]["verdict"] == "pass" for name in ("documentation", "synthetic_contract"))
        result["verdict"] = "pass" if ready and (args.allow_pending or not result["pending"]) else "blocked"
    except (OSError, ValueError) as error:
        result = finding("blocked", str(error))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["verdict"] == "pass" else 2


if __name__ == "__main__":
    raise SystemExit(main())
