import pytest

from app.persistence.run_store import (
    create_run,
    fail_run,
    finish_run,
    get_run,
    list_runs,
)


def test_create_and_finish_run(tmp_path):
    db_path = tmp_path / "runs.sqlite3"

    run = create_run(
        "Inspect repository",
        workspace_path="C:/example",
        db_path=db_path,
    )

    assert run["status"] == "running"
    assert run["workspace_path"] == "C:/example"

    completed = finish_run(
        run["run_id"],
        answer="Inspection complete",
        proposal={"proposal_id": "p-1"},
        db_path=db_path,
    )

    assert completed is not None
    assert completed["status"] == "succeeded"
    assert completed["answer"] == "Inspection complete"
    assert completed["proposal"] == {"proposal_id": "p-1"}
    assert completed["failure_message"] is None


def test_failed_run_persists_failure_details(tmp_path):
    db_path = tmp_path / "runs.sqlite3"
    run = create_run("Run failing task", db_path=db_path)

    failed = fail_run(
        run["run_id"],
        failure_category="RuntimeError",
        failure_message="Test failure",
        db_path=db_path,
    )

    assert failed is not None
    assert failed["status"] == "failed"
    assert failed["failure_category"] == "RuntimeError"
    assert failed["failure_message"] == "Test failure"


def test_missing_run_returns_none(tmp_path):
    assert get_run(
        "missing-run",
        db_path=tmp_path / "runs.sqlite3",
    ) is None


def test_terminal_run_cannot_be_completed_twice(tmp_path):
    db_path = tmp_path / "runs.sqlite3"
    run = create_run("One-time completion", db_path=db_path)

    first = finish_run(
        run["run_id"],
        answer="First completion",
        db_path=db_path,
    )
    second = finish_run(
        run["run_id"],
        answer="Second completion",
        db_path=db_path,
    )

    assert first is not None
    assert first["status"] == "succeeded"
    assert second is None


def test_list_runs_rejects_invalid_limit(tmp_path):
    with pytest.raises(ValueError, match="limit"):
        list_runs(
            limit=0,
            db_path=tmp_path / "runs.sqlite3",
        )


def test_list_runs_respects_limit(tmp_path):
    db_path = tmp_path / "runs.sqlite3"

    create_run("First", db_path=db_path)
    create_run("Second", db_path=db_path)

    runs = list_runs(limit=1, db_path=db_path)

    assert len(runs) == 1
