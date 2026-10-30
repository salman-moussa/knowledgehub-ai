"""Format extractors (Lab 03, steps 1-2; prompt F1). Real corpus files where they exist."""

from pathlib import Path

import pytest

from app.config import REPO_ROOT, get_settings
from app.services.ingestion.extract import ExtractionError, extract

CORPUS = REPO_ROOT / "data" / "corpus" / "meridian"


def extraction_error(path: Path) -> ExtractionError:
    with pytest.raises(ExtractionError) as info:
        extract(path)
    return info.value


def test_pdf_text_layer_extracted_per_page() -> None:
    doc = extract(CORPUS / "products" / "HX-200_respirator_manual.pdf")
    assert doc.mime_type == "application/pdf"
    assert doc.page_count == 24
    assert [b.page for b in doc.blocks] == list(range(1, 25))
    assert "6.1 Cartridge replacement" in doc.blocks[11].text  # page 12


def test_scanned_pdf_raises_no_text_layer() -> None:
    err = extraction_error(CORPUS / "_traps" / "scanned_delivery_note.pdf")
    assert err.code == "no_text_layer"
    assert "scanned" in err.message and "OCR is not supported" in err.message


def test_corrupted_pdf_raises_parse_error() -> None:
    err = extraction_error(CORPUS / "_traps" / "corrupted_file.pdf")
    assert err.code == "parse_error"
    assert str(CORPUS) not in err.message  # no server paths in messages


def test_docx_headings_become_hash_lines() -> None:
    doc = extract(CORPUS / "hr" / "leave_policy_2026.docx")
    [block] = doc.blocks
    assert (block.page, doc.page_count) == (None, None)
    lines = block.text.split("\n")
    assert "# 3 Annual leave" in lines
    assert "## 3.4 Carry-over" in lines


def test_docx_table_rows_joined_with_pipes() -> None:
    [block] = extract(CORPUS / "hr" / "leave_policy_2026.docx").blocks
    lines = block.text.split("\n")
    assert "Years of continuous service | Annual leave days" in lines
    assert "Less than 5 years | 25" in lines


def test_txt_utf8_bom_is_removed(tmp_path: Path) -> None:
    path = tmp_path / "note.txt"
    path.write_bytes("﻿Wear the mask.\n".encode())
    [block] = extract(path).blocks
    assert block.text == "Wear the mask.\n"
    assert block.page is None


def test_csv_rows_become_atomic_blocks() -> None:
    doc = extract(CORPUS / "products" / "product_catalog_2026.csv")
    assert len(doc.blocks) == 60
    assert all(b.atomic and b.page is None for b in doc.blocks)
    assert [b.meta["row"] for b in doc.blocks] == list(range(1, 61))
    first = doc.blocks[0].text.split("\n")
    assert first[:2] == ["sku: HX-200", "name: HX-200 Half-Mask Respirator"]


def test_unsupported_extension_raises(tmp_path: Path) -> None:
    path = tmp_path / "prices.xlsx"
    path.write_bytes(b"not really a spreadsheet")
    assert extraction_error(path).code == "unsupported_type"


def test_file_over_size_limit_raises_too_large(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "max_upload_mb", 0)
    assert extraction_error(CORPUS / "hr" / "remote_work_policy.txt").code == "too_large"
