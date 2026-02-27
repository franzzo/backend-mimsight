"""File parsing logic for ingestion uploads (CSV and xlsx)."""

import csv
import hashlib
import io


def parse_upload_bytes(content: bytes) -> tuple[list[dict[str, str]], str]:
    """Parse uploaded file bytes (xlsx or CSV) into a list of row dicts and compute file hash.

    Detects file format via magic bytes — NOT filename, which can be spoofed:
      xlsx: content[:4] == b'PK\\x03\\x04'  (xlsx is a ZIP archive)
      All other content: treated as CSV

    Returns:
        (rows, file_hash) where rows is a list of dicts with stripped values
        and file_hash is the SHA-256 hex digest.
    """
    file_hash = hashlib.sha256(content).hexdigest()

    if content[:4] == b"PK\x03\x04":
        rows = _parse_xlsx(content)
    else:
        rows = _parse_csv(content)

    return rows, file_hash


def _parse_xlsx(content: bytes) -> list[dict[str, str]]:
    """Parse xlsx bytes into row dicts.

    Row layout (Tier 2 two-row header):
      Row 1 (index 0) — label row (display headers, ignored by parser)
      Row 2 (index 1) — name row (machine keys, used as dict keys)
      Row 3 (index 2) — description row (hints, skipped)
      Row 4+ (index 3+) — data rows
    """
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    ws = wb.active

    all_rows = list(ws.iter_rows(values_only=True))

    if len(all_rows) < 2:
        return []

    # Row index 1 (0-based) = Row 2 in Excel = machine key row
    headers = [
        str(h).strip() if h is not None else ""
        for h in all_rows[1]
    ]

    # Row index 3 onwards = data rows (Row 4+ in Excel),
    # skipping label row, name row, and description row.
    data_rows = all_rows[3:]

    rows: list[dict[str, str]] = []
    for raw_row in data_rows:
        row_dict: dict[str, str] = {}
        for i, header in enumerate(headers):
            if not header:
                continue
            value = raw_row[i] if i < len(raw_row) else None
            row_dict[header] = str(value).strip() if value is not None else ""
        # Skip completely empty rows
        if any(v for v in row_dict.values()):
            rows.append(row_dict)

    return rows


def _normalize_header(h: str) -> str:
    """Normalize a display header to a machine key.

    'Contract Start Date' -> 'contract_start_date'
    """
    return h.strip().lower().replace(" ", "_").replace("-", "_")


def _is_snake_case(s: str) -> bool:
    """Return True if s is empty or looks like a snake_case machine key (no spaces, lowercase)."""
    s = s.strip()
    return not s or (s == s.lower() and " " not in s)


def _is_description_row(row: list[str]) -> bool:
    """Return True if a row appears to be a template description row rather than data.

    Description rows in our generated templates contain natural-language hints
    (e.g. "Must match an existing vendor", "YYYY-MM-DD or blank") — the majority
    of non-empty cells contain at least one space character.  Data rows mostly
    contain atomic values (dates, enums, numbers, UUIDs) without spaces.

    Threshold: >50% of non-empty cells must contain a space.
    """
    non_empty = [cell.strip() for cell in row if cell.strip()]
    if not non_empty:
        return False
    cells_with_spaces = sum(1 for cell in non_empty if " " in cell)
    return cells_with_spaces / len(non_empty) > 0.5


def _parse_csv(content: bytes) -> list[dict[str, str]]:
    """Parse CSV bytes into row dicts, handling both Tier 1 and Tier 2 formats.

    Tier 2 detection: if the second row (index 1) of raw csv.reader output
    looks like snake_case machine keys (all cells either empty or match
    pattern: no spaces, lowercase), treat as Tier 2:
      headers = row[1]  (machine key row)
      data rows start at row[3]  (skip label + name + description rows)

    Otherwise fall back to Tier 1:
      headers = row[0] normalized with _normalize_header()
      data rows start at row[2]  if row[1] looks like a description row
      data rows start at row[1]  if row[1] is the first real data row
                                  (hand-crafted CSV with no description row)
    """
    # Handle BOM (common in Excel-exported CSVs)
    text = content.decode("utf-8-sig")
    all_rows = list(csv.reader(io.StringIO(text)))

    if not all_rows:
        return []

    # Tier 2 detection: check row[1] for snake_case machine keys
    is_tier2 = False
    if len(all_rows) > 1:
        row1 = all_rows[1]
        is_tier2 = (
            any(cell.strip() for cell in row1)  # at least one non-empty cell
            and all(_is_snake_case(cell) for cell in row1)
        )

    if is_tier2:
        headers = [h.strip() for h in all_rows[1]]
        data_rows = all_rows[3:]  # skip label + name + description rows
    else:
        headers = [_normalize_header(h) for h in all_rows[0]]
        # Only skip row[1] when it looks like our generated template description
        # row (majority of non-empty cells contain spaces).  Hand-crafted CSVs
        # without a description row must NOT lose their first data row.
        if len(all_rows) > 1 and _is_description_row(all_rows[1]):
            data_rows = all_rows[2:]
        else:
            data_rows = all_rows[1:]

    rows: list[dict[str, str]] = []
    for raw_row in data_rows:
        row_dict: dict[str, str] = {}
        for i, header in enumerate(headers):
            if not header:
                continue
            value = raw_row[i].strip() if i < len(raw_row) else ""
            row_dict[header] = value
        # Skip completely empty rows
        if any(v for v in row_dict.values()):
            rows.append(row_dict)

    return rows


def validate_headers(
    actual_headers: list[str],
    expected_headers: list[str],
    required_headers: set[str],
) -> list[str]:
    """Validate upload headers against expected template.

    Returns list of error messages (empty if valid).
    Works for both xlsx (name-keyed dicts from _parse_xlsx) and CSV
    (name-keyed dicts from _parse_csv Tier 1 or Tier 2).
    """
    errors: list[str] = []
    actual_lower = {h.strip().lower() for h in actual_headers if h}
    required_lower = {h.lower() for h in required_headers}

    missing = required_lower - actual_lower
    if missing:
        errors.append(f"Missing required columns: {', '.join(sorted(missing))}")

    return errors
