import tempfile
import unittest
from pathlib import Path

from tools.check_links import links, resolve


class DocumentationLinks(unittest.TestCase):
    def test_targets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            doc = root / 'Guide.md'
            doc.write_text('# First steps\n[go](#first-steps)\n`[skip](missing)`\n'
                           '~~~sh\n[skip](missing)\n~~~\n<https://example.org>\n'
                           '[ref]: Guide.md\n', encoding='utf-8')
            self.assertEqual(list(links(doc)), [(2, '#first-steps'), (7, 'https://example.org'), (8, 'Guide.md')])
            self.assertEqual(resolve(root, doc, '#first-steps'), doc)
            for bad in ('guide.md', 'missing.md', '#missing', '../outside'):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    resolve(root, doc, bad)
