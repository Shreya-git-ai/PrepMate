"""Database-backed fixed-window abuse limits."""
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException, Request
from sqlalchemy import and_
from sqlalchemy.orm import Session
from api import models


def enforce(db: Session, scope: str, key: str, limit: int, seconds: int, message: str | None = None):
    now = datetime.now(timezone.utc)
    start = datetime.fromtimestamp(int(now.timestamp()) // seconds * seconds, timezone.utc)
    if db.bind and db.bind.dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
        stmt = insert(models.AbuseCounter).values(scope=scope, key=key, window_start=start, count=1)
        stmt = stmt.on_conflict_do_update(
            constraint="uq_abuse_counter_window",
            set_={"count": models.AbuseCounter.count + 1},
        ).returning(models.AbuseCounter.count)
        count = db.execute(stmt).scalar_one()
        db.commit()
        if count > limit:
            retry = max(1, int((start + timedelta(seconds=seconds) - now).total_seconds()))
            raise HTTPException(429, message or "Too many requests. Please try again later.", headers={"Retry-After": str(retry)})
        return
    row = db.query(models.AbuseCounter).filter(and_(models.AbuseCounter.scope == scope, models.AbuseCounter.key == key, models.AbuseCounter.window_start == start)).first()
    if row is None:
        row = models.AbuseCounter(scope=scope, key=key, window_start=start, count=0); db.add(row)
    if row.count >= limit:
        retry = max(1, int((start + timedelta(seconds=seconds) - now).total_seconds()))
        raise HTTPException(429, message or "Too many requests. Please try again later.", headers={"Retry-After": str(retry)})
    row.count += 1
    db.commit()


def client_ip(request: Request):
    return request.headers.get("x-forwarded-for", request.client.host if request.client else "unknown").split(",")[0].strip()
