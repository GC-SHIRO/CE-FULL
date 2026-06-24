# 修改时间：2026-06-05
# 代码说明：案例寻找路由集成测试，用临时 SQLite + 打桩造卡引擎，验证流式落库与时间线分组
"""阶段 C 验证：case_searches 路由端到端。

不打真实网络/模型：monkeypatch run_case_search_events 为假事件流；
用临时 SQLite 库 + 覆盖 get_db / SessionLocal 隔离真实 dev.db。
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from compoundeye_server.agent.research import CaseEvent
from compoundeye_server.db import Base, get_db
from compoundeye_server.main import create_app
from compoundeye_server.models import CaseSearchRun, Conversation, Message, Project, User
from compoundeye_server.routes import case_searches as route_mod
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


def _fake_events(*_a, **_kw):
    async def gen():
        yield CaseEvent("step", {"phase": "plan", "label": "规划检索"})
        yield CaseEvent("source", {"title": "候选A", "url": "https://r.com/a"})
        yield CaseEvent("cards", {"overview": "两个相似案例", "cards": [
            {"title": "民宿A", "url": "https://r.com/a", "platform": "web",
             "summary": "x", "scores": {"similarity": 88},
             "similarities": ["同业态"], "references": ["选址"], "risks": ["淡旺季"]},
            {"title": "农场B", "url": "https://r.com/b", "platform": "web",
             "summary": "y", "scores": {}, "similarities": [], "references": [], "risks": []},
        ]})
    return gen()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    # 独立临时库，避免污染 dev.db。
    engine = create_engine(
        f"sqlite:///{tmp_path / 'test.db'}", connect_args={"check_same_thread": False}, future=True
    )
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    Base.metadata.create_all(engine)

    # 路由的 _persist_result 用 SessionLocal()；测试里指向同一个临时库。
    monkeypatch.setattr(route_mod, "SessionLocal", TestingSession)
    # 打桩造卡引擎，避免真实网络/模型调用。
    monkeypatch.setattr(route_mod, "run_case_search_events", _fake_events)

    app = create_app()

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    # 预置用户、项目、对话、特殊消息。
    with TestingSession() as db:
        user = User(username="tester", password_hash="x", role="user")
        db.add(user)
        db.flush()
        project = Project(user_id=user.id, name="湖州亲子项目")
        db.add(project)
        db.flush()
        convo = Conversation(user_id=user.id, project_id=project.id, title="对话")
        db.add(convo)
        db.flush()
        msg = Message(conversation_id=convo.id, role="assistant", content="", status="streaming")
        db.add(msg)
        db.commit()
        ids = {"user": user.id, "project": project.id, "convo": convo.id, "msg": msg.id}

    token = create_token(ids["user"], "tester", "user")
    c = TestClient(app)
    c.headers.update({"Authorization": f"Bearer {token}"})
    c.ids = ids
    c.SessionLocal = TestingSession
    return c


def test_start_streams_and_persists(client):
    pid = client.ids["project"]
    resp = client.post(
        f"/api/projects/{pid}/case-searches",
        json={"goal": "找湖州周边亲子民宿", "conversationId": client.ids["convo"],
              "messageId": client.ids["msg"]},
    )
    assert resp.status_code == 200
    events = _parse_sse(resp.text)
    names = [n for n, _ in events]
    assert "case_search.created" in names
    assert "case_search.cards" in names
    assert "case_search.done" in names

    done = next(d for n, d in events if n == "case_search.done")
    assert done["status"] == "completed"
    assert len(done["cards"]) == 2
    assert done["overview"] == "两个相似案例"
    # 对话特殊消息被回写
    with client.SessionLocal() as db:
        run = db.query(CaseSearchRun).one()
        assert run.conversation_id == client.ids["convo"]
        assert run.message_id == client.ids["msg"]
        msg = db.get(Message, client.ids["msg"])
        assert msg.meta["caseSearch"]["cardCount"] == 2
        assert msg.meta["caseSearch"]["status"] == "completed"
        assert msg.status == "complete"


def test_rejects_conversation_from_other_project(client):
    pid = client.ids["project"]
    with client.SessionLocal() as db:
        other_project = Project(user_id=client.ids["user"], name="另一个项目")
        db.add(other_project)
        db.flush()
        other_convo = Conversation(user_id=client.ids["user"], project_id=other_project.id, title="错项目对话")
        db.add(other_convo)
        db.flush()
        other_msg = Message(conversation_id=other_convo.id, role="assistant", content="", status="streaming")
        db.add(other_msg)
        db.commit()
        other_ids = {"convo": other_convo.id, "msg": other_msg.id}

    resp = client.post(
        f"/api/projects/{pid}/case-searches",
        json={"goal": "x", "conversationId": other_ids["convo"], "messageId": other_ids["msg"]},
    )

    assert resp.status_code == 404
    assert resp.json() == {"error": "资源不存在。"}
    with client.SessionLocal() as db:
        assert db.query(CaseSearchRun).count() == 0
        other_msg = db.get(Message, other_ids["msg"])
        assert other_msg.status == "streaming"
        assert other_msg.meta is None


def test_rejects_message_from_other_conversation(client):
    pid = client.ids["project"]
    with client.SessionLocal() as db:
        other_convo = Conversation(user_id=client.ids["user"], project_id=pid, title="同项目另一条对话")
        db.add(other_convo)
        db.flush()
        other_msg = Message(conversation_id=other_convo.id, role="assistant", content="", status="streaming")
        db.add(other_msg)
        db.commit()
        other_msg_id = other_msg.id

    resp = client.post(
        f"/api/projects/{pid}/case-searches",
        json={"goal": "x", "conversationId": client.ids["convo"], "messageId": other_msg_id},
    )

    assert resp.status_code == 404
    assert resp.json() == {"error": "资源不存在。"}
    with client.SessionLocal() as db:
        assert db.query(CaseSearchRun).count() == 0
        other_msg = db.get(Message, other_msg_id)
        assert other_msg.status == "streaming"
        assert other_msg.meta is None


def test_message_id_without_conversation_is_not_saved_or_written_back(client):
    pid = client.ids["project"]

    resp = client.post(
        f"/api/projects/{pid}/case-searches",
        json={"goal": "x", "messageId": client.ids["msg"]},
    )

    assert resp.status_code == 200
    with client.SessionLocal() as db:
        run = db.query(CaseSearchRun).one()
        assert run.conversation_id is None
        assert run.message_id is None
        msg = db.get(Message, client.ids["msg"])
        assert msg.status == "streaming"
        assert msg.meta is None


def test_conversation_without_message_id_creates_messages_and_links_run(client):
    pid = client.ids["project"]

    resp = client.post(
        f"/api/projects/{pid}/case-searches",
        json={"goal": "找湖州周边亲子民宿", "conversationId": client.ids["convo"]},
    )

    assert resp.status_code == 200
    events = _parse_sse(resp.text)
    names = [n for n, _ in events]
    assert names[0] == "message.created"
    created = events[0][1]
    assert created["userMessage"]["content"] == "找湖州周边亲子民宿"
    assert created["assistantMessage"]["status"] == "streaming"

    with client.SessionLocal() as db:
        run = db.query(CaseSearchRun).one()
        assert run.conversation_id == client.ids["convo"]
        assert run.message_id == created["assistantMessage"]["id"]
        msg = db.get(Message, run.message_id)
        assert msg.status == "complete"
        assert msg.meta["caseSearch"]["status"] == "completed"
        assert msg.meta["caseSearch"]["cardCount"] == 2


def test_list_cases_groups_by_run_no_dedup(client):
    pid = client.ids["project"]
    # 跑两次同样的寻找：结果不去重，各占一组。
    for _ in range(2):
        client.post(f"/api/projects/{pid}/case-searches", json={"goal": "同一目标"})

    resp = client.get(f"/api/projects/{pid}/cases")
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert len(items) == 2  # 两组，不合并
    assert all(len(run["cards"]) == 2 for run in items)
    # 同一 URL 在两组里各自独立存在
    urls_run0 = {c["url"] for c in items[0]["cards"]}
    urls_run1 = {c["url"] for c in items[1]["cards"]}
    assert urls_run0 == urls_run1 == {"https://r.com/a", "https://r.com/b"}


def test_get_single_run(client):
    pid = client.ids["project"]
    post = client.post(f"/api/projects/{pid}/case-searches", json={"goal": "x"})
    run_id = next(d for n, d in _parse_sse(post.text) if n == "case_search.created")["id"]

    resp = client.get(f"/api/case-searches/{run_id}")
    assert resp.status_code == 200
    run = resp.json()["run"]
    assert run["id"] == run_id
    assert run["status"] == "completed"
    assert len(run["cards"]) == 2


def test_cross_user_isolation(client):
    # 另一个真实用户拿不到本项目的案例（所有权校验返回 404）。
    with client.SessionLocal() as db:
        intruder = User(username="intruder", password_hash="x", role="user")
        db.add(intruder)
        db.commit()
        intruder_id = intruder.id
    other = create_token(intruder_id, "intruder", "user")
    pid = client.ids["project"]
    resp = client.get(f"/api/projects/{pid}/cases", headers={"Authorization": f"Bearer {other}"})
    assert resp.status_code == 404
