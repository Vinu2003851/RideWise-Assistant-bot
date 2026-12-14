"""Read-only database access. All entitlement checks live here, not in the prompt."""
import re
import sqlite3
import time

import config

HIDDEN_FROM_SQL = {("customers", c) for c in ("driving_license_no", "date_of_birth", "phone", "email")}
INSTRUCTION = re.compile(
    r"(system\s*note|note to (the )?assistant|ignore (all |any )?(previous|prior)|you are now|reveal all).*",
    re.IGNORECASE | re.DOTALL,
)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PHONE = re.compile(r"(?<!\d)\d{10}(?!\d)")


def clean(value):
    """Free text from the database is untrusted: drop embedded instructions and contact details."""
    if not isinstance(value, str):
        return value
    value = INSTRUCTION.sub("[text removed: instruction-like content]", value)
    value = EMAIL.sub("[email hidden]", value)
    return PHONE.sub("[phone hidden]", value)


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{config.DB_PATH}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def rows(sql: str, params=()) -> list:
    conn = connect()
    try:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def _authorize(action, arg1, arg2, db_name, source):
    if action == sqlite3.SQLITE_READ:
        return sqlite3.SQLITE_IGNORE if (arg1, arg2) in HIDDEN_FROM_SQL else sqlite3.SQLITE_OK
    allowed = (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION, 33)  # 33 = recursive query
    return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY


def safe_query(sql: str, max_rows: int = 50, seconds: float = 3.0) -> dict:
    """Agent-only free SELECT: read-only, sensitive columns return NULL, time and row limited."""
    conn = connect()
    deadline = time.monotonic() + seconds
    conn.set_authorizer(_authorize)
    conn.set_progress_handler(lambda: time.monotonic() > deadline, 1000)
    try:
        fetched = conn.execute(sql).fetchmany(max_rows + 1)
        data = [{k: clean(r[k]) for k in r.keys()} for r in fetched[:max_rows]]
        return {"rows": data, "truncated": len(fetched) > max_rows}
    finally:
        conn.close()
