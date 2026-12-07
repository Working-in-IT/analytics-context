"""Exercise the setup proposal, approval and write boundary on synthetic roots."""
import json
import unittest
from unittest.mock import patch

from ac import paths, workspace
from tests.support import rights
from tests.test_migration_v1 import APP, MigrationFixture, changed_paths, manifest, signed_request


class SetupV1(MigrationFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.root = self.lab / "synthetic setup"
        self.root.mkdir()
        self.marker = self.root / paths.STATE / "workspace.json"
        self.target = "product/metrics.md"
        self.readme = "inputs/guide.md"
        self.future = "inputs/nested/future.md"
        self.plan = self.request["plan"] | {
            "read": [self.readme, self.target], "write": [self.target],
            "mapping": {"metric": self.target},
        }
        self.source_map = [
            {"id": "guide", "kind": "document", "path": self.readme,
             "access": "available", "owner": "Example research team", "priority": "first",
             "depth": "Read the policy section", "targets": [self.target]},
            {"id": "warehouse", "kind": "warehouse", "locator": "catalog:restricted",
             "access": "denied", "priority": "blocked", "depth": "Request a scoped export"},
        ]

    def preview(self, plan=None, *, source_map=None, access=None):
        body = {"plan": self.plan if plan is None else plan}
        if source_map is not None:
            body["source_map"] = source_map
        return self.call(APP, "preview-plan", body, access=access)["data"]

    def approved_request(self, plan, preview, *, run_id="setup", source_map=None):
        request = self.request | {"run_id": run_id, "plan": plan}
        if source_map is not None:
            request["source_map"] = source_map
        return signed_request(request, preview)

    def put(self, rel, text):
        file = self.root / rel
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")

    def batch(self, revision, path):
        return {
            "run_id": "collect", "group_id": "future", "plan_id": revision["plan_id"],
            "expected": revision["revision"], "questions": [],
            "additions": [{"path": self.target, "heading": "Future policy", "text": "An example."}],
            "records": [{"kind": "evidence", "id": "future-evidence", "path": path,
                         "section": "## Policy"}],
        }

    def test_future_files_require_consent(self):
        self.put(self.readme, "## Policy\nInitial example.\n")
        before = manifest(self.root)
        access = rights(state="none", read=[], share=[], write=[])
        file_preview = self.preview(source_map=self.source_map, access=access)
        tree = self.plan | {"read": ["inputs/", self.target]}
        tree_preview = self.preview(tree, source_map=self.source_map, access=access)
        self.assertNotEqual(file_preview["fingerprint"], tree_preview["fingerprint"])
        self.assertEqual(before, manifest(self.root))
        self.assertEqual(file_preview["read_files"], [self.readme, self.target])
        self.assertEqual(tree_preview["read_directories"], ["inputs/"])
        self.assertEqual(file_preview["source_map"], self.source_map)

        original = self.approved_request(self.plan, file_preview, source_map=self.source_map)
        approved = self.call(APP, "approve", original)["data"]
        self.put(self.future, "## Policy\nA future example.\n")
        before = manifest(self.root)
        current = self.call(APP, "inspect", {"view": "current"})["data"]
        self.assertEqual(current["revision"], approved["revision"])
        self.assertEqual([item["path"] for item in current["files"]], [self.readme])
        forged_expansion = original | {"run_id": "expand", "plan": tree}
        self.call(APP, "approve", forged_expansion, 3)
        for op in ("validate", "apply"):
            self.assertEqual(self.call(APP, op, self.batch(approved, self.future), 2)["status"], "denied")
        writes_after_new_file_without_consent = changed_paths(before, manifest(self.root))
        self.assertEqual(writes_after_new_file_without_consent, [])

        expanded_view = self.preview(tree, source_map=self.source_map)
        self.assertEqual(expanded_view["previous_plan_id"], approved["plan_id"])
        self.assertEqual(expanded_view["changes"]["read"]["added"], ["inputs/"])
        expanded = self.approved_request(tree, expanded_view, run_id="expand", source_map=self.source_map)
        accepted = self.call(APP, "approve", expanded)["data"]
        later = "inputs/nested/later.md"
        self.put(later, "## Policy\nAdded after recursive approval.\n")
        current = self.call(APP, "inspect", {"view": "current"})["data"]
        self.assertEqual(current["plan_id"], accepted["plan_id"])
        self.assertNotEqual(current["revision"], accepted["revision"])
        for op in ("validate", "apply"):
            self.call(APP, op, self.batch(current, later))
        self.assertIn("## Future policy", (self.root / self.target).read_text(encoding="utf-8"))

    def test_changed_map_needs_a_new_confirmation(self):
        preview = self.preview(source_map=self.source_map)
        changed_map = [self.source_map[0] | {"depth": "Read the complete guide"}, self.source_map[1]]
        revised = self.preview(source_map=changed_map)
        self.assertEqual(preview["plan_id"], revised["plan_id"])
        self.assertNotEqual(preview["fingerprint"], revised["fingerprint"])
        signed = self.approved_request(self.plan, preview, source_map=self.source_map)
        before = manifest(self.root)
        self.call(APP, "approve", signed | {"source_map": changed_map}, 3)
        self.call(APP, "approve", {k: v for k, v in signed.items() if k != "source_map"}, 3)
        self.assertEqual(before, manifest(self.root))
        self.call(APP, "approve", signed)
        receipt = self.marker.parent / "runs/setup/approval.json"
        recorded = json.loads(receipt.read_bytes())
        self.assertEqual(recorded["source_map"], self.source_map)
        self.assertEqual(recorded["confirmation"], signed["confirmation"])
        self.assertNotIn("source_map", json.loads(self.marker.read_bytes())["plan"])
        before = manifest(self.root)
        self.call(APP, "approve", signed)
        self.call(APP, "approve", signed | {"source_map": changed_map}, 3)
        self.call(APP, "approve", {k: v for k, v in signed.items() if k != "source_map"}, 3)
        self.assertEqual(before, manifest(self.root))

    def test_denied_local_entries_are_only_disclosed_metadata(self):
        denied = "inputs/restricted/secret.md"
        item = {"id": "restricted", "kind": "document", "path": denied, "access": "denied"}
        self.put(denied, "PRIVATE SYNTHETIC CONTENT\n")
        inventory = self.source_map + [item]
        access = rights(state="none", read=[], share=[], write=[])
        before = manifest(self.root)
        preview = self.preview(source_map=inventory, access=access)
        self.assertEqual(preview["source_map"][-1], item)
        self.assertNotIn("PRIVATE SYNTHETIC CONTENT", str(preview))
        tree = self.plan | {"read": ["inputs/", self.target]}
        caller = self.approved_request(tree, preview, source_map=inventory)
        with paths.Access(self.root, rights()) as ctx:
            with patch.object(paths, "walk", side_effect=AssertionError("Unexpected filesystem probe")):
                for path in ("inputs/", denied, denied.upper(), "inputs/restricted/"):
                    conflicting = self.plan | {"read": [path, self.target]}
                    with self.assertRaisesRegex(paths.Invalid, "denied"):
                        workspace.preview_plan(ctx, {"plan": conflicting, "source_map": inventory})
                with self.assertRaisesRegex(paths.Invalid, "denied"):
                    workspace.approve(ctx, caller)
        self.call(APP, "approve", self.approved_request(self.plan, preview, source_map=inventory))
        current = self.call(APP, "inspect", {"view": "current"})["data"]
        self.assertNotIn(denied, str(current))
        self.assertEqual(before[denied], manifest(self.root)[denied])

    def test_metadata_only_path_cannot_be_read_by_plan_approval(self):
        self.put(self.readme, "## Policy\nA permitted sibling.\n")
        self.put(self.future, "## Policy\nMetadata permission only.\n")
        inventory = [{"id": "metadata", "kind": "document", "path": self.future,
                      "access": "metadata-only"}]
        catalog_access = rights(metadata=[self.future], share=[self.future], read=[], write=[], state="none")
        before = manifest(self.root)
        preview = self.preview(source_map=inventory, access=catalog_access)
        self.assertEqual(preview["source_map"], inventory)
        listed = self.call(APP, "inspect", {"view": "metadata"}, access=catalog_access)["data"]
        self.assertEqual(listed["files"], [{"path": self.future, "type": "file"}])

        for path in (self.future, "inputs/"):
            with self.subTest(path=path):
                plan = self.plan | {"read": [path, self.target]}
                with paths.Access(self.root, rights()) as ctx:
                    with (patch.object(paths, "walk", side_effect=AssertionError("Walked restricted scope")),
                          patch.object(paths, "_read", side_effect=AssertionError("Opened restricted scope"))):
                        with self.assertRaisesRegex(paths.Invalid, "denied"):
                            workspace.preview_plan(ctx, {"plan": plan, "source_map": inventory})
                        with self.assertRaisesRegex(paths.Invalid, "denied"):
                            workspace.approve(ctx, self.approved_request(plan, preview, source_map=inventory))
        self.assertEqual(before, manifest(self.root))
        signed = self.approved_request(self.plan, preview, source_map=inventory)
        self.call(APP, "approve", signed)
        current = self.call(APP, "inspect", {"view": "current"})["data"]
        self.assertEqual([item["path"] for item in current["files"]], [self.readme])

    def test_legacy_preview_refuses_to_hash_a_metadata_only_source(self):
        self.put(self.future, "## Policy\nA previously readable source.\n")
        tree = self.plan | {"read": ["inputs/", self.target]}
        signed = self.approved_request(tree, self.preview(tree))
        self.call(APP, "approve", signed)
        legacy = json.loads(self.marker.read_bytes()) | {"v": 2}
        self.marker.write_bytes(paths.canonical(legacy))
        before = manifest(self.root)
        inventory = [{"id": "metadata", "kind": "document", "path": self.future,
                      "access": "metadata-only"}]
        read = paths._read

        def refuse_metadata_payload(ctx, path, internal):
            if not internal and path == self.future:
                raise AssertionError("Migration tried to hash the metadata-only source")
            return read(ctx, path, internal)

        with paths.Access(self.root, rights()) as ctx, patch.object(paths, "_read", refuse_metadata_payload):
            with self.assertRaisesRegex(paths.Invalid, "denied"):
                workspace.preview_plan(ctx, {"plan": self.plan, "source_map": inventory})
            with self.assertRaisesRegex(paths.Invalid, "denied"):
                workspace.approve(ctx, signed | {"run_id": "upgrade", "plan": self.plan,
                                                "source_map": inventory})
        self.assertEqual(before, manifest(self.root))

    def test_established_workspace_honors_clipped_permissions_after_revocation(self):
        self.put(self.readme, "## Policy\nStill readable.\n")
        self.put(self.future, "## Policy\nAccess will be revoked.\n")
        tree = self.plan | {"read": ["inputs/", self.target]}
        signed = self.approved_request(tree, self.preview(tree))
        approved = self.call(APP, "approve", signed)["data"]
        inventory = [{"id": "old-source", "kind": "document", "path": self.future,
                      "access": "denied"}]
        before = manifest(self.root)
        partial = rights(metadata=[self.readme], read=self.plan["read"], share=self.plan["read"],
                         write=[self.target])
        read = paths._read

        def refuse_denied_source(ctx, path, internal):
            if not internal and path == self.future:
                raise AssertionError("Read a denied source after access was revoked")
            return read(ctx, path, internal)

        walk = paths.walk

        def refuse_content_walk(ctx, path, *, internal=False):
            if not internal:
                raise AssertionError("Walked a content subtree with clipped rights")
            yield from walk(ctx, path, internal=internal)

        with (paths.Access(self.root, partial) as ctx,
              patch.object(paths, "_read", refuse_denied_source),
              patch.object(paths, "walk", refuse_content_walk)):
            listed = workspace.inspect(ctx, {"view": "metadata"})
            self.assertEqual(listed["files"], [{"path": self.readme, "type": "file"}])
            data = workspace.inspect(ctx, {"view": "current"})
            self.assertEqual([item["path"] for item in data["files"]], [self.readme])
            self.assertNotIn("plan_id", data)
            self.assertNotIn("revision", data)
            proposal = {"plan": self.plan, "source_map": inventory}
            with self.assertRaisesRegex(paths.Invalid, "denied"):
                workspace.preview_plan(ctx, proposal)
            with self.assertRaisesRegex(paths.Invalid, "denied"):
                workspace.approve(ctx, signed | proposal | {"run_id": "narrow"})
        current = self.call(APP, "inspect", {"view": "current"}, access=partial)["data"]
        self.assertEqual(current, data)
        for op in ("validate", "apply"):
            self.assertEqual(self.call(APP, op, self.batch(approved, self.readme), 2,
                                       access=partial)["status"], "denied")
        self.assertEqual(before, manifest(self.root))

    def test_interrupted_approval_reuses_the_original_source_map(self):
        preview = self.preview(source_map=self.source_map)
        signed = self.approved_request(self.plan, preview, source_map=self.source_map)
        self.interrupt_approval(signed, "runs/setup/approval.json")
        self.assertFalse(self.marker.exists())
        before = manifest(self.root)
        changed_map = self.source_map[:1]
        changed = self.preview(source_map=changed_map)
        replacement = self.approved_request(self.plan, changed, source_map=changed_map)
        self.call(APP, "approve", replacement, 3)
        self.assertEqual(before, manifest(self.root))
        self.call(APP, "approve", signed)
        after = manifest(self.root)
        self.call(APP, "approve", signed)
        self.assertEqual(after, manifest(self.root))

    def test_exact_metadata_path_never_lists_directory_members(self):
        self.put("inputs/nested/unlisted.md", "An example.\n")
        access = rights(metadata=["inputs/nested"], share=["inputs/nested"], read=[], write=[], state="none")
        with paths.Access(self.root, access) as ctx:
            with patch.object(paths, "walk", side_effect=AssertionError("Exact grant tried to walk a tree")):
                with self.assertRaises(paths.Invalid):
                    workspace.inspect(ctx, {"view": "metadata"})


if __name__ == "__main__":
    unittest.main()
