"""Verify the standalone payload with synthetic method guides and real builds."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from tools.check_links import links, resolve


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/v1/catalog/methods"
SKILLS = Path("plugin/skills")
INDEX = Path("references/library/index.json")


def missing_refs(skill):
    index = json.loads((skill / INDEX).read_bytes())
    refs = [Path("references") / method["path"] for method in index["methods"]]
    missing = {ref.as_posix() for ref in refs if not (skill / ref).is_file()}
    for doc in skill.rglob("*.md"):
        for _, target in links(doc):
            if target.startswith(("https://", "http://")):
                continue
            try:
                if not resolve(skill, doc, target).is_file():
                    missing.add(target)
            except (OSError, ValueError):
                missing.add(target)
    return sorted(missing)


class PackageV1(unittest.TestCase):
    def setUp(self):
        lab = self.enterContext(tempfile.TemporaryDirectory())
        self.lab = Path(lab).resolve()
        self.source = self.lab / "fixture checkout"
        self.source.mkdir()
        for name in ("core", "docs", "methods", "packaging", "skills", "tools"):
            shutil.copytree(ROOT / name, self.source / name)
        # The synthetic registry needs its own generated method library.
        for library in (self.source / "skills").glob("*/references/library"):
            shutil.rmtree(library)
        shutil.copytree(FIXTURE, self.source / "methods", dirs_exist_ok=True)
        methods = self.source / "methods"
        self.index = methods / "index.json"
        value = json.loads(self.index.read_bytes())
        value["methods"][2]["path"] = "library/nested/base guide.md"
        self.write_index(value)
        nested = methods / "library/nested"
        nested.mkdir()
        (methods / "library/base.md").rename(nested / "base guide.md")
        (methods / "library/demo.md").write_text(
            "# Demonstration\n\n[Preparation](nested/base%20guide.md)\n", encoding="utf-8"
        )
        self.unrelated = methods / "library/other.md"
        self.unrelated.write_text(
            "# Unrelated\n\nGUIDE_NOT_FOR_THE_FOUR_SKILLS\n\n" + "No shared inputs.\n" * 60_000,
            encoding="utf-8",
        )
        self.out = self.lab / "staging"

    def write_index(self, value):
        self.index.write_text(json.dumps(value), encoding="utf-8")

    def invoke(self, *args):
        return subprocess.run(
            [sys.executable, *args], cwd=self.source, encoding="utf-8",
            capture_output=True, timeout=30,
        )

    def build(self, *args):
        return self.invoke(*args, "--out", str(self.out))

    def test_relocated_method(self):
        # Record actual file opens by the normal build entry point.
        result = self.build(
            "-c",
            "import runpy, sys\n"
            "def audit(event, args):\n"
            "    if event == 'open' and isinstance(args[0], str):\n"
            "        print(ascii(args[0]), file=sys.stderr)\n"
            "sys.addaudithook(audit)\n"
            "runpy.run_module('tools.build', run_name='__main__')\n",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        first = self.out / SKILLS / "analytics-collect"
        copy = first.rename(self.lab / "Свой навык")
        self.assertTrue((copy / INDEX).is_file())
        self.assertEqual(missing_refs(copy), [])
        self.assertIn(ascii(str(self.source / "methods/library/demo.md")), result.stderr)
        self.assertNotIn(ascii(str(self.unrelated)), result.stderr)
        self.assertEqual(
            {p.relative_to(copy).as_posix() for p in (copy / "references").rglob("*") if p.is_file()},
            {
                "references/cli.md", "references/evidence.md", "references/trace.md",
                "references/library/demo.md", "references/library/index.json",
                "references/library/nested/base guide.md",
            },
        )
        original = json.loads(self.index.read_bytes())
        local = json.loads((copy / INDEX).read_bytes())
        self.assertEqual(local, {"version": 1, "methods": [
            original["methods"][2], original["methods"][0],
        ]})
        for method in local["methods"]:
            self.assertEqual((copy / "references" / method["path"]).read_bytes(),
                             (self.source / "methods" / method["path"]).read_bytes())
        setup_index = self.out / SKILLS / "analytics-setup" / INDEX
        self.assertEqual(json.loads(setup_index.read_bytes())["methods"], [original["methods"][2]])

    def test_moved_paths_with_spaces_and_unicode(self):
        result = self.build("-m", "tools.build")
        self.assertEqual(result.returncode, 0, result.stderr)
        copy = (self.out / SKILLS / "analytics-review").rename(self.lab / "Перенос навыка")
        expected_version = json.loads((self.source / "packaging/plugin.json").read_bytes())["version"]
        here = self.lab / "different cwd"
        here.mkdir()
        shutil.rmtree(self.out)
        result = subprocess.run(
            [sys.executable, "-I", copy / "scripts/ac.pyz", "doctor"],
            cwd=here, check=True, capture_output=True, timeout=20,
        )
        relocated_doctor = json.loads(result.stdout)["data"]
        self.assertEqual(relocated_doctor["version"], expected_version)
        self.assertTrue((copy / INDEX).is_file())
        self.assertEqual(missing_refs(copy), [])

    def add_skill(self, name, declared=None):
        target = self.source / "skills" / name
        target.mkdir()
        (target / "SKILL.md").write_text(
            f"---\nname: {declared or name}\ndescription: A synthetic test skill.\n---\n\n"
            "[CLI](references/cli.md)\n",
            encoding="utf-8",
        )

    def append(self, relative, text):
        with (self.source / relative).open("a", encoding="utf-8") as handle:
            handle.write(f"\n{text}\n")

    def test_discovers_available_skill(self):
        self.add_skill("analytics-check")
        result = self.build("-m", "tools.build")
        self.assertEqual(result.returncode, 0, result.stderr)
        check = self.out / SKILLS / "analytics-check"
        self.assertTrue((check / INDEX).is_file())
        self.assertEqual(missing_refs(check), [])
        index = json.loads((check / INDEX).read_bytes())
        self.assertEqual([method["id"] for method in index["methods"]], ["other"])
        self.assertEqual((check / "references/library/other.md").read_bytes(), self.unrelated.read_bytes())

    def test_rejects_mismatched_skill_name(self):
        self.add_skill("analytics-check", declared="analytics-setup")
        result = self.build("-m", "tools.build")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("analytics-check", result.stderr)

    def test_missing_dependency_stops_build(self):
        value = json.loads(self.index.read_bytes())
        value["methods"][0]["dependencies"] = ["missing"]
        self.write_index(value)
        result = self.build("-m", "tools.build")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("Unknown required methods: missing", result.stderr)

    def test_preserves_recursive_non_catalog_references(self):
        self.append("skills/analytics-collect/SKILL.md",
                    "[Guide](references/nested/helper.md) [Index](references/library/index.json)")
        nested = self.source / "methods/nested"
        nested.mkdir()
        (nested / "helper.md").write_text("[Data](data.json) [CLI](../cli.md)\n", encoding="utf-8")
        (nested / "data.json").write_text('{"value":1}', encoding="utf-8")
        result = self.build("-m", "tools.build")
        self.assertEqual(result.returncode, 0, result.stderr)
        skill = self.out / SKILLS / "analytics-collect"
        self.assertTrue((skill / "references/nested/data.json").is_file())
        self.assertEqual(missing_refs(skill), [])
        self.assertEqual((skill / "references/nested/data.json").read_bytes(), b'{"value":1}')

    def test_rejects_missing_unsafe_and_unselected_recursive_references(self):
        source = self.source / "methods/library/demo.md"
        original = source.read_text(encoding="utf-8")
        for target in ("missing.md", "%2e%2e/%2e%2e/%2e%2e/outside.md",
                       "file:///private.md", "/private.md", "other.md"):
            with self.subTest(target=target):
                source.write_text(f"{original}\n[Invalid]({target})\n", encoding="utf-8")
                result = self.build("-m", "tools.build")
                if self.out.exists():
                    shutil.rmtree(self.out)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn(target, result.stderr)

    def test_rejects_broken_local_fragments_and_html_links(self):
        source = self.source / "skills/analytics-collect/SKILL.md"
        original = source.read_text(encoding="utf-8")
        for prose, expected in (
            ("[Missing heading](references/cli.md#absent-heading)", "cli.md#absent-heading"),
            ("[Missing self-link](#absent-self)", "#absent-self"),
            ('<a href="references/missing.md">Missing file</a>', "references/missing.md"),
            ('<a href="references/cli.md#absent-html">Missing anchor</a>', "cli.md#absent-html"),
            ('<picture><source srcset="references/unsupported.md"></picture>', "srcset"),
        ):
            with self.subTest(prose=prose):
                source.write_text(f"{original}\n{prose}\n", encoding="utf-8")
                result = self.build("-m", "tools.build")
                if self.out.exists():
                    shutil.rmtree(self.out)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn(expected, result.stderr)

    def test_copies_html_link_targets_and_resolves_named_anchors(self):
        self.append(
            "skills/analytics-collect/SKILL.md",
            '## Local heading\n\n[Self](#local-heading)\n\n'
            '[CLI section](references/cli.md#request-and-response)\n\n'
            '<a id="local-marker"></a>[Named self](#local-marker)\n\n'
            '<a\n  href="references/nested/helper.md#stable-mark">Helper</a>\n\n'
            '`<a href="references/code-example.md">Example</a>`\n\n'
            '> ```html\n> <a href="references/quoted-code.md">Example</a>\n> ```\n\n'
            '<!-- <a href="references/comment.md">Comment</a> -->',
        )
        nested = self.source / "methods/nested"
        nested.mkdir()
        helper = '<a name="stable-mark"></a>\n\n[Same named anchor](#stable-mark)\n'
        (nested / "helper.md").write_text(helper, encoding="utf-8")
        result = self.build("-m", "tools.build")
        self.assertEqual(result.returncode, 0, result.stderr)
        shipped = self.out / SKILLS / "analytics-collect/references/nested/helper.md"
        self.assertTrue(shipped.is_file())
        self.assertEqual(shipped.read_bytes(), helper.encode("utf-8"))

    def test_commented_heading_does_not_satisfy_fragment(self):
        self.append("skills/analytics-collect/SKILL.md",
                    "[Hidden](#hidden-heading)\n\n<!--\n## Hidden heading\n-->")
        result = self.build("-m", "tools.build")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("Missing anchor", result.stderr)
        self.assertIn("#hidden-heading", result.stderr)

    def test_setext_headings_resolve_across_installed_files(self):
        self.append("skills/analytics-collect/SKILL.md",
                    "[Selected guide](references/library/demo.md#first-level)")
        guide = "methods/library/demo.md"
        self.append(guide, "\nFirst level\n===========\n\n"
                           "[Second](#second-level)\n\nSecond level\n------------")
        result = self.build("-m", "tools.build")
        self.assertEqual(result.returncode, 0, result.stderr)
        shipped = self.out / SKILLS / "analytics-collect/references/library/demo.md"
        self.assertEqual(shipped.read_bytes(), (self.source / guide).read_bytes())

    def test_indented_html_example_is_not_a_reference(self):
        self.append("skills/analytics-collect/SKILL.md",
                    '\n    <a href="references/example-only.md">A code example</a>')
        result = self.build("-m", "tools.build")
        self.assertEqual(result.returncode, 0, result.stderr)
        skill = self.out / SKILLS / "analytics-collect"
        self.assertIn("references/example-only.md", (skill / "SKILL.md").read_text(encoding="utf-8"))
        self.assertFalse((skill / "references/example-only.md").exists())

    def test_rejects_hardlinked_canonical_guides_and_references(self):
        for relative in ("methods/library/demo.md", "methods/evidence.md"):
            with self.subTest(relative=relative):
                source = self.source / relative
                outside = source.rename(self.lab / source.name)
                os.link(outside, source)
                result = self.build("-m", "tools.build")
                source.unlink()
                outside.rename(source)
                if self.out.exists():
                    shutil.rmtree(self.out)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("Multiply linked source file", result.stderr)
                self.assertIn(source.name, result.stderr)

    def test_rejects_case_alias_of_physical_reference(self):
        self.append("skills/analytics-collect/SKILL.md", "[Alias](references/Trace.md)")
        evidence = self.source / "methods/trace.md"
        if not (evidence.parent / "Trace.md").exists():
            (evidence.parent / "Trace.md").write_bytes(evidence.read_bytes())
        result = self.build("-m", "tools.build")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("Trace.md", result.stderr)

    def test_rejects_case_collision_between_docs_and_method_references(self):
        self.append("skills/analytics-collect/SKILL.md", "[Other CLI](references/CLI.md)")
        (self.source / "methods/CLI.md").write_text("# Separate document\n", encoding="utf-8")
        result = self.build("-m", "tools.build")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("references/CLI.md", result.stderr)

    def test_release_detects_stale_generated_and_orphan_references(self):
        result = self.invoke("-m", "tools.release", "--sync")
        self.assertEqual(result.returncode, 0, result.stderr)
        nested = Path("skills/analytics-collect/references/library")
        for path in (nested / "index.json", Path("plugin") / nested / "nested/base guide.md"):
            with self.subTest(path=path):
                file = self.source / path
                self.assertTrue(file.is_file(), path)
                original = file.read_bytes()
                file.write_bytes(b"stale")
                result = self.invoke("-m", "tools.release")
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn(path.as_posix(), result.stderr)
                result = self.invoke("-m", "tools.release", "--sync")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(file.read_bytes(), original)
        for parent in (nested, Path("plugin") / nested):
            for name in ("orphan.json", "orphan.md"):
                with self.subTest(parent=parent, name=name):
                    path = parent / "unused" / name
                    file = self.source / path
                    file.parent.mkdir(parents=True, exist_ok=True)
                    file.write_text("obsolete", encoding="utf-8")
                    for flag in ((), ("--sync",)):
                        result = self.invoke("-m", "tools.release", *flag)
                        self.assertNotEqual(result.returncode, 0, result.stdout)
                        self.assertIn(path.as_posix(), result.stderr)
                    file.unlink()
        result = self.invoke("-m", "tools.release")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_release_rejects_linked_reference_before_sync(self):
        reference = self.source / "skills/analytics-collect/references/cli.md"
        outside = self.lab / "outside.md"
        reference.rename(outside)
        before = outside.read_bytes()
        outside.write_bytes(before + b"\nkeep")
        try:
            reference.symlink_to(outside)
        except OSError as error:
            self.skipTest(f"Symlinks are unavailable: {error}")
        result = self.invoke("-m", "tools.release", "--sync")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("references/cli.md", result.stderr)
        self.assertEqual(outside.read_bytes(), before + b"\nkeep")

    def test_release_rejects_case_alias_of_generated_reference_directory(self):
        skill = self.source / "skills/analytics-collect"
        reference = skill / "references"
        temporary = reference.rename(skill / "temporary")
        temporary.rename(skill / "References")
        result = self.invoke("-m", "tools.release", "--sync")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("References", result.stderr)
