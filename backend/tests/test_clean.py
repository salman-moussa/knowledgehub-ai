"""Cleaning rules (Lab 03, step 3). Every rule has a "must not touch" case."""

from app.services.ingestion.clean import (
    PAGE_NUMBER_LINE,
    clean_blocks,
    collapse_whitespace,
    dehyphenate,
    drop_edge_lines,
    find_repeated_edge_lines,
    normalise_unicode,
    unwrap_lines,
)
from app.services.ingestion.extract import Block


def is_page_number(line: str) -> bool:
    return bool(PAGE_NUMBER_LINE.match(line))


def test_nfkc_normalises_ligatures_and_nbsp() -> None:
    assert normalise_unicode("Replace the \ufb01lter\u00a0cartridge") == "Replace the filter cartridge"


def test_removes_soft_hyphen_and_zero_width() -> None:
    assert normalise_unicode("\ufeffmain\u00adtenance re\u200bplace\u2060") == "maintenance replace"


def test_collapse_whitespace() -> None:
    text = "  Wear   the\tmask  \n\n\n\n  Check  the seal \n"
    assert collapse_whitespace(text) == "Wear the mask\n\nCheck the seal"


def test_removes_page_number_lines_at_edges_only() -> None:
    text = "Page 3 of 24\nTable 2. Test pressures\nPressure\n250\nkPa\nEnd of table.\n- 3 -"
    cleaned = drop_edge_lines(text, is_page_number)
    # "250" in the middle of the page is table content, not a page number
    assert cleaned == "Table 2. Test pressures\nPressure\n250\nkPa\nEnd of table."
    assert drop_edge_lines("7/24\n\nIntro.\nBody.", is_page_number) == "\nIntro.\nBody."


def test_removes_repeated_headers_and_footers() -> None:
    header = "Meridian Supply Co. · HX-200 Manual · Rev C"
    first = ["Fit the mask.", "Check the seal.", "Replace the cartridges.", "Clean the face piece."]
    last = ["Read chapter 2.", "Train every year.", "Log the hours.", "Store it dry."]
    pages = [
        Block(text=f"{header}\n{a}\nSee the table.\n{b}\nMER-PRD-HX-200 · Page {n} of 24", page=n)
        for n, (a, b) in enumerate(zip(first, last, strict=True), start=1)
    ]
    cleaned = clean_blocks(pages)
    # "See the table." repeats on every page too, but not at an edge, so it stays
    assert [b.text for b in cleaned] == [f"{a}\nSee the table.\n{b}" for a, b in zip(first, last, strict=True)]
    assert find_repeated_edge_lines([b.text for b in pages[:2]]) == set()  # fewer than 3 pages: no rule


def test_dehyphenates_wrapped_words() -> None:
    assert dehyphenate("Regular main-\ntenance keeps the valve clean.") == "Regular maintenance keeps the valve clean."


def test_keeps_part_number_hyphens() -> None:
    part_number = "Used cartridges for the HX-\n200 must be bagged."
    assert dehyphenate(part_number) == part_number
    [block] = clean_blocks([Block(text="Fit the HX-200 with HX-P3 cartridges.\nA well-known rule.", page=1)])
    assert block.text == "Fit the HX-200 with HX-P3 cartridges.\nA well-known rule."


def test_unwraps_soft_line_breaks() -> None:
    text = "Breathe in gently\nand hold your breath.\nThe mask should pull\ntowards your face:\nnot away."
    expected = "Breathe in gently and hold your breath.\nThe mask should pull towards your face:\nnot away."
    assert unwrap_lines(text) == expected


def test_csv_rows_keep_newlines() -> None:
    text = "sku: HX-200\nname:  HX-200 Half-Mask Respirator\ncategory: respiratory"
    row = Block(text=text, atomic=True, meta={"row": 1})
    [cleaned] = clean_blocks([row])
    assert cleaned.text == "sku: HX-200\nname: HX-200 Half-Mask Respirator\ncategory: respiratory"
    assert cleaned.atomic and cleaned.meta == {"row": 1}
