# Financial Commodities Market Intelligence - Backend

FastAPI-based backend for managing vendor product intelligence, subscriptions, contracts, and cost optimization in the commodities market.

## Tech Stack

- **Framework:** FastAPI (Python 3.11+)
- **Database:** PostgreSQL with SQLAlchemy 2.0 (async)
- **Validation:** Pydantic v2
- **Migrations:** Alembic
- **Architecture:** Domain-driven design with repository pattern

## Quick Start

```bash
# Install dependencies
pip install -r requirements.txt

# Run database migrations
alembic upgrade head

# Start development server
uvicorn app.main:app --reload
```

## Project Structure

```
backend/
├── app/
│   ├── domains/          # Domain-specific modules
│   │   ├── vendors/      # Vendor & product management
│   │   ├── contracts/    # Contracts & subscriptions
│   │   ├── costs/        # Cost analysis & optimization
│   │   ├── overlaps/     # Product overlap detection
│   │   ├── portfolio_insights/  # Dashboard: risk scores, concentration,
│   │   │                        # embeddedness, clusters, insights engine
│   │   └── ...
│   ├── core/            # Core functionality (auth, database, config)
│   ├── shared/          # Shared models, schemas, enums
│   └── main.py          # FastAPI application entry point
├── migrations/          # Alembic database migrations
├── scripts/             # Seed scripts (seed_test_data.py, seed_load_test.py,
│                        # benchmark_endpoints.py)
└── tests/              # Test suite
```

## For Developers / Claude Code

### 📖 Before Making Data Model Changes

**Read [CLAUDE.md](CLAUDE.md) first** - it contains:
- Architecture patterns and conventions
- Quick reference for adding/modifying fields
- Decision tree for choosing the right pattern
- Examples with real code references

### Common Tasks

```bash
# Create a new migration
alembic revision --autogenerate -m "description"

# Apply migrations
alembic upgrade head

# Rollback one migration
alembic downgrade -1

# Run tests
pytest

# Format code
black .
ruff check .
```

### Key Patterns

**Hybrid Properties** - For denormalized fields from relationships:
```python
@hybrid_property
def vendor_name(self) -> str | None:
    return self.vendor.vendor_name if self.vendor else None
```

**Service-Layer Calculations** - For aggregations and complex logic:
```python
async def get_vendor_enrichment(session, vendor_id, tenant_id):
    # SQL aggregations for counts, sums, etc.
    ...
```

See [CLAUDE.md](CLAUDE.md) for detailed patterns and examples.

## API Documentation

Once the server is running, visit:
- **Interactive API docs:** http://localhost:8000/docs
- **Alternative docs:** http://localhost:8000/redoc

## Environment Variables

Copy `.env.example` to `.env` and configure:
```bash
DATABASE_URL=postgresql+asyncpg://user:password@localhost:5432/dbname
APP_SECRET_KEY=your-secret-key
JWT_SECRET_KEY=your-jwt-secret
```

## Database Migrations

All schema changes must go through Alembic migrations:

```bash
# Auto-generate migration from model changes
alembic revision --autogenerate -m "add new field"

# Review the generated migration file before applying
# migrations/versions/xxxx_add_new_field.py

# Apply the migration
alembic upgrade head
```

**Important:** Always review auto-generated migrations before running them!

## Testing

```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=app

# Run specific test file
pytest tests/test_vendors.py
```

## Architecture Highlights

- **Async/Await:** All database operations use async SQLAlchemy
- **Soft Deletes:** Records marked with `deleted_at` instead of hard deletion
- **Tenant Scoping:** Multi-tenant with Row-Level Security (RLS)
- **Eager Loading:** All relationships use `lazy="selectin"` for async compatibility
- **Denormalization:** Hybrid properties provide efficient API responses without duplicating data

For detailed architecture documentation, see [CLAUDE.md](CLAUDE.md).

---

**Documentation:**
- [Development Guidelines](CLAUDE.md) - Patterns, conventions, and how-to guides
- [API Docs](http://localhost:8000/docs) - Interactive API documentation
- [Alembic Docs](https://alembic.sqlalchemy.org/) - Migration system documentation
