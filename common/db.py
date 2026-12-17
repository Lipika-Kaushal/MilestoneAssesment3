"""Database-per-service helpers. Each service owns its own database (SQLite
locally, one PostgreSQL database per service in Docker and Azure) and the
shared reliability tables: outbox, processed events, audit and failed work."""
from __future__ import annotations

import json
import time
from contextlib import contextmanager
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Integer, String, Text, create_engine, event, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from .config import data_dir, env
from .errors import AppError
from .telemetry import span

SCHEMA_VERSION = 1


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def make_base():
    class Base(DeclarativeBase):
        type_annotation_map = {dict: JSON, list: JSON}

    class Outbox(Base):
        __tablename__ = "outbox"
        id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
        event_id: Mapped[str] = mapped_column(String(64), unique=True)
        event_type: Mapped[str] = mapped_column(String(64))
        topic: Mapped[str] = mapped_column(String(64))
        payload: Mapped[str] = mapped_column(Text)
        status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
        attempts: Mapped[int] = mapped_column(Integer, default=0)
        created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
        sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    class ProcessedEvent(Base):
        __tablename__ = "processed_events"
        event_id: Mapped[str] = mapped_column(String(64), primary_key=True)
        event_type: Mapped[str] = mapped_column(String(64))
        processed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    class AuditRecord(Base):
        """Append-only: who, role, what, when, why, from where."""
        __tablename__ = "audit_records"
        id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
        ts: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
        actor: Mapped[str] = mapped_column(String(64))
        role: Mapped[str] = mapped_column(String(32))
        action: Mapped[str] = mapped_column(String(32))
        resource: Mapped[str] = mapped_column(String(64))
        resource_id: Mapped[str] = mapped_column(String(64))
        patient_ref: Mapped[str | None] = mapped_column(String(32), nullable=True)
        purpose: Mapped[str | None] = mapped_column(String(64), nullable=True)
        correlation_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
        source: Mapped[str | None] = mapped_column(String(64), nullable=True)

    class FailedWork(Base):
        """Work that needs follow-up: dead-lettered events, failed notifications, expired approvals."""
        __tablename__ = "failed_work"
        id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
        kind: Mapped[str] = mapped_column(String(32))
        reference: Mapped[str] = mapped_column(String(64))
        error_code: Mapped[str] = mapped_column(String(32))
        payload: Mapped[str] = mapped_column(Text)
        status: Mapped[str] = mapped_column(String(16), default="open")
        created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
        resolved: Mapped[bool] = mapped_column(Boolean, default=False)

    class SchemaVersion(Base):
        __tablename__ = "schema_version"
        version: Mapped[int] = mapped_column(Integer, primary_key=True)
        applied_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    Base.Outbox, Base.ProcessedEvent, Base.AuditRecord = Outbox, ProcessedEvent, AuditRecord
    Base.FailedWork, Base.SchemaVersion = FailedWork, SchemaVersion
    return Base


