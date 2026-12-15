"""Extract section-aware, overlapping chunks from PDF pages."""

import os
import re
from collections import Counter

from pypdf import PdfReader


TARGET_CHARS = 700
MIN_CHARS = 450
MAX_CHARS = 900
OVERLAP_CHARS = 105

_HEADING = re.compile(
    r"^\s*(?:#{1,6}\s+|\d+(?:\.\d+)*[.)]?\s+|[A-Z][A-Z\s&/-]{2,}:?\s*$|"
    r"[A-Z][a-z]+(?:\s+(?:[A-Z][a-z]+|and|or|of|to|for|in|&)){0,6}:?\s*$)"
)
_FENCE = re.compile(r"^\s*(```|~~~)")


def _blocks(text):
    """Yield (text, heading, is_code) blocks without splitting fenced code."""
    paragraphs = re.split(r"\n\s*\n", text)
    blocks = []
    current = []
    in_code = False
    fence = None
    heading = ""

    def flush():
        nonlocal current
        value = "\n\n".join(current).strip()
        if value:
            blocks.append((value, heading, in_code or "```" in value or "~~~" in value or _looks_like_code(value)))
        current = []

    for paragraph in paragraphs:
        value = paragraph.strip()
        if not value:
            continue
        first = value.splitlines()[0]
        if not in_code and _HEADING.match(first):
            flush()
            heading = first.lstrip("# ").strip().rstrip(":")
            if len(value.splitlines()) == 1:
                continue
        starts = _FENCE.match(first)
        if starts and not in_code:
            in_code = True
            fence = starts.group(1)
            if any(line.strip().startswith(fence) for line in value.splitlines()[1:]):
                in_code = False
                fence = None
        elif in_code and (starts or any(line.strip().startswith(fence) for line in value.splitlines())):
            in_code = False
            fence = None
        current.append(value)
    flush()

    # Keep code status attached to a complete fenced block, including its fence lines.
    return blocks


def _looks_like_code(block):
    lines = [line.strip() for line in block.splitlines() if line.strip()]
    if len(lines) < 2:
        return False
    code_lines = sum(
        bool(re.search(r"(?:\b(?:print|input|range|def|return|for|while|if)\b|[=(){}\[\];])", line))
        for line in lines
    )
    return code_lines / len(lines) >= 0.55


def _split_oversized_prose(block, limit):
    """Split prose by sentences/lines; code blocks are deliberately indivisible."""
    sentences = re.split(r"(?<=[.!?])\s+|\n", block)
    result, current = [], ""
    for sentence in sentences:
        if not sentence:
            continue
        if current and len(current) + len(sentence) + 1 > limit:
            result.append(current.strip())
            current = ""
        if len(sentence) > limit:
            # Avoid cutting syntax; long prose lines are the only remaining safe boundary.
            words = sentence.split()
            part = ""
            for word in words:
                if part and len(part) + len(word) + 1 > limit:
                    result.append(part)
                    part = ""
                part = f"{part} {word}".strip()
            current = part
        else:
            current = f"{current} {sentence}".strip()
    if current:
        result.append(current)
    return result


def _page_chunks(text):
    blocks = _blocks(text)
    chunks = []
    current, heading = [], ""
    size = 0

    def emit():
        nonlocal current, size
        joined = "\n\n".join(part for part, _, _ in current).strip()
        if joined:
            chunks.append({"text": joined, "heading": heading})
        current, size = [], 0

    for block, block_heading, is_code in blocks:
        if block_heading and current:
            if all(is_overlap for _, _, is_overlap in current):
                current, size = [], 0
            else:
                emit()
        if block_heading:
            heading = block_heading
        pieces = [block] if is_code else _split_oversized_prose(block, MAX_CHARS)
        for piece in pieces:
            if current and size + len(piece) + 2 > MAX_CHARS:
                previous_text = "\n\n".join(part for part, _, _ in current)
                previous_heading = heading
                previous_was_code = _looks_like_code(current[-1][0]) or "```" in current[-1][0] or "~~~" in current[-1][0]
                emit()
                overlap = previous_text[-OVERLAP_CHARS:].strip()
                if overlap and not previous_was_code:
                    current.append((overlap, previous_heading, True))
                    size = len(overlap)
            current.append((piece, block_heading, False))
            size += len(piece) + 2
            if size >= TARGET_CHARS:
                previous_text = "\n\n".join(part for part, _, _ in current)
                previous_heading = heading
                previous_was_code = _looks_like_code(current[-1][0]) or "```" in current[-1][0] or "~~~" in current[-1][0]
                emit()
                overlap = previous_text[-OVERLAP_CHARS:].strip()
                if overlap and not previous_was_code:
                    current.append((overlap, previous_heading, True))
                    size = len(overlap)
    if current:
        emit()
    return chunks


def chunk_pdf(file_path, source_name=None):
    """Extract page-aware chunks; each chunk stays on a single PDF page."""
    reader = PdfReader(file_path, strict=False)
    filename = source_name or os.path.basename(file_path)
    extracted = []
    edge_lines = Counter()
    for page in reader.pages:
        try:
            text = page.extract_text(extraction_mode="layout") or ""
        except (TypeError, ValueError):
            text = page.extract_text() or ""
        text = (text.replace("\u00ad", "").replace("ﬁ", "fi").replace("ﬂ", "fl")
                .replace("\x00", "").replace("\r", "\n"))
        lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
        nonempty = [line for line in lines if line]
        edge_lines.update(set(nonempty[:3] + nonempty[-3:]))
        extracted.append(lines)
    repeated = {line for line, count in edge_lines.items()
                if len(reader.pages) > 1 and count >= max(2, int(len(reader.pages) * 0.6))}
    chunks = []
    path = []
    for page_num, lines in enumerate(extracted, start=1):
        # Retain empty lines because they delimit headings, lists, tables and code blocks.
        text = "\n".join("" if not line else line for line in lines if not line or line not in repeated)
        if not text.strip():
            continue
        for chunk_index, chunk in enumerate(_page_chunks(text)):
            heading = chunk.get("heading", "")
            if heading:
                numeric = re.match(r"^(\d+(?:\.\d+)*)", heading)
                if numeric:
                    depth = numeric.group(1).count(".")
                    path = path[:depth]
                    path.append(heading)
                elif heading != (path[-1] if path else None):
                    path = [heading]
            body = chunk["text"]
            chunk["section_path"] = " > ".join(path or ([heading] if heading else []))
            chunk["parent_section"] = path[-2] if len(path) > 1 else ""
            chunk["content_type"] = _content_type(body)
            chunk["chunk_index"] = chunk_index
            chunk.update(source=filename, page=page_num)
            chunks.append(chunk)
    return chunks


def _content_type(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if any(_FENCE.match(line) for line in lines) or _looks_like_code(text):
        return "code"
    if sum(bool(re.match(r"(?:[-*+]\s|\d+[.)]\s|[•▪]\s)", line)) for line in lines) >= 2:
        return "list"
    if sum(bool(re.search(r"\S\s{2,}\S", line)) or line.count("|") >= 2 for line in lines) >= 2:
        return "table"
    if sum(bool(re.search(r"[=∑∫√±≤≥→×÷^_{}]", line)) for line in lines) >= max(1, len(lines) // 2):
        return "math"
    return "prose"


def chunk_folder(folder_path):
    """Run chunk_pdf on every PDF in a folder."""
    all_chunks = []
    for filename in os.listdir(folder_path):
        if filename.lower().endswith(".pdf"):
            all_chunks.extend(chunk_pdf(os.path.join(folder_path, filename)))
    return all_chunks
