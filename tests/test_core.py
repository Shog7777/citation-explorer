import os
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core

REFERENCES = [
    'K. He, X. Zhang, S. Ren, and J. Sun, "Deep residual learning for image recognition," in Proc. CVPR, 2016.',
    'D. Kingma and J. Ba, "Adam: A method for stochastic optimization," in Proc. ICLR, 2015.',
    'A. Vaswani et al., "Attention is all you need," in Proc. NeurIPS, 2017.',
]
APA = [
    "He, K., Zhang, X., Ren, S., & Sun, J. (2016). Deep residual learning for image recognition. CVPR.",
    "Kingma, D., & Ba, J. (2015). Adam: A method for stochastic optimization. ICLR.",
    "Vaswani, A. (2017). Attention is all you need. NeurIPS.",
]
BODY = [
    ("Chapter 1 Introduction", 1),
    ("1.1 Background", 2),
    ("Residual networks are widely used [1]. They are trained with Adam [2].", 0),
    ("Chapter 2 Literature Review", 1),
    ("2.1 Related Work", 2),
    ("Attention models replaced recurrence [3], and builds on residual links [1-2].", 0),
]
APA_BODY = [
    ("Chapter 1 Introduction", 1),
    ("1.1 Background", 2),
    ("Residual networks are widely used (He et al., 2016). Kingma and Ba (2015) proposed Adam.", 0),
    ("Chapter 2 Literature Review", 1),
    ("2.1 Related Work", 2),
    ("Attention replaced recurrence (Vaswani, 2017; He et al., 2016).", 0),
]


class Files(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.folder.cleanup()

    def path(self, name):
        return os.path.join(self.folder.name, name)

    def text_file(self, name, body, references, markdown=False, title="References"):
        rows = []
        for text, level in body:
            rows += [("#" * level + " " if markdown and level else "") + text, ""]
        rows += [("# " if markdown else "") + title] + references
        with open(self.path(name), "w", encoding="utf-8") as file:
            file.write("\n".join(rows))
        return self.path(name)

    def word_file(self, body, references, styled=True, auto=False):
        import docx
        document = docx.Document()
        for text, level in body:
            if level and styled:
                document.add_heading(text, level)
            else:
                document.add_paragraph(text)
        document.add_paragraph("References")
        for i, reference in enumerate(references, 1):
            if auto:
                document.add_paragraph(reference, style="List Number")
            else:
                document.add_paragraph(f"[{i}] {reference}")
        document.save(self.path("report.docx"))
        return self.path("report.docx")

    def check_three(self, path, style="numbered"):
        report = core.load_report(path)
        self.assertEqual(report["style"], style)
        self.assertEqual(len(report["references"]), 3)
        rows = core.overview(report)
        self.assertEqual([r["count"] for r in rows], [2, 2, 1] if style == "numbered" else [2, 1, 1])
        self.assertIn("1.1 Background", rows[0]["places"][0])
        self.assertIn("2.1 Related Work", rows[0]["places"][1])
        self.assertEqual(rows[0]["title"].lower(), "deep residual learning for image recognition")
        return report

    def numbered(self):
        return [f"[{i}] {r}" for i, r in enumerate(REFERENCES, 1)]

    def test_word_with_heading_styles(self):
        self.check_three(self.word_file(BODY, REFERENCES))

    def test_word_without_styles_and_automatic_numbering(self):
        self.check_three(self.word_file(BODY, REFERENCES, styled=False, auto=True))

    def test_plain_text(self):
        self.check_three(self.text_file("a.txt", BODY, self.numbered()))

    def test_markdown_with_arabic_reference_heading(self):
        self.check_three(self.text_file("a.md", BODY, self.numbered(), markdown=True, title="المراجع"))

    def test_apa_style(self):
        report = self.check_three(self.text_file("apa.txt", APA_BODY, APA), style="apa")
        self.assertIn("He et al., 2016", report["citations"][1][0]["marks"][0])

    def test_open_document(self):
        space = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
        parts = [f'<t:h t:outline-level="{level}">{text}</t:h>' if level else f"<t:p>{text}</t:p>"
                 for text, level in BODY]
        parts += ["<t:p>References</t:p>"] + [f"<t:p>{r.replace(chr(34), '&quot;')}</t:p>" for r in self.numbered()]
        with zipfile.ZipFile(self.path("a.odt"), "w") as archive:
            archive.writestr("content.xml", f'<doc xmlns:t="{space}">{"".join(parts)}</doc>')
        self.check_three(self.path("a.odt"))

    def test_pdf(self):
        import pymupdf
        pdf = pymupdf.open()
        page = pdf.new_page()
        y = 60
        for text in [t for t, level in BODY] + ["References"] + self.numbered():
            page.insert_text((40, y), text.replace('"', "'"), fontsize=8)
            y += 30
        pdf.save(self.path("a.pdf"))
        pdf.close()
        report = core.load_report(self.path("a.pdf"))
        self.assertEqual(len(report["references"]), 3)
        self.assertEqual(sorted(report["citations"]), [1, 2, 3])

    def test_checks(self):
        references = self.numbered() + [f"[4] {REFERENCES[0]}"]
        body = BODY + [("A missing one is cited here [6].", 0)]
        result = core.checks(core.load_report(self.text_file("c.txt", body, references)))
        self.assertEqual(result["uncited"], [4])
        self.assertEqual(result["missing"], [6])
        self.assertEqual(result["duplicates"], [[1, 4]])

    def test_explain_without_network(self):
        report = core.load_report(self.text_file("e.txt", BODY, self.numbered()))
        paper = {"title": "Deep residual learning", "year": 2016, "url": "",
                 "abstract": "Residual networks are easier to optimize. They gain accuracy from depth."}
        result = core.explain(report, 1, lambda reference: paper)
        self.assertTrue(result["summary"])
        self.assertEqual(result["places"][0]["marks"], ["[1]"])
        self.assertIn("residual", result["places"][0]["shared_words"])

    def test_clear_errors(self):
        for name, content in [("x.doc", "abc"), ("x.xyz", "abc"), ("x.txt", ""),
                              ("y.txt", "A long paragraph of text without any list of sources at all, none."),
                              ("bad.docx", "not a real word file but long enough to be read")]:
            with open(self.path(name), "w", encoding="utf-8") as file:
                file.write(content)
            with self.assertRaises(ValueError, msg=name):
                core.load_report(self.path(name))


if __name__ == "__main__":
    unittest.main()
