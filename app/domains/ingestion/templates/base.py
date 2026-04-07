"""ColumnDef dataclass, template registry, and template utility functions (R-ING-01)."""

import csv
import io
from dataclasses import dataclass
from typing import Callable

from app.shared.enums import TemplateType


@dataclass(frozen=True)
class ColumnDef:
    name: str
    required: bool
    data_type: str  # text, date, decimal, integer, boolean, email
    description: str
    label: str = ""                    # display header: "Contract Start Date"
                                       # if empty, auto-derived from name at
                                       # generation time: name.replace("_"," ").title()
    enum_values: tuple[str, ...] = ()  # drives dropdown validation in .xlsx
                                       # and description row in both formats
                                       # MUST be a tuple (not list) because ColumnDef is frozen=True


# Registry is populated by each template module importing and registering.
# Initialised as empty dict here; template modules fill it at import time.
TEMPLATE_REGISTRY: dict[TemplateType, tuple[list[ColumnDef], list[dict[str, str]]]] = {}

# Factories for taxonomy-driven templates. Maps TemplateType to a callable
# that accepts valid_taxonomy: dict[str, list[str]] and returns
# (columns, examples). Queried at request time after fetching taxonomy from DB.
TAXONOMY_TEMPLATE_FACTORIES: dict[
    TemplateType,
    Callable[[dict[str, list[str]]], tuple[list[ColumnDef], list[dict[str, str]]]],
] = {}


def generate_template_csv(
    template_type: TemplateType,
    *,
    columns: list[ColumnDef] | None = None,
    examples: list[dict[str, str]] | None = None,
) -> str:
    """Generate a CSV string with headers, column descriptions, and example rows.

    First row after headers contains descriptions explaining valid values
    (prefixed with # to indicate it's a comment row that should be deleted
    before uploading).

    If col.enum_values is non-empty, appends "Valid values: ..." to the
    description so the CSV version is also self-documenting.

    Pass columns/examples directly for taxonomy-driven templates (fetched from DB
    by the caller before invoking this function).
    """
    if columns is None or examples is None:
        columns, examples = TEMPLATE_REGISTRY[template_type]
    output = io.StringIO()
    fieldnames = [c.name for c in columns]
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()

    # Description row with valid value hints
    desc_row = {}
    for col in columns:
        required = "REQUIRED" if col.required else "optional"
        desc = f"# [{required}] {col.description}"
        if col.enum_values:
            desc += f" Valid values: {', '.join(col.enum_values)}"
        desc_row[col.name] = desc
    writer.writerow(desc_row)

    for example in examples:
        writer.writerow(example)
    return output.getvalue()


