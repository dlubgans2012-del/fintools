"""Date- and knowledge-aware historical FX rate resolution."""

import hashlib
import json
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, localcontext

from sqlalchemy import insert, select

from backend.api.fx_schemas import PolicyInput
from backend.services.ledger import LedgerError, currency_record, now
from backend.services.money import DECIMAL_CONTEXT, canonical_decimal
from backend.storage.database import immediate_transaction
from backend.storage.fx import observations, settings


def timestamp(value=None):
    if value is None:
        return now()
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            raise ValueError
        return parsed.astimezone(UTC).isoformat(timespec="microseconds")
    except (ValueError, OverflowError):
        raise LedgerError("invalid_known_at") from None


def read_policy(connection, known_at=None):
    query = select(settings).order_by(settings.c.id.desc()).limit(1)
    if known_at:
        query = query.where(settings.c.recorded_at <= known_at)
    return connection.execute(query).mappings().one()


def save_policy(engine, payload: PolicyInput):
    with immediate_transaction(engine) as connection:
        currency_record(connection, payload.base_currency, active=True)
        previous = read_policy(connection)
        changes = payload.model_dump()
        if all(previous[key] == value for key, value in changes.items()):
            return previous
        return (
            connection.execute(
                insert(settings)
                .values(**changes, recorded_at=now())
                .returning(settings)
            )
            .mappings()
            .one()
        )


def quote_view(row):
    return {
        **row,
        **{
            key: format(row[key], "f") for key in ("rate", "source_rate", "source_unit")
        },
    }


def positive_decimal(value):
    number = Decimal(canonical_decimal(value))
    if number <= 0:
        raise LedgerError("invalid_fx_rate")
    return number


def record_quote(
    connection,
    *,
    source_id,
    dataset_key,
    from_currency,
    to_currency,
    rate_date,
    source_rate,
    source_unit,
    source_label,
    quote_type,
    retrieved_at,
    manual_reason=None,
    supersedes_id=None,
    source_timezone=None,
    raw_hash=None,
):
    if from_currency == to_currency:
        raise LedgerError("fx_distinct_currencies")
    if rate_date > date.today():
        raise LedgerError("future_fx_rate")
    amount, unit = positive_decimal(source_rate), positive_decimal(source_unit)
    with localcontext(DECIMAL_CONTEXT):
        normalized = Decimal(canonical_decimal(amount / unit))

    key = {
        "source_id": source_id,
        "dataset_key": dataset_key,
        "from_currency": from_currency,
        "to_currency": to_currency,
        "rate_date": rate_date,
        "quote_type": quote_type,
    }
    latest = (
        connection.execute(
            select(observations)
            .filter_by(**key)
            .order_by(observations.c.id.desc())
            .limit(1)
        )
        .mappings()
        .one_or_none()
    )
    if quote_type == "manual":
        if (latest.id if latest else None) != supersedes_id:
            raise LedgerError("fx_version_conflict", 409)
    elif latest and latest.payload_hash == raw_hash:
        return latest
    if raw_hash is None:
        values = [
            source_id,
            dataset_key,
            from_currency,
            to_currency,
            rate_date.isoformat(),
            format(amount, "f"),
            format(unit, "f"),
            source_label,
            manual_reason,
            supersedes_id,
        ]
        raw_hash = hashlib.sha256(
            json.dumps(values, ensure_ascii=False).encode()
        ).hexdigest()
    return (
        connection.execute(
            insert(observations)
            .values(
                **key,
                rate=normalized,
                source_rate=amount,
                source_unit=unit,
                source_label=source_label,
                quality="user_provided"
                if quote_type == "manual"
                else "source_validated",
                source_timezone=source_timezone,
                retrieved_at=retrieved_at,
                recorded_at=now(),
                manual_reason=manual_reason,
                supersedes_id=latest.id if latest else None,
                payload_hash=raw_hash,
            )
            .returning(observations)
        )
        .mappings()
        .one()
    )


def add_manual(engine, payload):
    with immediate_transaction(engine) as connection:
        for code in (payload.from_currency, payload.to_currency):
            currency_record(connection, code)
        values = payload.model_dump()
        values["source_rate"] = values.pop("rate")
        dataset = " ".join(payload.source_label.casefold().split())
        if connection.scalar(
            select(observations.c.id)
            .filter_by(
                source_id="manual",
                dataset_key=dataset,
                from_currency=payload.to_currency,
                to_currency=payload.from_currency,
                rate_date=payload.rate_date,
            )
            .limit(1)
        ):
            raise LedgerError("fx_reverse_quote_exists", 409)
        return quote_view(
            record_quote(
                connection,
                **values,
                source_id="manual",
                dataset_key=dataset,
                quote_type="manual",
                retrieved_at=now(),
            )
        )


def list_quotes(engine, query):
    with engine.connect() as connection:
        select_quotes = select(observations)
        for col, value in (
            (observations.c.from_currency, query.from_currency),
            (observations.c.to_currency, query.to_currency),
            (observations.c.rate_date, query.on),
        ):
            if value is not None:
                select_quotes = select_quotes.where(col == value)
        return [
            quote_view(row)
            for row in connection.execute(
                select_quotes.order_by(
                    observations.c.rate_date.desc(), observations.c.id.desc()
                ).limit(query.limit)
            ).mappings()
        ]


