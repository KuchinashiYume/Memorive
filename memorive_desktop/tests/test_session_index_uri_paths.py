"""Read the exact local index when the configured synthetic home has URI punctuation."""
import json
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

import pytest

from memorive.sessions.controller import SessionsProductController


class Service:
    def call(self, method, params):
        return {"api_profiles": []} if method == "settings.get_state" else {}


@pytest.mark.parametrize("dirname", ["ordinary", "notes#work", "literal%20space"])
def test_list_and_reopen_session_from_exact_index(tmp_path, dirname):
    home = tmp_path / dirname
    home.mkdir()
    alternate = tmp_path / "synthetic-external"
    alternate.mkdir()
    path = alternate / "entry.jsonl"
    session_id = "01b00000-0000-7000-8000-000000000123"
    lines = [{"type":"session_meta","payload":{"id":session_id}},
             {"type":"response_item","payload":{"type":"message","role":"user",
                  "content":[{"type":"input_text","text":"Synthetic message."}]}}]
    path.write_text("".join(json.dumps(item) + "\n" for item in lines), encoding="utf-8")
    database = home / "state_5.sqlite"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE threads(id TEXT PRIMARY KEY, rollout_path TEXT, updated_at INTEGER, title TEXT)")
        connection.execute("INSERT INTO threads VALUES(?,?,?,?)",
                           (session_id, str(path), int(datetime.now(timezone.utc).timestamp()), "Recorded title"))
    (tmp_path / "empty-provider").mkdir()
    root = Path(__file__).resolve().parents[1]
    controller = SessionsProductController(Service(), object(), root / "contracts" / "analysis",
        root / "fixtures_t08", tmp_path / "state",
        source_roots={"codex_home":home,"claude_home":tmp_path / "empty-provider"})
    controller.call("sessions.refresh", {})
    rows = controller.call("sessions.list", {"source":"codex"})["rows"]
    assert [row["title"] for row in rows] == ["Recorded title"]
    detail = controller.call("sessions.get", {"local_projection_id":rows[0]["local_projection_id"]})
    assert [row["content"] for row in detail["messages"]] == ["Synthetic message."]
