from contextlib import contextmanager

import json
import os
import sqlite3
import uuid

from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DEFAULT_DB_PATH = (
    Path(__file__).resolve().parents[2]
    / "data"
    / "devpilot_runs.sqlite3"
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect(db_path: str | Path) -> sqlite3.Connection:
    path = Path(db_path).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(str(path), timeout=10)
    connection.row_factory = sqlite3.Row
    return connection


@contextmanager
def _managed_connection(db_path: str | Path):
    connection = _connect(db_path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()

def initialize_store(
    db_path: str | Path = DEFAULT_DB_PATH,
) -> None:
    with _managed_connection(db_path) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS agent_runs (
                run_id TEXT PRIMARY KEY,
                status TEXT NOT NULL
                    CHECK (status IN ('running', 'succeeded', 'failed')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                message TEXT NOT NULL,
                workspace_path TEXT,
                answer TEXT,
                proposal_json TEXT,
                failure_category TEXT,
                failure_message TEXT
            )
            """
        )


def create_run(
    message: str,
    workspace_path: str | None = None,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    initialize_store(db_path)

    now = _utc_now()
    run = {
        "run_id": str(uuid.uuid4()),
        "status": "running",
        "created_at": now,
        "updated_at": now,
        "message": message,
        "workspace_path": workspace_path,
        "answer": None,
        "proposal": None,
        "failure_category": None,
        "failure_message": None,
    }

    with _managed_connection(db_path) as connection:
        connection.execute(
            """
            INSERT INTO agent_runs (
                run_id, status, created_at, updated_at,
                message, workspace_path, answer, proposal_json,
                failure_category, failure_message
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run["run_id"],
                run["status"],
                run["created_at"],
                run["updated_at"],
                run["message"],
                run["workspace_path"],
                None,
                None,
                None,
                None,
            ),
        )

    return run


def finish_run(
    run_id: str,
    *,
    answer: str,
    proposal: dict[str, Any] | None = None,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> dict[str, Any] | None:
    return _update_run(
        run_id,
        status="succeeded",
        answer=answer,
        proposal=proposal,
        db_path=db_path,
    )


def fail_run(
    run_id: str,
    *,
    failure_category: str,
    failure_message: str,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> dict[str, Any] | None:
    return _update_run(
        run_id,
        status="failed",
        failure_category=failure_category,
        failure_message=failure_message,
        db_path=db_path,
    )


def _update_run(
    run_id: str,
    *,
    status: str,
    db_path: str | Path,
    answer: str | None = None,
    proposal: dict[str, Any] | None = None,
    failure_category: str | None = None,
    failure_message: str | None = None,
) -> dict[str, Any] | None:
    initialize_store(db_path)

    with _managed_connection(db_path) as connection:
        cursor = connection.execute(
            """
            UPDATE agent_runs
            SET status = ?,
                updated_at = ?,
                answer = ?,
                proposal_json = ?,
                failure_category = ?,
                failure_message = ?
            WHERE run_id = ? AND status = 'running'
            """,
            (
                status,
                _utc_now(),
                answer,
                json.dumps(proposal) if proposal is not None else None,
                failure_category,
                failure_message,
                run_id,
            ),
        )

        if cursor.rowcount != 1:
            return None

    return get_run(run_id, db_path=db_path)


def get_run(
    run_id: str,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> dict[str, Any] | None:
    initialize_store(db_path)

    with _managed_connection(db_path) as connection:
        row = connection.execute(
            "SELECT * FROM agent_runs WHERE run_id = ?",
            (run_id,),
        ).fetchone()

    return _row_to_dict(row) if row else None


def list_runs(
    *,
    limit: int = 20,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> list[dict[str, Any]]:
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")

    initialize_store(db_path)

    with _managed_connection(db_path) as connection:
        rows = connection.execute(
            """
            SELECT * FROM agent_runs
            ORDER BY created_at DESC, run_id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

    return [_row_to_dict(row) for row in rows]


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    result = dict(row)
    proposal_json = result.pop("proposal_json")
    result["proposal"] = (
        json.loads(proposal_json) if proposal_json else None
    )
    return result


