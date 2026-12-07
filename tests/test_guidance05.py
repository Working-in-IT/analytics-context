from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Guidance(unittest.TestCase):
    def test_cross_skill_contract(self):
        for file, terms in {
            'methods/interview.md': ('preview-plan', 'fingerprint', 'future'),
            'skills/analytics-collect/SKILL.md': ('preview-plan', 'fingerprint'),
            'skills/analytics-review/SKILL.md': ('preview-plan', 'purpose_aliases'),
            'skills/analytics-context/SKILL.md': ('packet.purposes', 'purpose_id', 'check-answer'),
            'docs/cli.md': ('preview-plan', 'fingerprint', 'purpose_aliases', 'text_match'),
        }.items():
            with self.subTest(file=file):
                body = (ROOT/file).read_text()
                for term in terms:
                    self.assertIn(term, body, term)

    def test_installed_guidance_uses_canonical_sources(self):
        plugin = ROOT / 'plugin/skills'
        for canonical, generated in (
            ('methods/interview.md', plugin / 'analytics-setup/references/interview.md'),
            ('methods/handoff.md', plugin / 'analytics-context/references/handoff.md'),
            ('docs/cli.md', plugin / 'analytics-collect/references/cli.md'),
        ):
            with self.subTest(generated=generated):
                source_copy = ROOT / 'skills' / generated.relative_to(plugin)
                expected = (ROOT / canonical).read_bytes()
                self.assertEqual(source_copy.read_bytes(), expected)
                self.assertEqual(generated.read_bytes(), expected)
