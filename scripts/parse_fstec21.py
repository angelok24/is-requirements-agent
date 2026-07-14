"""
Parse FSTEC Order 21 PDF.
Extracts security measures table from the section
"СОСТАВ И СОДЕРЖАНИЕ МЕР ПО ОБЕСПЕЧЕНИЮ БЕЗОПАСНОСТИ ПЕРСОНАЛЬНЫХ ДАННЫХ"
and saves to docs/outputJSON/fstec_21.json
"""

import json
import re
import sys
from pathlib import Path

import pdfplumber

PDF_PATH = r"D:\Университет\Университет\Курсач ИИ\ИСПДН\Приказ_ФСТЭК _21.pdf"
OUTPUT_PATH = Path(__file__).parent.parent / "docs" / "outputJSON" / "fstec_21.json"

# ИАФ.1, УПД.12, ЗСВ.3, etc.
MEASURE_CODE_RE = re.compile(r"^([А-ЯЁ]{2,5})\.\d+$")
# Captures abbreviation in parentheses at end: "... (ИАФ)"
GROUP_ABBR_RE = re.compile(r"\(([А-ЯЁ]{2,5})\)\s*$")
# Roman numeral section prefix: "I. ", "XIV. "
ROMAN_PREFIX_RE = re.compile(r"^[IVXLCM]+\.\s+")

TABLE_SETTINGS = {
    "vertical_strategy": "lines",
    "horizontal_strategy": "lines",
}


def clean(cell) -> str:
    if cell is None:
        return ""
    return " ".join(str(cell).split())


def has_plus(val: str) -> bool:
    return "+" in val


def is_table_header(cells: list[str]) -> bool:
    joined = " ".join(cells).lower()
    return any(kw in joined for kw in ("обозначение", "содержание мер", "уровень защищ"))


def extract_group_header(cells: list[str]) -> tuple[str | None, str | None]:
    """
    Return (group_code, group_name) if this row is a group section header.
    Group headers look like: "I. Идентификация и аутентификация... (ИАФ)"
    pdfplumber often repeats the text across all cells for merged-cell rows.
    """
    non_empty = [c for c in cells if c]
    if not non_empty:
        return None, None

    # Deduplicate repeated merged-cell text
    unique = list(dict.fromkeys(non_empty))
    text = " ".join(unique)

    abbr_match = GROUP_ABBR_RE.search(text)
    if not abbr_match:
        return None, None

    # Must start with a roman numeral OR be a single unique value (fully merged row)
    if not (ROMAN_PREFIX_RE.match(text) or len(unique) == 1):
        return None, None

    group_code = abbr_match.group(1)
    name_part = text[: text.rfind("(")].strip().rstrip(".")
    group_name = ROMAN_PREFIX_RE.sub("", name_part).strip()
    return group_code, group_name


def parse_measure_row(
    cells: list[str], group_code: str | None, group_name: str | None
) -> dict | None:
    """
    Parse a data row. Expected column layout:
      [code, description, УЗ-4, УЗ-3, УЗ-2, УЗ-1]
    Returns measure dict or None if the row is not a measure row.
    """
    if not cells or not cells[0]:
        return None

    code = cells[0]
    m = MEASURE_CODE_RE.match(code)
    if not m:
        return None

    if len(cells) < 6:
        return None

    desc = cells[1]
    uz4 = has_plus(cells[2])
    uz3 = has_plus(cells[3])
    uz2 = has_plus(cells[4])
    uz1 = has_plus(cells[5])

    return {
        "code": code,
        "group": m.group(1),
        "group_name": group_name or "",
        "description": desc,
        "levels": {"УЗ-4": uz4, "УЗ-3": uz3, "УЗ-2": uz2, "УЗ-1": uz1},
    }


def main() -> None:
    measures: list[dict] = []
    current_group_code: str | None = None
    current_group_name: str | None = None
    in_section = False
    last_measure: dict | None = None

    print(f"Reading: {PDF_PATH}", file=sys.stderr)

    with pdfplumber.open(PDF_PATH) as pdf:
        print(f"Total pages: {len(pdf.pages)}", file=sys.stderr)

        for page_num, page in enumerate(pdf.pages, 1):
            text = page.extract_text() or ""

            # --- DEBUG: pages 6-15 ---
            if 6 <= page_num <= 15:
                table_count = len(page.extract_tables())
                print(f"\n{'='*60}", file=sys.stderr)
                print(f"PAGE {page_num} | tables found: {table_count}", file=sys.stderr)
                print(f"--- extract_text() ---", file=sys.stderr)
                print(text if text else "<empty>", file=sys.stderr)
            # --- END DEBUG ---

            if not in_section:
                if re.search(r"СОСТАВ И СОДЕРЖАНИЕ МЕР", text):
                    in_section = True
                    print(f"Section found on page {page_num}", file=sys.stderr)

            if not in_section:
                continue

            tables = page.extract_tables(TABLE_SETTINGS)
            # Fallback: try default extraction if lines strategy finds nothing
            if not tables:
                tables = page.extract_tables()

            for table in tables:
                for row in table:
                    if not row:
                        continue
                    cells = [clean(c) for c in row]

                    if is_table_header(cells):
                        continue

                    gc, gn = extract_group_header(cells)
                    if gc:
                        current_group_code = gc
                        current_group_name = gn
                        print(f"  [{gc}] {gn}", file=sys.stderr)
                        last_measure = None
                        continue

                    measure = parse_measure_row(cells, current_group_code, current_group_name)
                    if measure:
                        measures.append(measure)
                        last_measure = measure
                        continue

                    # Continuation row: no code, but description text present —
                    # append to previous measure's description
                    if (
                        last_measure is not None
                        and not cells[0]
                        and len(cells) > 1
                        and cells[1]
                    ):
                        last_measure["description"] += " " + cells[1]

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(measures, f, ensure_ascii=False, indent=2)

    groups = {m["group"] for m in measures}
    print(f"\n✓ {len(measures)} мер, {len(groups)} групп → {OUTPUT_PATH}")
    for g in sorted(groups):
        count = sum(1 for m in measures if m["group"] == g)
        print(f"   {g}: {count}")


if __name__ == "__main__":
    main()
