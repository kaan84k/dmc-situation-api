"""
Postgres storage layer for parsed reports using SQLAlchemy.

Defines a single reports table with a report_type field to distinguish
weather/landslide/water_level, plus indices on issue_date and report_type.
Parsed payloads are stored as JSON.
"""

import os
from datetime import date, datetime
from typing import Any, Dict, Optional

from sqlalchemy import (
    JSON,
    Column,
    Date,
    DateTime,
    Index,
    Integer,
    String,
    UniqueConstraint,
    create_engine,
    func,
)
from sqlalchemy.orm import declarative_base, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///dmc_reports.db")

Base = declarative_base()


class ReportRecord(Base):
    __tablename__ = "reports"

    id = Column(Integer, primary_key=True)
    report_type = Column(String(32), nullable=False)  # weather | landslide | water_level
    source_url = Column(String(500), nullable=False)
    title = Column(String(500))
    issue_date = Column(Date)
    issued_at = Column(DateTime)
    checksum = Column(String(128))
    raw_uri = Column(String(1000))
    payload = Column(JSON, nullable=False)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        UniqueConstraint("source_url", name="uq_reports_source_url"),
        Index("idx_reports_issue_date", "issue_date"),
        Index("idx_reports_report_type", "report_type"),
        Index("idx_reports_type_date", "report_type", "issue_date"),
    )


def get_engine(url: Optional[str] = None):
    return create_engine(url or DATABASE_URL, future=True)


def get_session(engine=None):
    eng = engine or get_engine()
    Session = sessionmaker(bind=eng, autoflush=False, autocommit=False, future=True)
    return Session()


def init_db(engine=None):
    eng = engine or get_engine()
    Base.metadata.create_all(eng)
    return eng


def upsert_report(
    session,
    *,
    report_type: str,
    source_url: str,
    payload: Dict[str, Any],
    title: Optional[str] = None,
    issue_date_val: Optional[date] = None,
    issued_at_val: Optional[datetime] = None,
    checksum: Optional[str] = None,
    raw_uri: Optional[str] = None,
):
    """Insert or update a report by source_url."""
    existing = session.query(ReportRecord).filter(ReportRecord.source_url == source_url).one_or_none()
    if existing:
        existing.report_type = report_type
        existing.title = title
        existing.issue_date = issue_date_val
        existing.issued_at = issued_at_val
        existing.checksum = checksum
        existing.raw_uri = raw_uri
        existing.payload = payload
        existing.updated_at = datetime.utcnow()
        session.add(existing)
        return existing
    record = ReportRecord(
        report_type=report_type,
        source_url=source_url,
        title=title,
        issue_date=issue_date_val,
        issued_at=issued_at_val,
        checksum=checksum,
        raw_uri=raw_uri,
        payload=payload,
    )
    session.add(record)
    return record
