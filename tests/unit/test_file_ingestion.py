import io
import unittest
from unittest.mock import patch

from nexus.ingestion.files import MAX_TEXT_BYTES, extract_file_text


class FileIngestionTests(unittest.TestCase):
    def test_text_formats_unicode_and_limits(self):
        for name in ("fonte.txt", "fonte.md", "fonte.csv", "fonte.tsv"):
            self.assertEqual(extract_file_text(name, b"\xef\xbb\xbfconte\xc3\xbado"), "conteúdo")
        for name, content in (("x.exe", b"x"), ("../x.txt", b"x"), ("x.txt", b"\xff"),
                              ("x.txt", b" "), ("x.txt", b"x" * (MAX_TEXT_BYTES + 1))):
            with self.subTest(name=name), self.assertRaises(ValueError):
                extract_file_text(name, content)

    def test_pdf_text_and_no_text(self):
        try:
            from pypdf import PdfWriter
            from pypdf.generic import DecodedStreamObject, NameObject, DictionaryObject
        except ImportError:
            self.skipTest("pypdf não instalado")
        writer = PdfWriter()
        page = writer.add_blank_page(width=300, height=300)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                 NameObject("/Subtype"): NameObject("/Type1"),
                                 NameObject("/BaseFont"): NameObject("/Helvetica")})
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        content = DecodedStreamObject()
        content.set_data(b"BT /F1 12 Tf 20 200 Td (Acesso requer aprovacao.) Tj ET")
        page[NameObject("/Contents")] = writer._add_object(content)
        buffer = io.BytesIO(); writer.write(buffer)
        self.assertIn("Acesso requer aprovacao.", extract_file_text("fonte.pdf", buffer.getvalue()))
        blank = PdfWriter(); blank.add_blank_page(width=100, height=100)
        buffer = io.BytesIO(); blank.write(buffer)
        with self.assertRaisesRegex(ValueError, "OCR"):
            extract_file_text("imagem.pdf", buffer.getvalue())
        with self.assertRaises(ValueError):
            extract_file_text("corrompido.pdf", b"not a pdf")
        writer.encrypt("senha"); buffer = io.BytesIO(); writer.write(buffer)
        with self.assertRaisesRegex(ValueError, "senha"):
            extract_file_text("protegido.pdf", buffer.getvalue())

    def test_docx_paragraphs_tables_and_archive_limit(self):
        try:
            from docx import Document
        except ImportError:
            self.skipTest("python-docx não instalado")
        doc = Document(); doc.add_paragraph("Entrega requer registro.")
        table = doc.add_table(rows=1, cols=2); table.cell(0, 0).text = "A"; table.cell(0, 1).text = "B"
        doc.add_paragraph("Outro parágrafo.")
        buffer = io.BytesIO(); doc.save(buffer)
        result = extract_file_text("fonte.docx", buffer.getvalue())
        self.assertEqual(result, "Entrega requer registro.\nA\tB\nOutro parágrafo.")
        with patch("nexus.ingestion.files.MAX_ARCHIVE_BYTES", 1):
            with self.assertRaises(ValueError):
                extract_file_text("fonte.docx", buffer.getvalue())
        with self.assertRaises(ValueError):
            extract_file_text("quebrado.docx", b"invalid")


if __name__ == "__main__":
    unittest.main()
