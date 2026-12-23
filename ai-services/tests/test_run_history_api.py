from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

import app.main as main


def test_list_runs_returns_history(monkeypatch):
    expected = [{"run_id": "run-1", "status": "succeeded"}]
    captured = {}

    def fake_list_runs(limit=20):
        captured["limit"] = limit
        return expected

    monkeypatch.setattr(main, "list_runs", fake_list_runs)

    client = TestClient(main.app)
    response = client.get("/v1/agent/runs?limit=5")

    assert response.status_code == 200
    assert response.json() == {"runs": expected}
    assert captured["limit"] == 5


def test_list_runs_rejects_invalid_limit():
    client = TestClient(main.app)

    response = client.get("/v1/agent/runs?limit=0")

    assert response.status_code == 422


def test_get_run_returns_404_for_unknown_id(monkeypatch):
    monkeypatch.setattr(main, "get_run", lambda run_id: None)

    client = TestClient(main.app)
    response = client.get("/v1/agent/runs/unknown-run")

    assert response.status_code == 404
    assert response.json()["detail"] == "Run not found."


def test_get_run_returns_existing_record(monkeypatch):
    expected = {
        "run_id": "run-123",
        "status": "succeeded",
        "answer": "Repository inspected",
    }
    monkeypatch.setattr(main, "get_run", lambda run_id: expected)

    client = TestClient(main.app)
    response = client.get("/v1/agent/runs/run-123")

    assert response.status_code == 200
    assert response.json() == expected


def test_post_run_persists_success(monkeypatch, tmp_path):
    db_path = tmp_path / "api-runs.sqlite3"

    from app.persistence import run_store

    monkeypatch.setattr(
        main,
        "create_run",
        lambda message, workspace_path=None: run_store.create_run(
            message=message,
            workspace_path=workspace_path,
            db_path=db_path,
        ),
    )
    monkeypatch.setattr(
        main,
        "finish_run",
        lambda run_id, answer, proposal=None: run_store.finish_run(
            run_id,
            answer=answer,
            proposal=proposal,
            db_path=db_path,
        ),
    )
    monkeypatch.setattr(
        main,
        "fail_run",
        lambda run_id, failure_category, failure_message: run_store.fail_run(
            run_id,
            failure_category=failure_category,
            failure_message=failure_message,
            db_path=db_path,
        ),
    )
    monkeypatch.setattr(
        main.agent_graph,
        "invoke",
        lambda state: {"messages": [AIMessage(content="Repository inspected")]},
    )

    client = TestClient(main.app)
    response = client.post(
        "/v1/agent/runs",
        json={"message": "Inspect this repository"},
    )

    assert response.status_code == 200, response.text
    run_id = response.json()["run_id"]
    assert run_id

    saved = run_store.get_run(run_id, db_path=db_path)
    assert saved is not None
    assert saved["status"] == "succeeded"
    assert saved["answer"] == "Repository inspected"


def test_post_run_records_failure(monkeypatch, tmp_path):
    db_path = tmp_path / "api-failed-runs.sqlite3"

    from app.persistence import run_store

    monkeypatch.setattr(
        main,
        "create_run",
        lambda message, workspace_path=None: run_store.create_run(
            message=message,
            workspace_path=workspace_path,
            db_path=db_path,
        ),
    )
    monkeypatch.setattr(
        main,
        "fail_run",
        lambda run_id, failure_category, failure_message: run_store.fail_run(
            run_id,
            failure_category=failure_category,
            failure_message=failure_message,
            db_path=db_path,
        ),
    )
    monkeypatch.setattr(
        main.agent_graph,
        "invoke",
        lambda state: (_ for _ in ()).throw(RuntimeError("simulated agent failure")),
    )

    client = TestClient(main.app)
    response = client.post(
        "/v1/agent/runs",
        json={"message": "Trigger a simulated failure"},
    )

    assert response.status_code == 500
    assert response.json()["detail"] == (
        "Agent run failed. Retrieve the run record for details."
    )

    saved_runs = run_store.list_runs(db_path=db_path)
    assert len(saved_runs) == 1
    assert saved_runs[0]["status"] == "failed"
    assert saved_runs[0]["failure_category"] == "RuntimeError"
    assert saved_runs[0]["failure_message"] == "simulated agent failure"