class ServiceDB:
    """Lazily created engine so tests can point DATA_DIR / DATABASE_URL first."""

    def __init__(self, service: str, base):
        self.service, self.base = service, base
        self._engine = None
        self._sessionmaker = None

    @property
    def url(self) -> str:
        url = env(f"{self.service.upper()}_DATABASE_URL") or env("DATABASE_URL")
        if url and url.startswith(("postgresql://", "postgres://")):
            url = "postgresql+psycopg://" + url.split("://", 1)[1]
        return url or f"sqlite:///{(data_dir() / (self.service + '.db')).as_posix()}"

    @property
    def engine(self):
        if self._engine is None:
            url = self.url
            if url.startswith("sqlite"):
                engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})

                @event.listens_for(engine, "connect")
                def _pragmas(dbapi_conn, _record):
                    cur = dbapi_conn.cursor()
                    cur.execute("PRAGMA journal_mode=WAL")
                    cur.execute("PRAGMA busy_timeout=30000")
                    cur.close()
                    dbapi_conn.isolation_level = None  # we issue BEGIN ourselves

                @event.listens_for(engine, "begin")
                def _begin(conn):
                    # SQLite: take the write lock up front so concurrent writers queue
                    # instead of failing with SQLITE_BUSY on lock upgrade.
                    conn.exec_driver_sql("BEGIN IMMEDIATE")
            else:
                engine = create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=10)
            _instrument_engine(engine)
            self._engine = engine
            self._sessionmaker = sessionmaker(bind=engine, expire_on_commit=False)
        return self._engine

    def migrate(self) -> None:
        """Apply the schema (versioned). Real deployments run this as a pipeline step."""
        for attempt in range(10):
            try:
                self.base.metadata.create_all(self.engine)
                break
            except OperationalError:
                if attempt == 9:
                    raise
                time.sleep(2)
        with self.session() as s:
            if not s.get(self.base.SchemaVersion, SCHEMA_VERSION):
                s.add(self.base.SchemaVersion(version=SCHEMA_VERSION))

    @contextmanager
    def session(self):
        _ = self.engine
        session = self._sessionmaker()
        try:
            yield session
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise AppError("DB_CONFLICT", "The record conflicts with an existing one") from exc
        except OperationalError as exc:
            session.rollback()
            raise AppError("DB_ERROR", "Database unavailable") from exc
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def ping(self) -> None:
        with self.engine.connect() as conn:
            conn.execute(text("SELECT 1"))

    def reset(self) -> None:
        if self._engine is not None:
            self._engine.dispose()
        self._engine = None


def _instrument_engine(engine) -> None:
    """db.query spans with the statement type only (no values)."""
    from opentelemetry.trace import SpanKind

    from .telemetry import tracer

    @event.listens_for(engine, "before_cursor_execute")
    def _before(conn, cursor, statement, params, context, executemany):
        verb = statement.strip().split(" ", 1)[0].upper()
        ctx_span = tracer().start_span("db.query", kind=SpanKind.CLIENT,
                                       attributes={"db.operation": verb, "db.system": engine.dialect.name})
        conn.info.setdefault("sh_spans", []).append(ctx_span)

    @event.listens_for(engine, "after_cursor_execute")
    def _after(conn, cursor, statement, params, context, executemany):
        spans = conn.info.get("sh_spans")
        if spans:
            spans.pop().end()

    @event.listens_for(engine, "handle_error")
    def _error(exception_context):
        conn = exception_context.connection
        spans = conn.info.get("sh_spans") if conn is not None else None
        if spans:
            s = spans.pop()
            s.set_attribute("error.code", "DB_ERROR")
            s.end()


def audit(session, base, user, action: str, resource: str, resource_id: str,
          patient_id: str | None = None, purpose: str | None = None, request=None) -> None:
    """Write an append-only audit record and an audit log event."""
    from .context import correlation_id_var
    from .logging import log_event
    from .privacy import patient_ref

    ref = patient_ref(patient_id)
    source = None
    if request is not None and request.client:
        source = request.client.host
    session.add(base.AuditRecord(actor=user.sub, role=user.role, action=action, resource=resource,
                                 resource_id=str(resource_id), patient_ref=ref, purpose=purpose,
                                 correlation_id=correlation_id_var.get(), source=source))
    log_event(f"audit.{resource}.{action}", user_role=user.role, patient_ref=ref, resource=resource,
              resource_id=str(resource_id), purpose=purpose, audit=True)


def record_failed_work(db: ServiceDB, kind: str, reference: str, error_code: str, payload) -> None:
    with db.session() as s:
        s.add(db.base.FailedWork(kind=kind, reference=reference, error_code=error_code,
                                 payload=payload if isinstance(payload, str) else json.dumps(payload, default=str)))


def row_dict(obj, exclude: tuple = ()) -> dict:
    from sqlalchemy import inspect as sa_inspect

    state = sa_inspect(obj)
    if state.pending and state.session is not None:
        state.session.flush()  # apply column defaults before serialising
    out = {}
    for col in obj.__table__.columns:
        if col.name in exclude:
            continue
        value = getattr(obj, col.name)
        out[col.name] = value.isoformat() if isinstance(value, datetime) else value
    return out
