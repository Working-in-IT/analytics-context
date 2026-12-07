"""Verify metadata discovery and hard dependencies using only synthetic guides."""

import importlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest


FIXTURE = Path(__file__).parent / "fixtures" / "v1" / "catalog"
SOURCE = Path(__file__).resolve().parents[1]


class CatalogV1(unittest.TestCase):
    def setUp(self):
        try:
            self.api = importlib.import_module("tools.methods")
        except ModuleNotFoundError as error:
            if error.name != "tools.methods":
                raise
            self.fail("T04 method catalog is absent")

    def copy_fixture(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        return shutil.copytree(FIXTURE, Path(temp.name) / "catalog copy")

    def edit_index(self, root, edit):
        path = root / "methods" / "index.json"
        value = json.loads(path.read_text(encoding="utf-8"))
        edit(value)
        path.write_text(json.dumps(value), encoding="utf-8")

    def test_selected_closure(self):
        index = self.api.catalog(FIXTURE)
        closure = self.api.closure
        self.assertEqual(closure(index, ["demo"]), ["base", "demo"])

        cycle = self.api.catalog(FIXTURE)
        cycle["methods"][2]["dependencies"] = ["demo"]
        self.assertRaises(ValueError, closure, cycle, ["demo"])

    def test_mixed_case_dependencies_are_invalid(self):
        mixed_case_index = self.api.catalog(FIXTURE)
        mixed_case_index["methods"][0]["dependencies"] = ["Base"]
        self.assertRaises(ValueError, self.api.closure, mixed_case_index, ["demo"])

    def test_missing_dependency_is_invalid_in_catalog_and_selection(self):
        root = self.copy_fixture()
        index = self.api.catalog(root)
        index["methods"][0]["dependencies"] = ["missing"]
        self.assertRaises(ValueError, self.api.closure, index, ["demo"])
        self.edit_index(root, lambda value: value.update(index))
        self.assertRaises(ValueError, self.api.catalog, root)

    def test_unknown_selection_is_invalid(self):
        index = self.api.catalog(FIXTURE)
        for selection in ("missing", "Demo"):
            with self.subTest(selection=selection):
                self.assertRaises(ValueError, self.api.closure, index, [selection])

    def test_stable_dependency_order_independent_of_input_order(self):
        index = self.api.catalog(FIXTURE)
        index["methods"][0]["dependencies"] = ["other", "base"]
        self.assertEqual(self.api.closure(index, ["demo", "other"]), ["base", "other", "demo"])
        index["methods"].reverse()
        index["methods"][-1]["dependencies"].reverse()
        self.assertEqual(self.api.closure(index, ["other", "demo", "demo"]), ["base", "other", "demo"])

    def test_optional_hints_do_not_select_or_require_collaborators(self):
        index = self.api.catalog(FIXTURE)
        self.assertEqual(index["methods"][0]["collaborators"], ["other", "future"])
        self.assertEqual(index["methods"][1]["collaborators"], ["demo"])
        self.assertEqual(self.api.closure(index, ["demo"]), ["base", "demo"])

    def test_duplicate_and_case_colliding_method_ids_are_invalid(self):
        for method_id in ("demo", "Demo"):
            with self.subTest(method_id=method_id):
                root = self.copy_fixture()
                self.edit_index(root, lambda index: index["methods"][1].update(id=method_id))
                self.assertRaises(ValueError, self.api.catalog, root)

    def test_unknown_consumer_entry_is_invalid(self):
        root = self.copy_fixture()
        self.edit_index(root, lambda index: index["methods"][0].update(entries=["analytics-collect"]))
        self.assertRaises(ValueError, self.api.catalog, root)

    def test_paths_must_be_portable_and_relative_to_library(self):
        for path in (
            "library/../library/demo.md", "../library/demo.md", "/library/demo.md",
            "C:/library/demo.md", r"library\demo.md", "library//demo.md",
            "library/./demo.md", "library/CON.md", "library/demo.md:stream",
            "library/demo.md.", "interview.md", "library/demo.json",
        ):
            with self.subTest(path=path):
                root = self.copy_fixture()
                if path == "interview.md":
                    shutil.copyfile(root / "methods/library/demo.md", root / "methods/interview.md")
                self.edit_index(root, lambda index: index["methods"][0].update(path=path))
                self.assertRaises(ValueError, self.api.catalog, root)

    def test_guide_paths_point_to_distinct_exactly_named_files(self):
        root = self.copy_fixture()
        for path in ("library/base.md", "library/BASE.md", "library/DEMO.md"):
            with self.subTest(path=path):
                self.edit_index(root, lambda index: index["methods"][0].update(path=path))
                self.assertRaises(ValueError, self.api.catalog, root)

    def test_guide_path_rejects_an_alternate_unicode_spelling(self):
        root = self.copy_fixture()
        library = root / "methods" / "library"
        composed = "caf\u00e9.md"
        decomposed = "cafe\u0301.md"
        (library / "demo.md").rename(library / composed)
        actual, = [guide.name for guide in library.iterdir() if guide.name.startswith("caf")]
        alternate = decomposed if actual == composed else composed

        self.edit_index(root, lambda index: index["methods"][0].update(path=f"library/{actual}"))
        method = self.api.catalog(root)["methods"][0]
        self.assertTrue((root / "methods" / method["path"]).is_file())

        self.edit_index(root, lambda index: index["methods"][0].update(path=f"library/{alternate}"))
        self.assertRaises(ValueError, self.api.catalog, root)

    def test_missing_guide_is_invalid(self):
        root = self.copy_fixture()
        (root / "methods/library/demo.md").unlink()
        self.assertRaises(ValueError, self.api.catalog, root)

    def test_linked_guide_cannot_escape_library(self):
        root = self.copy_fixture()
        guide = root / "methods/library/demo.md"
        target = guide.rename(root / "outside.md")
        try:
            guide.symlink_to(target)
        except OSError as error:
            if getattr(error, "winerror", None) != 1314:
                raise
            self.skipTest("Windows test account cannot create symbolic links")
        self.assertRaises(ValueError, self.api.catalog, root)

    def test_discovery_does_not_decode_unselected_guides(self):
        root = self.copy_fixture()
        (root / "methods/library/other.md").write_bytes(b"\xff\xfe")
        self.assertEqual(self.api.closure(self.api.catalog(root), ["demo"]), ["base", "demo"])

    def test_catalog_rejects_duplicate_json_fields(self):
        root = self.copy_fixture()
        path = root / "methods/index.json"
        path.write_text('{"version": 1, "version": 1, "methods": []}', encoding="utf-8")
        self.assertRaises(ValueError, self.api.catalog, root)

    def test_catalog_rejects_an_invalid_format_version(self):
        root = self.copy_fixture()
        self.edit_index(root, lambda index: index.update(version=True))
        self.assertRaises(ValueError, self.api.catalog, root)

    def test_production_catalog_has_no_synthetic_methods(self):
        index = self.api.catalog(SOURCE)
        fixture_ids = {row["id"] for row in self.api.catalog(FIXTURE)["methods"]}
        self.assertTrue(fixture_ids.isdisjoint(row["id"] for row in index["methods"]))
