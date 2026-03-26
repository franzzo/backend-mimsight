# app/seeds/ — DELETED (2026-03-26)
#
# All scripts that previously lived here violated the three-tier data rule:
#
#   Tier 1  Alembic migrations    DDL + 10 bootstrap rows only
#           (p31 – p34)           roles, tenants, user_accounts
#
#   Tier 2  Ingestion pipeline    all platform catalogue data
#                                 vendors, products, taxonomy, coverage
#
#   Tier 3  scripts/seed_test_data.py   tenant-scope test/demo data
#                                       wipe-and-reseed, never touches Tier 1/2
#
# If you need to run test data: uv run python scripts/seed_test_data.py
# If you need catalogue data:   use the ingestion UI / ingestion API endpoints
# If you need a new system role: add it in a new Alembic migration (see p34)
