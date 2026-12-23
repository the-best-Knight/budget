"""The domain layer: business rules as plain Python, grouped by context.

Nothing in this package may import FastAPI, Pydantic, sqlite3, sqlcipher3 or app.db, or read
the environment. tests/domain/test_architecture.py enforces it. See CLAUDE.md, "Domain-driven design"."""
