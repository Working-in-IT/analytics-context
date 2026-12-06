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
