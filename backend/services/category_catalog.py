"""Stable category identifiers keep archived and renamed categories in reports."""

from uuid import uuid4

from sqlalchemy import insert, select, update
from sqlalchemy.engine import Engine

from backend.api.analytics_schemas import NewCategory
from backend.services.ledger import LedgerError, now
from backend.storage.database import immediate_transaction
from backend.storage.ledger import categories


def read_categories(connection):
    return {
        row.code: row
        for row in connection.execute(
            select(categories).order_by(
                categories.c.kind, categories.c.name, categories.c.code
            )
        ).mappings()
    }


def require_category(connection, code):
    row = (
        connection.execute(select(categories).where(categories.c.code == code))
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise LedgerError("category_not_found", 404)
    return row


def create_category(engine: Engine, payload: NewCategory):
    with immediate_transaction(engine) as connection:
        if (payload.kind == "income") != (payload.income_source is not None):
            raise LedgerError("category_source_mismatch")
        if payload.parent_code is not None:
            parent = require_category(connection, payload.parent_code)
            if parent.archived_at or parent.kind != payload.kind:
                raise LedgerError("invalid_category_parent")
        # Parents are assigned only at insertion, so a cycle cannot be introduced.
        code = f"custom_{uuid4().hex}"
        connection.execute(insert(categories).values(code=code, **payload.model_dump()))
        return require_category(connection, code)


def change_category(engine: Engine, code: str, *, name: str | None = None):
    with immediate_transaction(engine) as connection:
        row = require_category(connection, code)
        if name is not None:
            changes = {"name": name}
        elif row.archived_at:
            return row
        else:
            changes = {"archived_at": now()}
        connection.execute(
            update(categories).where(categories.c.code == code).values(**changes)
        )
        return require_category(connection, code)


def ancestors(catalog, code):
    while code is not None:
        yield code
        code = catalog[code].parent_code if code in catalog else None