def generate_template_xlsx(
    template_type: TemplateType,
    *,
    columns: list[ColumnDef] | None = None,
    examples: list[dict[str, str]] | None = None,
) -> bytes:
    """Generate a .xlsx template with Tier 2 two-row header, dropdown validation,
    row formatting, and frozen rows for business users.

    Row structure:
      Row 1 — label row (display): what the business user reads
      Row 2 — name row (machine key): what the parser reads; hidden from users
      Row 3 — description row (hints): [REQUIRED]/[optional] inline guidance
      Row 4+ — example data rows

    Pass columns/examples directly for taxonomy-driven templates (fetched from DB
    by the caller before invoking this function).
    """
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    if columns is None or examples is None:
        columns, examples = TEMPLATE_REGISTRY[template_type]

    wb = Workbook()
    ws = wb.active
    ws.title = template_type.value

    # Hidden helper sheet for long enum lists that exceed Excel's 255-char inline
    # formula limit. Values are written as a column range and referenced by the
    # DataValidation formula1 as "Lists!$A$1:$A$N" — no char limit applies to
    # range references.
    lists_ws = wb.create_sheet(title="Lists")
    lists_ws.sheet_state = "hidden"
    lists_next_col = 1  # next available column in Lists sheet

    # Fills
    fill_required = PatternFill(start_color="FFB3B3", end_color="FFB3B3", fill_type="solid")
    fill_optional = PatternFill(start_color="E0E0E0", end_color="E0E0E0", fill_type="solid")
    fill_name_row = PatternFill(start_color="F5F5F5", end_color="F5F5F5", fill_type="solid")
    fill_desc_row = PatternFill(start_color="FFF9C4", end_color="FFF9C4", fill_type="solid")
    wrap = Alignment(wrap_text=True, vertical="top")

    for col_idx, col in enumerate(columns, start=1):
        col_letter = get_column_letter(col_idx)
        effective_label = col.label if col.label else col.name.replace("_", " ").title()

        # Row 1 — label row
        cell1 = ws.cell(row=1, column=col_idx, value=effective_label)
        cell1.font = Font(bold=True)
        cell1.fill = fill_required if col.required else fill_optional
        cell1.alignment = wrap

        # Row 2 — name row (machine key, hidden from business users)
        cell2 = ws.cell(row=2, column=col_idx, value=col.name)
        cell2.font = Font(italic=True, color="888888")
        cell2.fill = fill_name_row
        cell2.alignment = Alignment(vertical="top")

        # Row 3 — description row
        required_label = "REQUIRED" if col.required else "optional"
        desc = f"# [{required_label}] {col.description}"
        if col.enum_values:
            desc += f" Valid values: {', '.join(col.enum_values)}"
        cell3 = ws.cell(row=3, column=col_idx, value=desc)
        cell3.fill = fill_desc_row
        cell3.alignment = wrap

        # Column width
        ws.column_dimensions[col_letter].width = max(len(effective_label) + 4, 15)

        # Dropdown validation for data rows (rows 4 to 10000)
        dv_enum_vals: tuple[str, ...] | None = None
        if col.data_type == "boolean":
            # Boolean columns get TRUE/FALSE dropdown regardless of enum_values
            dv_enum_vals = ("TRUE", "FALSE")
        elif col.enum_values:
            dv_enum_vals = col.enum_values

        if dv_enum_vals is not None:
            inline_formula = '"' + ",".join(dv_enum_vals) + '"'
            if len(inline_formula) <= 255:
                # Short list — use inline formula directly
                formula1 = inline_formula
            else:
                # Long list — write values to the hidden Lists sheet and reference
                # the range. Range references have no character limit in Excel.
                lists_col_letter = get_column_letter(lists_next_col)
                for row_i, val in enumerate(dv_enum_vals, start=1):
                    lists_ws.cell(row=row_i, column=lists_next_col, value=val)
                formula1 = f"Lists!${lists_col_letter}$1:${lists_col_letter}${len(dv_enum_vals)}"
                lists_next_col += 1

            dv = DataValidation(
                type="list",
                formula1=formula1,
                allow_blank=not col.required,
            )
            dv.sqref = f"{col_letter}4:{col_letter}10000"
            ws.add_data_validation(dv)

    # Hide Row 2 — machine key row is invisible to business users;
    # the parser still reads it via openpyxl.
    ws.row_dimensions[2].hidden = True

    # Freeze panes at A4 — rows 1-3 stay visible while scrolling
    ws.freeze_panes = "A4"

    # Write example rows starting at Row 4
    top_align = Alignment(vertical="top")
    for row_idx, example in enumerate(examples, start=4):
        for col_idx, col in enumerate(columns, start=1):
            cell = ws.cell(row=row_idx, column=col_idx, value=example.get(col.name, ""))
            cell.alignment = top_align

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def get_template_headers(template_type: TemplateType) -> list[str]:
    """Return column names for a template type."""
    columns, _ = TEMPLATE_REGISTRY[template_type]
    return [c.name for c in columns]


def get_required_columns(template_type: TemplateType) -> set[str]:
    """Return the set of required column names."""
    columns, _ = TEMPLATE_REGISTRY[template_type]
    return {c.name for c in columns if c.required}


def get_column_defs(template_type: TemplateType) -> list[ColumnDef]:
    """Return column definitions for a template type."""
    columns, _ = TEMPLATE_REGISTRY[template_type]
    return columns
