"""Unit tests for app/shared/reference_checks.py registry structure.

These tests are purely static — no DB connection required. They verify that the
_TAXONOMY_SCALAR_REFS and _TAXONOMY_ARRAY_REFS registries include the expected
entries for every taxonomy-referencing column, so the L3 deactivation guard
covers all new portfolio_insights tables (§18.8 of the plan).
"""

import pytest

from app.shared.reference_checks import _TAXONOMY_ARRAY_REFS, _TAXONOMY_SCALAR_REFS


def _table_cols(dimension: str) -> list[tuple[str, str]]:
    """Extract (tablename, column_name) pairs from a scalar-refs dimension entry."""
    return [(entry[0].__tablename__, entry[2]) for entry in _TAXONOMY_SCALAR_REFS.get(dimension, [])]


# ─── usage_contexts coverage ──────────────────────────────────────────────────

def test_usage_contexts_covers_switching_difficulty():
    assert ("vendor_switching_difficulty_conditions", "usage_context") in _table_cols("usage_contexts")


def test_usage_contexts_covers_product_embeddedness_profiles():
    assert ("product_embeddedness_profiles", "usage_context") in _table_cols("usage_contexts")


def test_usage_contexts_covers_tenant_subscription_embeddedness():
    assert ("tenant_subscription_embeddedness", "usage_context") in _table_cols("usage_contexts")


# ─── rating_levels coverage (new dimension added in p64) ──────────────────────

def test_rating_levels_key_exists():
    assert "rating_levels" in _TAXONOMY_SCALAR_REFS, (
        "rating_levels dimension missing from _TAXONOMY_SCALAR_REFS; "
        "taxonomy_rating_levels codes cannot be safely deactivated"
    )


def test_rating_levels_covers_product_embeddedness_profiles():
    cols = _table_cols("rating_levels")
    assert ("product_embeddedness_profiles", "api_integrated") in cols
    assert ("product_embeddedness_profiles", "used_in_model") in cols
    assert ("product_embeddedness_profiles", "benchmark_dependency") in cols
    assert ("product_embeddedness_profiles", "reporting_dependency") in cols


def test_rating_levels_covers_tenant_subscription_embeddedness_overrides():
    cols = _table_cols("rating_levels")
    assert ("tenant_subscription_embeddedness", "api_integrated_override") in cols
    assert ("tenant_subscription_embeddedness", "used_in_model_override") in cols
    assert ("tenant_subscription_embeddedness", "benchmark_dependency_override") in cols
    assert ("tenant_subscription_embeddedness", "reporting_dependency_override") in cols


# ─── Resolved columns must NOT be in the registry ─────────────────────────────

def test_resolved_columns_not_registered():
    """resolved_* are cached strings, not FKs — must not appear in deactivation guard."""
    all_scalar_entries = [
        (entry[0].__tablename__, entry[2])
        for entries in _TAXONOMY_SCALAR_REFS.values()
        for entry in entries
    ]
    resolved_cols = [
        "resolved_api_integrated",
        "resolved_used_in_model",
        "resolved_benchmark_dependency",
        "resolved_reporting_dependency",
    ]
    for col in resolved_cols:
        assert ("tenant_subscription_embeddedness", col) not in all_scalar_entries, (
            f"resolved column '{col}' must not be in _TAXONOMY_SCALAR_REFS — "
            "it is a cached string, not a FK to taxonomy_rating_levels"
        )


# ─── Pre-existing dimensions still intact ─────────────────────────────────────

def test_existing_dimensions_unaffected():
    assert "vendor_categories" in _TAXONOMY_SCALAR_REFS
    assert "segments" in _TAXONOMY_SCALAR_REFS
    assert "criticalities" in _TAXONOMY_SCALAR_REFS
    assert "embeddedness_indicators" in _TAXONOMY_SCALAR_REFS
    assert "delivery_methods" in _TAXONOMY_SCALAR_REFS


def test_array_refs_intact():
    assert "embeddedness_indicators" in _TAXONOMY_ARRAY_REFS
    entries = _TAXONOMY_ARRAY_REFS["embeddedness_indicators"]
    assert len(entries) > 0
    assert entries[0][0].__tablename__ == "vendor_products"
