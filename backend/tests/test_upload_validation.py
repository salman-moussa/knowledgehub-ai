"""Upload guards (Lab 09 step 4): size, type by magic bytes, and a safe display name. No database, no network."""

import io
import zipfile

import pytest

from app.services.security.guards import UploadRejected, sanitize_filename, validate_upload

MAX_MB = 20
PDF = b"%PDF-1.7\n1 0 obj << /Type /Catalog >> endobj\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def zip_bytes(*names: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name in names:
            archive.writestr(name, "<xml/>")
    return buffer.getvalue()


def rejected(filename: str, data: bytes) -> UploadRejected:
    with pytest.raises(UploadRejected) as caught:
        validate_upload(filename, data, MAX_MB)
    return caught.value


def test_too_large_is_413() -> None:
    error = rejected("big.pdf", PDF + b"0" * (21 * 1024 * 1024))
    assert (error.status, error.code) == (413, "too_large")


def test_empty_file_is_400() -> None:
    error = rejected("empty.txt", b"")
    assert (error.status, error.code) == (400, "empty_file")


def test_png_named_pdf_is_415() -> None:
    error = rejected("fake.pdf", PNG)
    assert (error.status, error.code, error.message) == (
        415, "type_mismatch", "The file content does not match its extension.")


def test_zip_without_word_document_named_docx_is_415() -> None:
    error = rejected("x.docx", zip_bytes("readme.txt"))
    assert (error.status, error.code) == (415, "type_mismatch")


def test_unsupported_extension_is_415() -> None:
    error = rejected("setup.exe", b"MZ\x90\x00")
    assert (error.status, error.code) == (415, "unsupported_type")


def test_text_with_nul_byte_is_415() -> None:
    error = rejected("notes.txt", b"looks like text\x00but is binary")
    assert (error.status, error.code) == (415, "type_mismatch")


def test_valid_files_are_accepted() -> None:
    docx = zip_bytes("[Content_Types].xml", "word/document.xml")
    checked = {
        name: validate_upload(name, data, MAX_MB)
        for name, data in [("manual.pdf", PDF), ("spec.docx", docx), ("notes.txt", "﻿Café notes".encode()),
                           ("sites.csv", b"site,hours\nRotterdam,06-22\n")]
    }
    assert [(c.filename, c.extension, c.mime_type) for c in checked.values()] == [
        ("manual.pdf", ".pdf", "application/pdf"),
        ("spec.docx", ".docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        ("notes.txt", ".txt", "text/plain"),
        ("sites.csv", ".csv", "text/csv"),
    ]


def test_unix_path_is_removed() -> None:
    assert sanitize_filename("../../etc/passwd.txt") == "passwd.txt"


def test_windows_path_is_removed() -> None:
    assert sanitize_filename("..\\..\\boot.ini.txt") == "boot.ini.txt"


def test_hidden_file_name_is_rejected() -> None:
    with pytest.raises(UploadRejected) as caught:
        sanitize_filename(".env")
    assert (caught.value.status, caught.value.code) == (400, "bad_filename")


def test_unsafe_characters_replaced_and_length_capped() -> None:
    assert sanitize_filename("Q3 report <final>.PDF") == "Q3 report _final_.pdf"
    assert sanitize_filename("ＴＬ－55 manual.pdf") == "TL-55 manual.pdf"  # NFKC turns full-width letters into ASCII
    assert sanitize_filename("a" * 300 + ".txt") == "a" * 100 + ".txt"
