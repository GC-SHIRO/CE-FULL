# 修改时间：2026-06-07
# 代码说明：流式聊天路由测试，验证并发流拒绝、历史过滤与断流落库状态
"""chat stream 路由的最小回归测试。

不打真实模型：monkeypatch run_chat_events 为假事件流；
用临时 SQLite 库 + 覆盖 get_db / SessionLocal 隔离真实 dev.db。
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from compoundeye_server.agent.graph import AgentEvent
from compoundeye_server.db import Base, get_db
from compoundeye_server.main import create_app
from compoundeye_server.models import Conversation, Message, User
from compoundeye_server.routes import chat as route_mod
from compoundeye_server.security import create_token


def _parse_sse(text):
    events = []
    event_name = None
    for line in text.splitlines():
        if line.startswith("event:"):
            event_name = line[len("event:"):].strip()
        elif line.startswith("data:"):
            payload = line[len("data:"):].strip()
            try:
                events.append((event_name, json.loads(payload)))
            except json.JSONDecodeError:
                events.append((event_name, {}))
    return events


@pytest.fixture()
def client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'test.db'}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    Base.metadata.create_all(engine)
    monkeypatch.setattr(route_mod, "SessionLocal", TestingSession)

    app = create_app()

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    with TestingSession() as db:
        user = User(username="tester", password_hash="x", role="user")
        db.add(user)
        db.flush()
        convo = Conversation(user_id=user.id, title="对话")
        db.add(convo)
        db.commit()
        ids = {"user": user.id, "convo": convo.id}

    token = create_token(ids["user"], "tester", "user")
    c = TestClient(app)
    c.headers.update({"Authorization": f"Bearer {token}"})
    c.ids = ids
    c.SessionLocal = TestingSession
    return c


def test_history_excludes_all_assistant_placeholders():
    messages = [
        SimpleNamespace(id="u1", role="user", content="第一问", status="complete"),
        SimpleNamespace(id="a1", role="assistant", content="旧回答", status="complete"),
        SimpleNamespace(id="a2", role="assistant", content="", status="streaming"),
        SimpleNamespace(id="a3", role="assistant", content="", status="complete"),
        SimpleNamespace(id="u2", role="user", content="第二问", status="complete"),
        SimpleNamespace(id="a4", role="assistant", content="", status="streaming"),
    ]

    history = route_mod._history_for_agent(messages, "a4")

    assert history == [
        {"role": "user", "content": "第一问"},
        {"role": "assistant", "content": "旧回答"},
        {"role": "user", "content": "第二问"},
    ]


def test_rejects_new_stream_when_conversation_has_streaming_assistant(client):
    with client.SessionLocal() as db:
        db.add(Message(
            conversation_id=client.ids["convo"],
            role="assistant",
            content="",
            status="streaming",
        ))
        db.commit()

    resp = client.post(
        f"/api/conversations/{client.ids['convo']}/messages/stream",
        json={"content": "再问一个"},
    )

    assert resp.status_code == 400
    assert resp.json() == {"error": "当前对话已有回复正在生成，请稍后再试。"}
    with client.SessionLocal() as db:
        rows = db.query(Message).filter(Message.conversation_id == client.ids["convo"]).all()
        assert len(rows) == 1
        assert rows[0].role == "assistant"


def test_disconnected_stream_persists_partial_content_as_error(client, monkeypatch):
    async def fake_run_chat_events(*_args, **_kwargs):
        yield AgentEvent("token", {"text": "一"})
        yield AgentEvent("token", {"text": "二"})

    calls = {"count": 0}

    async def fake_is_disconnected(_request):
        calls["count"] += 1
        return calls["count"] >= 2

    monkeypatch.setattr(route_mod, "run_chat_events", fake_run_chat_events)
    monkeypatch.setattr(route_mod.Request, "is_disconnected", fake_is_disconnected)

    resp = client.post(
        f"/api/conversations/{client.ids['convo']}/messages/stream",
        json={"content": "测试断连"},
    )

    assert resp.status_code == 200
    events = _parse_sse(resp.text)
    done = next(data for name, data in events if name == "done")
    assistant = done["assistantMessage"]
    assert assistant["content"] == "一"
    assert assistant["status"] == "error"
    assert assistant["meta"]["disconnected"] is True
    assert assistant["meta"]["cancelled"] is False

    with client.SessionLocal() as db:
        msg = db.get(Message, assistant["id"])
        assert msg.content == "一"
        assert msg.status == "error"
        assert msg.meta["disconnected"] is True
        assert msg.meta["cancelled"] is False
