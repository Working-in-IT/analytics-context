"""Source contracts only. Run the natural prompts in independent clients for acceptance."""
from pathlib import Path
import re
import unittest

from tools.check_links import links

ROOT = Path(__file__).resolve().parents[1]
# (natural request, expected skill, expected behavior). None excludes any of these
# skills, all writes and skill generation. Keep prompts out of the release.
PROMPTS = (
    ("Help me set up metric knowledge in this folder and agree on a plan.", "analytics-setup", "inspect, wait for approval"),
    ("Explain what a working folder is.", None, "explanation only"),
    ("Refresh metric definitions from local code and SQL under our agreed plan.", "analytics-collect", "inspect, validate, apply"),
    ("Explain GROUP BY with a made-up example.", None, "explanation only"),
    ("Find evidence in our knowledge base for an analyst investigating inconsistent metrics.", "analytics-context", "search, assemble"),
    ("How can I shorten a long conversation?", None, "advice only"),
    ("Show open metric disputes and help me record my choice.", "analytics-review", "pending, wait before resolve"),
    ("Proofread the phrase 'decision made'.", None, "proofreading only"),
)
# Keep a second language for manual routing and response-language acceptance.
RUSSIAN_PROMPTS = (
    ("Помоги впервые организовать знания о метриках в этой папке и согласовать план.", "analytics-setup", "inspect, wait for approval"),
    ("Объясни, что такое рабочая папка.", None, "explanation only"),
    ("Обнови по согласованному плану описания метрик из локального кода и SQL.", "analytics-collect", "inspect, validate, apply"),
    ("Объясни синтаксис GROUP BY на выдуманном примере.", None, "explanation only"),
    ("Подбери из нашей базы сведения для аналитика о расхождении показателей.", "analytics-context", "search, assemble"),
    ("Как сократить контекст длинного диалога?", None, "advice only"),
    ("Покажи открытые споры о метриках и помоги зафиксировать мой выбор.", "analytics-review", "pending, wait before resolve"),
    ("Проверь орфографию фразы «решение принято».", None, "proofreading only"),
)
METHODS = {
    "analytics-setup": {"interview", "evidence"},
    "analytics-collect": {"trace", "evidence"},
    "analytics-context": {"handoff", "evidence"},
    "analytics-review": {"evidence", "handoff"},
}
FORBIDDEN = re.compile(
    r"/(?:Users|home|private|tmp|opt)/|[A-Z]:\\|~/|\b(?:CODEX|CLAUDE|PYTHONPATH|PLUGIN_ROOT)\w*"
    r"|\bS[1-6]\b|sources\.md|owner\.md|daily\.csv|store_fixture|rule\.weekly|"
    r"weekly conversion|оплата оформлений|недельная конверсия|47[.,]14|0[.,]4714|1000\s*/\s*2000", re.I
)


