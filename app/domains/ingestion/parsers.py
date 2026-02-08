"""CSV file parsing logic for ingestion uploads."""

import csv
import hashlib
import io


def parse_csv_bytes(content: bytes) -> tuple[list[dict[str, str]], str]:
    """Parse CSV file bytes into a list of row dicts and compute file hash.

    Returns:
        (rows, file_hash) where rows is a list of dicts with stripped values
        and file_hash is the SHA-256 hex digest.
    """
    file_hash = hashlib.sha256(content).hexdigest()

    # Handle BOM (common in Excel-exported CSVs)
    text = content.decode("utf-8-sig")

    reader = csv.DictReader(io.StringIO(text))
    rows: list[dict[str, str]] = []

    for row in reader:
        # Strip whitespace from keys and values; skip None keys (extra columns)
        cleaned = {
            k.strip(): (v.strip() if v else "")
            for k, v in row.items()
            if k is not None
        }
        # Skip completely empty rows
        if any(v for v in cleaned.values()):
            rows.append(cleaned)

    return rows, file_hash


def validate_headers(
    actual_headers: list[str],
    expected_headers: list[str],
    required_headers: set[str],
) -> list[str]:
    """Validate CSV headers against expected template.

    Returns list of error messages (empty if valid).
    """
    errors: list[str] = []
    actual_lower = {h.strip().lower() for h in actual_headers if h}
    required_lower = {h.lower() for h in required_headers}

    missing = required_lower - actual_lower
    if missing:
        errors.append(f"Missing required columns: {', '.join(sorted(missing))}")

    return errors
