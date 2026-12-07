from pathlib import Path
import tempfile
import unittest

from ac import records, workspace, writer
from tests.support import approved, proposal
from tests.test_records import snapshot


class Links(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temp).resolve() / "store"
        self.ctx = self.enterContext(approved(self.root))
        self.batch = proposal(self.root)
        self.card = dict(path="product/metrics.md", heading="Метрика", text="Описание")
        self.index = dict(path="product/index.md", purpose="navigation", heading="Обзор",
                          text="[Карточка](metrics.md#метрика)")
        self.batch.update(additions=[self.index, self.card], records=[], questions=[])

    def reject(self, pointer="/additions/0/text"):
        before = snapshot(self.root)
        for fn in (records.validate, writer.apply):
            with self.assertRaises(records.SchemaError) as caught:
                fn(self.ctx, self.batch)
            self.assertEqual(caught.exception.detail["pointer"], pointer)
            self.assertNotIn("private", str(caught.exception.detail))
        self.assertEqual(before, snapshot(self.root))

    def test_future_existing_same_page_and_legacy(self):
        path = self.root / self.card["path"]
        path.write_text("# Старое\n[ручная](broken.md)\n")
        (self.root / "inputs/a b.md").write_text("## **Цена** — `net_id`? ###\n## Цена — net_id?\n")
        self.batch["expected"] = workspace.revision(self.ctx)
        self.card["text"] = """[обзор](./index.md#%D0%BEбзор) [старое](#старое)
[источник](../inputs/a%20b.md#цена--net_id-1 "title")
[справка]: <../inputs/a b.md#цена--net_id>
[сайт](https://example.org/a#b) `[пример](missing.md)`
~~~
[пример](missing.md)
~~~"""
        records.validate(self.ctx, self.batch)
        writer.apply(self.ctx, self.batch)
        self.assertIn("[ручная](broken.md)", path.read_text())

    def test_wrong_anchor_in_body_despite_good_navigation(self):
        self.card["text"] = "[ошибка](index.md#обзор-1)"
        self.reject("/additions/1/text")

    def test_punctuation_keeps_word_separator_in_source_anchor(self):
        (self.root / "inputs/warehouse.md").write_text("## W2. Действующий виджет web\n")
        self.batch["expected"] = workspace.revision(self.ctx)
        self.card["text"] = "[Виджет](../inputs/warehouse.md#w2действующий-виджет-web)"
        self.reject("/additions/1/text")
        self.card["text"] = self.card["text"].replace("w2д", "w2-д")
        records.validate(self.ctx, self.batch)

    def test_setext_anchors_share_atx_numbering_and_inline_spelling(self):
        source = self.root / "inputs/warehouse.md"
        source.write_text("**Цена** — `net_id`?\n==================\n\n"
                          "## Цена — net_id?\n\nЦена —\nnet_id?\n------\n", encoding="utf-8")
        self.batch["expected"] = workspace.revision(self.ctx)
        self.card["text"] = ("[Первое](../inputs/warehouse.md#цена--net_id) "
                             "[Второе](../inputs/warehouse.md#цена--net_id-1) "
                             "[Третье](../inputs/warehouse.md#цена--net_id-2)")
        records.validate(self.ctx, self.batch)

    def test_setext_does_not_make_nonparagraph_text_linkable(self):
        source = self.root / "inputs/warehouse.md"
        source.write_text("```md\nFenced\n======\n```\n\n"
                          "    Indented code\n------\n\n"
                          "- List item\n------\n\n> Quoted\n------\n", encoding="utf-8")
        self.batch["expected"] = workspace.revision(self.ctx)
        for title in ("fenced", "indented-code", "-list-item", "-quoted"):
            with self.subTest(title=title):
                self.card["text"] = f"[Отсутствует](../inputs/warehouse.md#{title})"
                self.reject("/additions/1/text")

    def test_missing_unsafe_or_unavailable(self):
        (self.root / "private.md").write_text("# Private")
        for url in ("missing.md", "../../inputs/sources.md", "../%2e%2e/private",
                    "../private.md", "/private", "file:///private", "//private",
                    "../.analytics-context/visibility.json", "metrics.md#нет"):
            with self.subTest(url=url):
                self.index["text"] = f"[x]({url})"
                self.reject()

    def test_heading_image_reference_and_code(self):
        self.index["heading"] = "[Обзор](missing.md)"
        self.reject("/additions/0/heading")
        self.index["heading"] = "Обзор"
        self.card["text"] = "```md\n### Пример\n```"
        for text in ("![x](private.png)", "[x]: private.md", "[x](metrics.md#пример)"):
            self.index["text"] = text
            self.reject()

    def test_quotes_paragraphs_and_file_autolinks(self):
        for text in ("> [private]: ../../private.md\n> [see][private]",
                     "one `\n \n[see](private.md)\n\ntwo `",
                     "<FiLe:///private>"):
            with self.subTest(text=text):
                self.index["text"] = text
                self.reject()
        self.index["text"] = ("> ~~~md\n> [private]: ../../private.md\n> ~~~\n\n"
                              "~~~md\n> [x](private.md)\n~~~\n\n"
                              "`<file:///private>` and `example\n[x](private.md)`")
        records.validate(self.ctx, self.batch)
