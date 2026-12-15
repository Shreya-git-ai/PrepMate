from ingestion import chunker


class _Page:
    def __init__(self, text):
        self.text = text

    def extract_text(self, extraction_mode=None):
        return self.text


def test_pdf_extraction_removes_repeated_headers_and_preserves_page_sections(monkeypatch, tmp_path):
    pages = [
        _Page("Course Pack\n1. Cell Structure\nCells contain membrane, cytoplasm, and organelles.\n\n1.1 Membrane Transport\nDiffusion moves particles down a concentration gradient."),
        _Page("Course Pack\n2. Cellular Respiration\nMitochondria release energy as ATP during respiration.")
    ]
    monkeypatch.setattr(chunker, "PdfReader", lambda *args, **kwargs: type("Reader", (), {"pages": pages})())
    chunks = chunker.chunk_pdf(tmp_path / "lesson.pdf")
    assert len(chunks) == 3
    assert all("Course Pack" not in chunk["text"] for chunk in chunks)
    assert chunks[1]["heading"] == "1.1 Membrane Transport"
    assert chunks[1]["section_path"] == "1. Cell Structure > 1.1 Membrane Transport"
    assert chunks[1]["parent_section"] == "1. Cell Structure"
    assert chunks[2]["page"] == 2


def test_structural_content_types_cover_lists_tables_math_and_code():
    assert chunker._content_type("- first item\n- second item") == "list"
    assert chunker._content_type("Name       Value\nAlpha      2\nBeta       3") == "table"
    assert chunker._content_type("x = 2\ny = x^2 + 1") in {"math", "code"}
    assert chunker._content_type("```py\nprint(2)\n```") == "code"