@dataclass(frozen=True)
class Rate:
    value: Decimal | None
    status: str
    age_days: int | None = None
    kind: str | None = None
    evidence: tuple = ()
    origin: str | None = None

    def view(self):
        return {
            "rate": format(self.value, "f") if self.value is not None else None,
            "status": self.status,
            "age_days": self.age_days,
            "kind": self.kind,
            "origin": self.origin,
            "quotes": [
                {
                    "id": row.id,
                    "source_id": row.source_id,
                    "source_label": row.source_label,
                    "date": row.rate_date,
                    "dataset_key": row.dataset_key,
                    "from_currency": row.from_currency,
                    "to_currency": row.to_currency,
                    "rate": format(row.rate, "f"),
                    "recorded_at": row.recorded_at,
                    "quote_type": row.quote_type,
                    "quality": row.quality,
                    "payload_hash": row.payload_hash,
                    "published_at": row.published_at,
                }
                for row in self.evidence
            ],
        }


class RateBook:
    """Prefetch once, then use the same timeline for all accounts and report periods."""

    def __init__(self, connection, policy, last_date, known_at, mode):
        self.policy = policy
        self.mode = mode
        self.priority = (
            "manual",
            policy.provider,
            "cbr" if policy.provider == "cbu" else "cbu",
        )
        self.quotes = defaultdict(dict)
        self.response_rows = defaultdict(lambda: defaultdict(dict))
        self.allowed = defaultdict(set)
        self.edges = defaultdict(set)
        for row in connection.execute(
            select(observations)
            .where(
                observations.c.rate_date <= last_date,
                observations.c.recorded_at <= known_at,
                observations.c.source_id.in_(self.priority),
                # No timestamp is inferred from a day-only external publication.
                (
                    observations.c.published_at.is_(None)
                    | (observations.c.published_at <= known_at)
                ),
            )
            .order_by(observations.c.id)
        ).mappings():
            dataset = (row.source_id, row.dataset_key)
            for start, end in (
                (row.from_currency, row.to_currency),
                (row.to_currency, row.from_currency),
            ):
                key = (*dataset, start, end)
                if row.quote_type == "reference":
                    self.response_rows[key][row.rate_date][row.payload_hash] = row
                prior = self.quotes[key].get(row.rate_date)
                if (
                    prior is None
                    or prior.from_currency != start
                    or row.from_currency == start
                ):
                    self.quotes[key][row.rate_date] = row
                self.edges[(*dataset, start)].add(end)
            self.allowed[row.source_id].add(row.dataset_key)
        self.dates = {key: sorted(rows) for key, rows in self.quotes.items()}
        self.crosses = {}
        self.cache = {}

    def candidates(self, source, start, end, day):
        for dataset in sorted(self.allowed[source]):
            first_key = (source, dataset, start, end)
            dates = self.dates.get(first_key, ())
            index = bisect_right(dates, day) - 1
            if index >= 0:
                yield dates[index], (self.quotes[first_key][dates[index]],), None
            for anchor in sorted(
                self.edges[(source, dataset, start)]
                & self.edges[(source, dataset, end)]
            ):
                left = (source, dataset, start, anchor)
                right = (source, dataset, anchor, end)
                pair = left, right
                if pair not in self.crosses:
                    coherent = self.coherent_quotes(source, left, right)
                    self.crosses[pair] = sorted(coherent), coherent
                common, coherent = self.crosses[pair]
                index = bisect_right(common, day) - 1
                if index >= 0:
                    actual = common[index]
                    yield (
                        actual,
                        coherent[actual],
                        anchor,
                    )

    def coherent_quotes(self, source, left, right):
        coherent = {}
        for day in self.quotes[left].keys() & self.quotes[right].keys():
            if source == "manual":
                coherent[day] = self.quotes[left][day], self.quotes[right][day]
                continue
            first = self.response_rows[left][day]
            second = self.response_rows[right][day]
            snapshot = max(
                first.keys() & second.keys(),
                key=lambda digest: max(first[digest].id, second[digest].id),
                default=None,
            )
            if snapshot is not None:
                coherent[day] = first[snapshot], second[snapshot]
        return coherent

    def resolve(self, start, end, day):
        key = start, end, day
        if key not in self.cache:
            self.cache[key] = self._resolve(start, end, day)
        return self.cache[key]

    def _resolve(self, start, end, day):
        if start == end:
            return Rate(Decimal(1), "identity", 0, "identity")
        stale = None
        for source in self.priority:
            selected = max(
                self.candidates(source, start, end, day),
                key=lambda item: (
                    item[0],
                    item[2] is None,
                    *(row.id for row in item[1]),
                ),
                default=None,
            )
            if selected is None:
                continue
            origin = (
                "manual"
                if source == "manual"
                else "primary"
                if source == self.policy.provider
                else "reserve"
            )
            actual, rows, anchor = selected
            age = (day - actual).days
            out_of_date = age > self.policy.max_age_days
            kind = (
                "cross"
                if anchor
                else ("direct" if rows[0].from_currency == start else "inverse")
            )
            with localcontext(DECIMAL_CONTEXT):
                value = (
                    rows[0].rate
                    if rows[0].from_currency == start
                    else Decimal(1) / rows[0].rate
                )
                if anchor:
                    value = (
                        value * rows[1].rate
                        if rows[1].from_currency == anchor
                        else value / rows[1].rate
                    )
            if not out_of_date:
                return Rate(value, "ok", age, kind, rows, origin)
            if stale is None:
                stale = Rate(
                    value if self.mode == "estimated" else None,
                    "stale",
                    age,
                    kind,
                    rows,
                    origin,
                )
        return stale or Rate(None, "missing")
