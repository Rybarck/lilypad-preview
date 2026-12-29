"""Bounded extraction of text from local, untrusted user-supplied files.

Offsets produced downstream refer to this extracted text, not original bytes.
No macros, external resources, or document instructions are executed.
"""
from __future__ import annotations

from io import BytesIO
from pathlib import PurePath
from zipfile import ZipFile

MAX_FILE_BYTES = 5_000_000
MAX_TEXT_BYTES = 200_000
MAX_ARCHIVE_BYTES = 10_000_000
MAX_ARCHIVE_ENTRIES = 2000
MAX_PAGES = 100


def extract_file_text(name: str, data: bytes) -> str:
    """Return bounded extracted text or raise a user-facing ValueError."""
    if (not isinstance(name, str) or not name.strip() or len(name) > 200 or
            name in (".", "..") or "/" in name or "\\" in name or
            any(ord(char) < 32 or ord(char) == 127 for char in name)):
        raise ValueError("Nome de arquivo inválido.")
    if not isinstance(data, bytes) or not data or len(data) > MAX_FILE_BYTES:
        raise ValueError("Arquivo vazio ou maior que 5 MB.")
    suffix = PurePath(name).suffix.lower()
    if suffix in (".txt", ".md", ".csv", ".tsv"):
        try:
            text = data.decode("utf-8-sig", errors="strict")
        except UnicodeDecodeError as exc:
            raise ValueError("O arquivo de texto deve estar em UTF-8.") from exc
    elif suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise ValueError("Suporte a PDF indisponível; instale o extra files.") from exc
        try:
            reader = PdfReader(BytesIO(data), strict=True)
            if reader.is_encrypted:
                raise ValueError("PDF protegido por senha não é suportado.")
            if len(reader.pages) > MAX_PAGES:
                raise ValueError("PDF excede o limite de 100 páginas.")
            parts = []
            size = 0
            for page in reader.pages:
                part = page.extract_text() or ""
                size += len(part.encode("utf-8")) + 1
                if size > MAX_TEXT_BYTES:
                    raise ValueError("Texto extraído excede 200.000 bytes.")
                parts.append(part)
            text = "\n".join(parts)
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("Não foi possível ler o PDF; verifique se está íntegro.") from exc
    elif suffix == ".docx":
        try:
            from docx import Document
            from docx.table import Table
        except ImportError as exc:
            raise ValueError("Suporte a DOCX indisponível; instale o extra files.") from exc
        try:
            with ZipFile(BytesIO(data)) as archive:
                members = archive.infolist()
                if (len(members) > MAX_ARCHIVE_ENTRIES or
                        sum(member.file_size for member in members) > MAX_ARCHIVE_BYTES or
                        any(member.flag_bits & 1 for member in members)):
                    raise ValueError("DOCX excede os limites ou está criptografado.")
            doc = Document(BytesIO(data))
            parts = []
            size = 0
            for block in doc.iter_inner_content():
                lines = (["\t".join(cell.text for cell in row.cells) for row in block.rows]
                         if isinstance(block, Table) else [block.text])
                for line in lines:
                    size += len(line.encode("utf-8")) + 1
                    if size > MAX_TEXT_BYTES:
                        raise ValueError("Texto extraído excede 200.000 bytes.")
                    parts.append(line)
            text = "\n".join(parts)
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("Não foi possível ler o DOCX; verifique se está íntegro.") from exc
    else:
        raise ValueError("Formato não suportado. Use PDF, DOCX, TXT, MD, CSV ou TSV.")
    if not text.strip():
        raise ValueError("Nenhum texto extraível encontrado; PDFs digitalizados precisam de OCR.")
    if len(text.encode("utf-8")) > MAX_TEXT_BYTES:
        raise ValueError("Texto extraído excede 200.000 bytes.")
    return text