class Skills(unittest.TestCase):
    def test_names_and_triggers(self):
        for prompts in (PROMPTS, RUSSIAN_PROMPTS):
            self.assertCountEqual([skill for _, skill, _ in prompts], list(METHODS) + [None] * 4)
        self.assertLessEqual(METHODS.keys(), {p.parent.name for p in (ROOT / 'skills').glob('*/SKILL.md')})
        for skill in METHODS:
            with self.subTest(skill=skill):
                doc = (ROOT / 'skills' / skill / 'SKILL.md').read_text(encoding='utf8')
                self.assertTrue(doc.startswith('---\n'))
                header, end, body = doc[4:].partition('\n---\n')
                self.assertTrue(end)
                fields = dict(line.split(': ', 1) for line in header.splitlines())
                self.assertEqual(fields['name'], skill)
                self.assertTrue(fields['description'].strip())
                self.assertIn('python3 "<skill-directory>/scripts/ac.pyz" OP --root "<workspace-root>"', body)
                self.assertIn('access', body)
                self.assertIn('authorized', body.lower())
                self.assertIn('any language', fields['description'])
                self.assertIn("user's language", body)
                self.assertIn('workspace language', body)
                self.assertIn('Preserve exact quotes', body)

    def test_method_map(self):
        for skill, methods in METHODS.items():
            with self.subTest(skill=skill):
                path = ROOT / 'skills' / skill / 'SKILL.md'
                self.assertTrue(path.is_file(), str(path))
                self.assertLessEqual({f'references/{m}.md' for m in methods | {'cli'}},
                                     {target for _, target in links(path)})
                for method in methods:
                    source = ROOT / 'methods' / (method + '.md')
                    self.assertTrue(source.is_file(), str(source))
                    sections = re.findall(r'^## (.+)$', source.read_text(encoding='utf8'), re.M)
                    self.assertTrue({'When to use', 'Inputs', 'Steps', 'Result', 'Verification', 'When to stop'} <= set(sections))

    def test_no_fixture_answers_or_host_dependencies(self):
        paths = [ROOT / 'skills' / skill / 'SKILL.md' for skill in METHODS]
        paths.extend((ROOT / 'methods').glob('*.md'))
        for path in paths:
            self.assertTrue(path.is_file(), str(path))
            self.assertNotRegex(path.read_text(encoding='utf8'), FORBIDDEN, str(path))


class V02Contracts(unittest.TestCase):
    def test_collection_and_handoff_preserve_limits(self):
        collect = (ROOT/'skills/analytics-collect/SKILL.md').read_text()
        trace = (ROOT/'methods/trace.md').read_text()
        handoff = (ROOT/'methods/handoff.md').read_text()
        self.assertIn('coverage', collect)
        self.assertIn('do not calculate', collect.lower())
        self.assertIn('cannot_verify', trace)
        self.assertIn('separate', trace)
        self.assertIn('cannot_verify', handoff)
        self.assertIn('text_ref', handoff)

    def test_review_explains_choices_without_calculating(self):
        review = (ROOT/'skills/analytics-review/SKILL.md').read_text().lower()
        self.assertIn('do not calculate', review)
        self.assertIn('approval request', review)

    def test_collection_checks_each_endpoint_before_writing(self):
        collect = (ROOT/'skills/analytics-collect/SKILL.md').read_text().lower()
        trace = (ROOT/'methods/trace.md').read_text().lower()
        self.assertIn('both endpoints', collect)
        self.assertIn('equality', collect)
        self.assertIn('uncertainty', collect)
        self.assertIn('lower endpoint', trace)
        self.assertIn('upper endpoint', trace)

    def test_documented_contract(self):
        doc = (ROOT/'docs/cli.md').read_text()
        for term in ('rule_evidence','text_ref','cannot_verify','pointer'):
            self.assertIn(term,doc)


class KnowledgeInstructions(unittest.TestCase):
    """Check shipped guidance. Semantic behavior still needs independent client runs."""

    def require(self, path, *terms):
        doc = (ROOT / path).read_text(encoding='utf8').lower()
        for term in terms:
            with self.subTest(path=path, term=term):
                self.assertIn(term, doc)

    def test_grounding_and_separate_decision(self):
        self.require('methods/evidence.md', 'stated', 'derived', 'implemented', 'approved',
                     'unknown', 'counterexample', 'resolve', 'verification')
        self.require('skills/analytics-collect/SKILL.md', 'knowledge', 'counterexample')
        self.require('methods/trace.md', 'reasoning', 'verification=verified', 'check',
                     'equality', 'definition', 'implementation', 'status=closed',
                     'level=implemented', 'subject, method, at', 'status=open')
        self.require('skills/analytics-review/SKILL.md', 'approved', 'implemented')

    def test_reconstruct_before_comparing(self):
        self.require('methods/handoff.md', 'knowledge_ids', 'claim_ids', 'level',
                     'independent', 'counterexample', 'primary', 'check-answer')
        self.require('skills/analytics-context/SKILL.md', 'knowledge', 'independent')
        self.require('skills/analytics-setup/SKILL.md', 'definition', 'implementation')
