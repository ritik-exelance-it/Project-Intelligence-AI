"""Tests for chat endpoint auth, persistence, ownership, and input validation."""
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.deps import get_db, get_user
from app.api.v1.endpoints.chat import (
    ChatRequest,
    ConversationCreate,
    ConversationUpdate,
    build_snippet,
    create_conversation,
    format_postgrest_timestamp,
    list_conversation_messages,
    normalize_search_term,
    save_message,
    search_conversations,
    update_conversation,
)
from app.core.security import AuthUser
from app.main import app

client = TestClient(app)


def _parse_ts(value: str | None) -> str:
    if not value:
        return ""
    return format_postgrest_timestamp(value)


def _eval_postgrest_clause(row: dict, clause: str) -> bool:
    clause = clause.strip()
    if clause.startswith("and(") and clause.endswith(")"):
        return all(_eval_postgrest_clause(row, part) for part in clause[4:-1].split(","))
    field, op, raw_value = clause.split(".", 2)
    row_value = row.get(field)
    if field == "created_at":
        row_cmp = _parse_ts(row_value)
        target_cmp = _parse_ts(raw_value)
    else:
        row_cmp = row_value or ""
        target_cmp = raw_value
    if op == "lt":
        return row_cmp < target_cmp
    if op == "lte":
        return row_cmp <= target_cmp
    if op == "gt":
        return row_cmp > target_cmp
    if op == "gte":
        return row_cmp >= target_cmp
    if op == "eq":
        return row_cmp == target_cmp
    raise AssertionError(f"Unsupported FakeQuery operator: {op}")


def _split_top_level_commas(expr: str) -> list[str]:
    parts: list[str] = []
    depth = 0
    start = 0
    for idx, ch in enumerate(expr):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(expr[start:idx])
            start = idx + 1
    parts.append(expr[start:])
    return parts


def parse_sse_stream(text: str) -> tuple[dict[str, str] | None, str]:
    """Extract the message_ids event payload and concatenated streamed chunks."""
    message_ids: dict[str, str] | None = None
    chunks: list[str] = []
    current_event: str | None = None
    for block in text.strip().split("\n\n"):
        current_event = None
        for line in block.splitlines():
            if line.startswith("event: "):
                current_event = line[len("event: "):].strip()
            elif line.startswith("data: "):
                raw = line[len("data: "):]
                if raw == "[DONE]":
                    continue
                payload = json.loads(raw)
                if current_event == "message_ids":
                    message_ids = payload
                elif "chunk" in payload:
                    chunks.append(payload["chunk"])
    return message_ids, "".join(chunks)


class FakeQuery:
    """Minimal in-memory Supabase query builder for chat endpoint tests."""

    def __init__(self, db: "FakeDB", table: str):
        self._db = db
        self._table = table
        self._op = "select"
        self._payload = None
        self._filters: list = []
        self._orders: list[tuple[str, bool]] = []
        self._limit: int | None = None

    def select(self, fields: str):
        self._op = "select"
        return self

    def insert(self, payload: dict):
        self._op = "insert"
        self._payload = payload
        return self

    def update(self, payload: dict):
        self._op = "update"
        self._payload = payload
        return self

    def delete(self):
        self._op = "delete"
        return self

    def eq(self, field: str, value):
        self._filters.append(lambda row: row.get(field) == value)
        return self

    def gte(self, field: str, value):
        if field == "created_at":
            target = _parse_ts(value)
            self._filters.append(lambda row: _parse_ts(row.get(field)) >= target)
        else:
            self._filters.append(lambda row: (row.get(field) or "") >= value)
        return self

    def in_(self, field: str, values: list):
        allowed = set(values)
        self._filters.append(lambda row: row.get(field) in allowed)
        return self

    def or_(self, expr: str):
        clauses = _split_top_level_commas(expr)
        self._filters.append(lambda row: any(_eval_postgrest_clause(row, clause) for clause in clauses))
        return self

    def is_(self, field: str, value):
        if value == "null":
            self._filters.append(lambda row: row.get(field) is None)
        return self

    @property
    def not_(self):
        class _Not:
            def __init__(self, query: "FakeQuery"):
                self._query = query

            def is_(self, field: str, value):
                if value == "null":
                    self._query._filters.append(lambda row: row.get(field) is not None)
                return self._query

        return _Not(self)

    def order(self, field: str, desc: bool = False):
        self._orders.append((field, desc))
        return self

    def limit(self, count: int):
        self._limit = count
        return self

    def execute(self):
        rows = self._db.tables[self._table]
        if self._op == "insert":
            self._db._seq += 1
            record = {
                "id": str(uuid4()),
                "citations": [],
                "metadata": {},
                "created_at": f"2026-12-28T10:05:{self._db._seq:02d}+00:00",
                **self._payload,
            }
            if self._table == "conversations":
                record.setdefault("archived_at", None)
                record.setdefault("project_id", None)
                record.setdefault("scope", "all_projects")
            rows.append(record)
            return SimpleNamespace(data=[dict(record)])

        if self._op == "update":
            updated = []
            for row in rows:
                if all(check(row) for check in self._filters):
                    row.update(self._payload)
                    updated.append(dict(row))
            return SimpleNamespace(data=updated)

        if self._op == "delete":
            kept = []
            deleted = []
            for row in rows:
                if all(check(row) for check in self._filters):
                    deleted.append(dict(row))
                else:
                    kept.append(row)
            self._db.tables[self._table] = kept
            return SimpleNamespace(data=deleted)

        matched = [dict(row) for row in rows if all(check(row) for check in self._filters)]
        for field, desc in reversed(self._orders):
            if field == "created_at":
                matched.sort(key=lambda row: _parse_ts(row.get(field)), reverse=desc)
            else:
                matched.sort(key=lambda row: row.get(field) or "", reverse=desc)
        if self._limit is not None:
            matched = matched[: self._limit]
        return SimpleNamespace(data=matched)


class FakeDB:
    def __init__(self, conversations=None, messages=None, projects=None):
        self.tables = {
            "conversations": list(conversations or []),
            "messages": list(messages or []),
            "projects": list(projects or []),
        }
        self.queries: list[str] = []
        self._seq = 0

    def table(self, name: str) -> FakeQuery:
        self.queries.append(name)
        return FakeQuery(self, name)


@pytest.fixture
def override_auth_and_db():
    def _apply(user: AuthUser, db: FakeDB):
        app.dependency_overrides[get_user] = lambda: user
        app.dependency_overrides[get_db] = lambda: db

    try:
        yield _apply
    finally:
        app.dependency_overrides.clear()


def test_chat_stream_requires_auth():
    response = client.post("/api/v1/chat/stream", json={"message": "hello"})
    assert response.status_code == 401


def test_list_conversations_requires_auth():
    response = client.get("/api/v1/chat/conversations")
    assert response.status_code == 401


def test_chat_request_validates_message_length():
    with pytest.raises(ValidationError):
        ChatRequest(message="")
    with pytest.raises(ValidationError):
        ChatRequest(message="x" * 10001)


def test_conversation_create_validates_title_length():
    with pytest.raises(ValidationError):
        ConversationCreate(title="")
    with pytest.raises(ValidationError):
        ConversationCreate(title="x" * 501)


@pytest.mark.asyncio
async def test_create_conversation_returns_500_when_insert_empty():
    db = Mock()
    db.table.return_value.insert.return_value.execute.return_value = SimpleNamespace(
        data=[]
    )
    user = AuthUser(user_id="user-1", email="user@example.test", is_active=True)

    with pytest.raises(HTTPException) as exc_info:
        await create_conversation(
            ConversationCreate(title="My Chat"),
            current_user=user,
            db=db,
        )

    assert exc_info.value.status_code == 500
    assert exc_info.value.detail == "Failed to create conversation"


def test_search_conversations_requires_auth():
    response = client.get("/api/v1/chat/conversations/search", params={"q": "budget"})
    assert response.status_code == 401


def test_conversation_update_requires_a_change():
    with pytest.raises(ValidationError):
        ConversationUpdate()
    with pytest.raises(ValidationError):
        ConversationUpdate(title="   ")
    with pytest.raises(ValidationError):
        ConversationUpdate(title="ok", user_id="someone-else")
    assert ConversationUpdate(archived=True).archived is True


def test_normalize_search_term_strips_wildcards():
    assert normalize_search_term("  50%_off*\\ ") == "50 off"
    assert normalize_search_term("%%") == ""


def test_build_snippet_centers_on_match():
    content = "a" * 200 + " quarterly budget review " + "b" * 200
    snippet = build_snippet(content, "Budget")
    assert "budget" in snippet
    assert snippet.startswith("...") and snippet.endswith("...")


@pytest.mark.asyncio
async def test_archive_sets_timestamp_scoped_to_owner():
    db = Mock()
    chain = db.table.return_value.update.return_value
    chain.eq.return_value.eq.return_value.execute.return_value = SimpleNamespace(data=[{"id": "c1"}])
    user = AuthUser(user_id="user-1", email="user@example.test", is_active=True)
    conversation_id = "11111111-1111-1111-1111-111111111111"

    await update_conversation(conversation_id, ConversationUpdate(archived=True), current_user=user, db=db)

    changes = db.table.return_value.update.call_args.args[0]
    assert set(changes) == {"archived_at"} and changes["archived_at"]
    chain.eq.assert_called_with("id", conversation_id)
    chain.eq.return_value.eq.assert_called_with("user_id", "user-1")


@pytest.mark.asyncio
async def test_search_only_reads_messages_from_owned_conversations():
    db = Mock()
    conversations_query = Mock()
    conversations_query.select.return_value.eq.return_value.order.return_value.limit.return_value.execute.return_value = (
        SimpleNamespace(data=[
            {"id": "c1", "title": "Budget planning"},
            {"id": "c2", "title": "Hiring"},
            {"id": "c3", "title": "Roadmap"},
        ])
    )
    messages_query = Mock()
    messages_query.select.return_value.in_.return_value.ilike.return_value.order.return_value.limit.return_value.execute.return_value = (
        SimpleNamespace(data=[
            {"conversation_id": "c2", "content": "We discussed the budget for new hires."},
            {"conversation_id": "foreign", "content": "budget leak"},
        ])
    )
    db.table.side_effect = lambda name: conversations_query if name == "conversations" else messages_query
    user = AuthUser(user_id="user-1", email="user@example.test", is_active=True)

    results = await search_conversations(q="budget", current_user=user, db=db)

    conversations_query.select.return_value.eq.assert_called_with("user_id", "user-1")
    messages_query.select.return_value.in_.assert_called_with("conversation_id", ["c1", "c2", "c3"])
    assert [item["id"] for item in results] == ["c1", "c2"]
    assert "budget" in results[1]["snippet"]


@pytest.mark.asyncio
async def test_create_conversation_in_project_sets_scope():
    db = Mock()
    projects = Mock()
    projects.select.return_value.eq.return_value.limit.return_value.execute.return_value = SimpleNamespace(data=[{"id": "p"}])
    conversations = Mock()
    conversations.insert.return_value.execute.return_value = SimpleNamespace(data=[{"id": "c1"}])
    db.table.side_effect = lambda name: projects if name == "projects" else conversations
    user = AuthUser(user_id="user-1", email="user@example.test", is_active=True)
    project_id = "22222222-2222-2222-2222-222222222222"

    await create_conversation(ConversationCreate(title="Plan", project_id=project_id), current_user=user, db=db)

    row = conversations.insert.call_args.args[0]
    assert row == {"user_id": "user-1", "title": "Plan", "scope": "single_project", "project_id": project_id}


@pytest.mark.asyncio
async def test_create_conversation_rejects_unknown_project():
    db = Mock()
    db.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = SimpleNamespace(data=[])
    user = AuthUser(user_id="user-1", email="user@example.test", is_active=True)

    with pytest.raises(HTTPException) as exc_info:
        await create_conversation(
            ConversationCreate(title="Plan", project_id="22222222-2222-2222-2222-222222222222"),
            current_user=user,
            db=db,
        )
    assert exc_info.value.status_code == 404
    db.table.return_value.insert.assert_not_called()


def test_list_conversation_messages_requires_auth():
    response = client.get("/api/v1/chat/conversations/11111111-1111-1111-1111-111111111111/messages")
    assert response.status_code == 401


def test_list_conversation_messages_validates_uuid(override_auth_and_db):
    user = AuthUser(user_id="user-a", email="a@example.test", is_active=True)
    override_auth_and_db(user, FakeDB())

    response = client.get("/api/v1/chat/conversations/not-a-uuid/messages")
    assert response.status_code == 422


def test_list_conversation_messages_returns_ordered_messages_for_owner(override_auth_and_db):
    conv_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    project_id = "22222222-2222-4222-8222-222222222222"
    user_a = AuthUser(user_id="user-a", email="a@example.test", is_active=True)
    db = FakeDB(
        conversations=[
            {
                "id": conv_id,
                "user_id": "user-a",
                "title": "Chat A",
                "project_id": project_id,
                "archived_at": None,
            }
        ],
        messages=[
            {
                "id": "m2",
                "conversation_id": conv_id,
                "role": "assistant",
                "content": "Second",
                "citations": [],
                "metadata": {},
                "created_at": "2026-12-28T10:00:02+00:00",
            },
            {
                "id": "m1",
                "conversation_id": conv_id,
                "role": "user",
                "content": "First",
                "citations": [],
                "metadata": {},
                "created_at": "2026-12-28T10:00:01+00:00",
            },
            {
                "id": "m-other",
                "conversation_id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
                "role": "user",
                "content": "Other conversation",
                "citations": [],
                "metadata": {},
                "created_at": "2026-12-28T10:00:00+00:00",
            },
        ],
    )
    override_auth_and_db(user_a, db)

    response = client.get(f"/api/v1/chat/conversations/{conv_id}/messages")

    assert response.status_code == 200
    body = response.json()
    assert body["project_id"] == project_id
    assert body["has_more"] is False
    assert body["next_cursor"] is None
    assert [(item["role"], item["content"]) for item in body["messages"]] == [
        ("user", "First"),
        ("assistant", "Second"),
    ]


def test_list_conversation_messages_rejects_other_user(override_auth_and_db):
    conv_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    user_b = AuthUser(user_id="user-b", email="b@example.test", is_active=True)
    db = FakeDB(
        conversations=[{"id": conv_id, "user_id": "user-a", "title": "Private", "archived_at": None}],
        messages=[
            {
                "id": "m1",
                "conversation_id": conv_id,
                "role": "user",
                "content": "Secret note",
                "created_at": "2026-12-28T10:00:01+00:00",
            }
        ],
    )
    override_auth_and_db(user_b, db)

    response = client.get(f"/api/v1/chat/conversations/{conv_id}/messages")

    assert response.status_code == 404
    assert response.json()["detail"] == "Conversation not found"
    assert "messages" not in db.queries


def test_list_conversation_messages_rejects_unknown_conversation(override_auth_and_db):
    user_a = AuthUser(user_id="user-a", email="a@example.test", is_active=True)
    db = FakeDB()
    override_auth_and_db(user_a, db)

    response = client.get("/api/v1/chat/conversations/99999999-9999-4999-8999-999999999999/messages")

    assert response.status_code == 404
    assert "messages" not in db.queries


def test_stream_chat_saves_user_and_assistant_messages_for_owner(override_auth_and_db):
    conv_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    user_a = AuthUser(user_id="user-a", email="a@example.test", is_active=True)
    db = FakeDB(
        conversations=[{"id": conv_id, "user_id": "user-a", "title": "Saved chat", "archived_at": None}],
    )
    override_auth_and_db(user_a, db)

    stream_resp = client.post(
        "/api/v1/chat/stream",
        json={"message": "What is the launch plan?", "conversation_id": conv_id},
    )

    assert stream_resp.status_code == 200
    assert "event: done" in stream_resp.text
    assert "data: [DONE]" in stream_resp.text
    message_ids, streamed_text = parse_sse_stream(stream_resp.text)
    assert message_ids is not None
    assert "user_message_id" in message_ids
    assert "assistant_message_id" in message_ids
    assert "What is the launch plan?" in streamed_text

    history_resp = client.get(f"/api/v1/chat/conversations/{conv_id}/messages")
    assert history_resp.status_code == 200
    messages = history_resp.json()["messages"]
    assert len(messages) == 2
    assert messages[0]["id"] == message_ids["user_message_id"]
    assert messages[0]["role"] == "user"
    assert messages[0]["content"] == "What is the launch plan?"
    assert messages[0]["conversation_id"] == conv_id
    assert messages[1]["id"] == message_ids["assistant_message_id"]
    assert messages[1]["role"] == "assistant"
    assert "What is the launch plan?" in messages[1]["content"]
    assert messages[1]["conversation_id"] == conv_id


def test_stream_chat_rejects_writing_to_other_users_conversation(override_auth_and_db):
    conv_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    user_b = AuthUser(user_id="user-b", email="b@example.test", is_active=True)
    db = FakeDB(
        conversations=[{"id": conv_id, "user_id": "user-a", "title": "Private", "archived_at": None}],
    )
    override_auth_and_db(user_b, db)

    response = client.post(
        "/api/v1/chat/stream",
        json={"message": "Injected message", "conversation_id": conv_id},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Conversation not found"
    assert db.tables["messages"] == []


def test_stream_chat_rejects_unknown_conversation(override_auth_and_db):
    user_a = AuthUser(user_id="user-a", email="a@example.test", is_active=True)
    db = FakeDB()
    override_auth_and_db(user_a, db)

    response = client.post(
        "/api/v1/chat/stream",
        json={"message": "Hello", "conversation_id": "99999999-9999-4999-8999-999999999999"},
    )

    assert response.status_code == 404
    assert db.tables["messages"] == []


def test_stream_chat_without_conversation_id_does_not_write_messages(override_auth_and_db):
    user_a = AuthUser(user_id="user-a", email="a@example.test", is_active=True)
    db = FakeDB()
    override_auth_and_db(user_a, db)

    response = client.post("/api/v1/chat/stream", json={"message": "Ephemeral hello"})

    assert response.status_code == 200
    text = "".join(
        json.loads(line[len("data: "):])["chunk"]
        for line in response.text.splitlines()
        if line.startswith("data: {")
    )
    assert "Ephemeral hello" in text
    assert db.tables["messages"] == []


def test_create_conversation_then_stream_and_read_back_with_project(override_auth_and_db):
    project_id = "22222222-2222-4222-8222-222222222222"
    user_a = AuthUser(user_id="user-a", email="a@example.test", is_active=True)
    db = FakeDB(projects=[{"id": project_id, "name": "Alpha", "status": "active"}])
    override_auth_and_db(user_a, db)

    create_resp = client.post(
        "/api/v1/chat/conversations",
        json={"title": "Alpha kickoff", "project_id": project_id},
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["project_id"] == project_id
    assert created["scope"] == "single_project"

    stream_resp = client.post(
        "/api/v1/chat/stream",
        json={"message": "Summarize risks", "project_id": project_id, "conversation_id": created["id"]},
    )
    assert stream_resp.status_code == 200

    history_resp = client.get(f"/api/v1/chat/conversations/{created['id']}/messages")
    assert history_resp.status_code == 200
    body = history_resp.json()
    assert body["project_id"] == project_id
    assert [m["role"] for m in body["messages"]] == ["user", "assistant"]


def test_list_conversations_includes_chats_from_archived_projects(override_auth_and_db):
    user_a = AuthUser(user_id="user-a", email="a@example.test", is_active=True)
    db = FakeDB(
        conversations=[
            {
                "id": "c-general",
                "user_id": "user-a",
                "title": "General",
                "project_id": None,
                "archived_at": None,
                "created_at": datetime(2026, 12, 28, 10, 0, tzinfo=timezone.utc).isoformat(),
            },
            {
                "id": "c-archived-project",
                "user_id": "user-a",
                "title": "Legacy project chat",
                "project_id": "proj-archived",
                "archived_at": None,
                "created_at": datetime(2026, 12, 28, 11, 0, tzinfo=timezone.utc).isoformat(),
            },
            {
                "id": "c-other-user",
                "user_id": "user-b",
                "title": "Other user",
                "project_id": None,
                "archived_at": None,
                "created_at": datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc).isoformat(),
            },
        ]
    )
    override_auth_and_db(user_a, db)

    response = client.get("/api/v1/chat/conversations")

    assert response.status_code == 200
    assert [c["id"] for c in response.json()] == ["c-archived-project", "c-general"]


def test_save_message_returns_500_when_insert_empty():
    db = Mock()
    db.table.return_value.insert.return_value.execute.return_value = SimpleNamespace(data=[])

    with pytest.raises(HTTPException) as exc_info:
        save_message(db, "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "user", "hello")

    assert exc_info.value.status_code == 500
    assert exc_info.value.detail == "Failed to save message"


@pytest.mark.asyncio
async def test_list_conversation_messages_does_not_query_messages_if_not_owner():
    db = Mock()
    conversations = Mock()
    conversations.select.return_value.eq.return_value.eq.return_value.limit.return_value.execute.return_value = (
        SimpleNamespace(data=[])
    )
    messages = Mock()
    db.table.side_effect = lambda name: conversations if name == "conversations" else messages
    user = AuthUser(user_id="user-b", email="b@example.test", is_active=True)

    with pytest.raises(HTTPException) as exc_info:
        await list_conversation_messages(
            "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
            current_user=user,
            db=db,
        )

    assert exc_info.value.status_code == 404
    conversations.select.return_value.eq.assert_called_with("id", "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
    conversations.select.return_value.eq.return_value.eq.assert_called_with("user_id", "user-b")
    messages.select.assert_not_called()


def test_chat_request_validates_regenerate_and_edit_targets():
    conv_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    msg_id = "11111111-1111-4111-8111-111111111111"
    other_id = "22222222-2222-4222-8222-222222222222"

    with pytest.raises(ValidationError):
        ChatRequest(message="hi", regenerate_message_id=msg_id)
    with pytest.raises(ValidationError):
        ChatRequest(message="hi", edit_message_id=msg_id)
    with pytest.raises(ValidationError):
        ChatRequest(
            message="hi",
            conversation_id=conv_id,
            regenerate_message_id=msg_id,
            edit_message_id=other_id,
        )


def test_regenerate_replaces_assistant_reply_without_inserting_user_message(override_auth_and_db):
    conv_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    user_msg_id = "11111111-1111-4111-8111-111111111111"
    assistant_msg_id = "22222222-2222-4222-8222-222222222222"
    user_a = AuthUser(user_id="user-a", email="a@example.test", is_active=True)
    db = FakeDB(
        conversations=[{"id": conv_id, "user_id": "user-a", "title": "Chat", "archived_at": None}],
        messages=[
            {
                "id": user_msg_id,
                "conversation_id": conv_id,
                "role": "user",
                "content": "Original question",
                "citations": [],
                "metadata": {},
                "created_at": "2026-12-28T10:00:01+00:00",
            },
            {
                "id": assistant_msg_id,
                "conversation_id": conv_id,
                "role": "assistant",
                "content": "Old reply",
                "citations": [{"title": "Stale citation"}],
                "metadata": {},
                "created_at": "2026-12-28T10:00:02+00:00",
            },
        ],
    )
    override_auth_and_db(user_a, db)

    stream_resp = client.post(
        "/api/v1/chat/stream",
        json={
            "message": "Original question",
            "conversation_id": conv_id,
            "regenerate_message_id": assistant_msg_id,
        },
    )

    assert stream_resp.status_code == 200
    message_ids, streamed_text = parse_sse_stream(stream_resp.text)
    assert message_ids == {"assistant_message_id": assistant_msg_id}
    assert "Original question" in streamed_text

    messages = client.get(f"/api/v1/chat/conversations/{conv_id}/messages").json()["messages"]
    assert len(messages) == 2
    assert messages[0]["id"] == user_msg_id
    assert messages[0]["content"] == "Original question"
    assert messages[1]["id"] == assistant_msg_id
    assert messages[1]["content"] == streamed_text
    assert messages[1]["citations"] == []


def test_regenerate_rejects_user_message_id(override_auth_and_db):
    conv_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    user_msg_id = "11111111-1111-4111-8111-111111111111"
    user_a = AuthUser(user_id="user-a", email="a@example.test", is_active=True)
    db = FakeDB(
        conversations=[{"id": conv_id, "user_id": "user-a", "title": "Chat", "archived_at": None}],
        messages=[
            {
                "id": user_msg_id,
                "conversation_id": conv_id,
                "role": "user",
                "content": "Prompt",
                "created_at": "2026-12-28T10:00:01+00:00",
            }
        ],
    )
    override_auth_and_db(user_a, db)

    resp = client.post(
        "/api/v1/chat/stream",
        json={
            "message": "Prompt",
            "conversation_id": conv_id,
            "regenerate_message_id": user_msg_id,
        },
    )

    assert resp.status_code == 400
    assert len(db.tables["messages"]) == 1


def test_regenerate_and_edit_reject_other_users_message_id(override_auth_and_db):
    conv_a = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    conv_b = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
    victim_user_msg = "11111111-1111-4111-8111-111111111111"
    victim_assistant_msg = "22222222-2222-4222-8222-222222222222"
    user_b = AuthUser(user_id="user-b", email="b@example.test", is_active=True)
    db = FakeDB(
        conversations=[
            {"id": conv_a, "user_id": "user-a", "title": "Victim chat", "archived_at": None},
            {"id": conv_b, "user_id": "user-b", "title": "Attacker chat", "archived_at": None},
        ],
        messages=[
            {
                "id": victim_user_msg,
                "conversation_id": conv_a,
                "role": "user",
                "content": "Victim prompt",
                "citations": [],
                "metadata": {},
                "created_at": "2026-12-28T10:00:01+00:00",
            },
            {
                "id": victim_assistant_msg,
                "conversation_id": conv_a,
                "role": "assistant",
                "content": "Victim reply",
                "citations": [],
                "metadata": {},
                "created_at": "2026-12-28T10:00:02+00:00",
            },
        ],
    )
    override_auth_and_db(user_b, db)

    regen_resp = client.post(
        "/api/v1/chat/stream",
        json={
            "message": "Tamper",
            "conversation_id": conv_b,
            "regenerate_message_id": victim_assistant_msg,
        },
    )
    assert regen_resp.status_code == 404
    assert regen_resp.json()["detail"] == "Message not found"

    edit_resp = client.post(
        "/api/v1/chat/stream",
        json={
            "message": "Tampered prompt",
            "conversation_id": conv_b,
            "edit_message_id": victim_user_msg,
        },
    )
    assert edit_resp.status_code == 404
    assert edit_resp.json()["detail"] == "Message not found"

    cursor_resp = client.get(
        f"/api/v1/chat/conversations/{conv_b}/messages",
        params={"before": victim_user_msg},
    )
    assert cursor_resp.status_code == 404
    assert cursor_resp.json()["detail"] == "Message not found"

    assert len(db.tables["messages"]) == 2
    assert db.tables["messages"][0]["content"] == "Victim prompt"
    assert db.tables["messages"][1]["content"] == "Victim reply"


def test_edit_updates_user_message_and_removes_later_replies(override_auth_and_db):
    conv_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    m1 = "11111111-1111-4111-8111-111111111111"
    m2 = "22222222-2222-4222-8222-222222222222"
    m3 = "33333333-3333-4333-8333-333333333333"
    m4 = "44444444-4444-4444-8444-444444444444"
    m5 = "55555555-5555-4555-8555-555555555555"
    user_a = AuthUser(user_id="user-a", email="a@example.test", is_active=True)
    db = FakeDB(
        conversations=[{"id": conv_id, "user_id": "user-a", "title": "Chat", "archived_at": None}],
        messages=[
            {"id": m1, "conversation_id": conv_id, "role": "user", "content": "Turn 1", "created_at": "2026-12-28T10:00:01+00:00"},
            {"id": m2, "conversation_id": conv_id, "role": "assistant", "content": "Reply 1", "created_at": "2026-12-28T10:00:02+00:00"},
            {"id": m3, "conversation_id": conv_id, "role": "user", "content": "Turn 2", "created_at": "2026-12-28T10:00:03+00:00"},
            {"id": m4, "conversation_id": conv_id, "role": "assistant", "content": "Reply 2", "created_at": "2026-12-28T10:00:04+00:00"},
            {"id": m5, "conversation_id": conv_id, "role": "user", "content": "Turn 3", "created_at": "2026-12-28T10:00:05+00:00"},
        ],
    )
    override_auth_and_db(user_a, db)

    stream_resp = client.post(
        "/api/v1/chat/stream",
        json={
            "message": "Turn 2 edited",
            "conversation_id": conv_id,
            "edit_message_id": m3,
        },
    )

    assert stream_resp.status_code == 200
    message_ids, streamed_text = parse_sse_stream(stream_resp.text)
    assert message_ids is not None
    assert message_ids["user_message_id"] == m3
    assert message_ids["assistant_message_id"] not in {m1, m2, m3, m4, m5}

    messages = client.get(f"/api/v1/chat/conversations/{conv_id}/messages").json()["messages"]
    assert [(m["id"], m["role"]) for m in messages] == [
        (m1, "user"),
        (m2, "assistant"),
        (m3, "user"),
        (message_ids["assistant_message_id"], "assistant"),
    ]
    assert messages[2]["content"] == "Turn 2 edited"
    assert messages[3]["content"] == streamed_text


def test_edit_rejects_assistant_message_id(override_auth_and_db):
    conv_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    assistant_msg_id = "22222222-2222-4222-8222-222222222222"
    user_a = AuthUser(user_id="user-a", email="a@example.test", is_active=True)
    db = FakeDB(
        conversations=[{"id": conv_id, "user_id": "user-a", "title": "Chat", "archived_at": None}],
        messages=[
            {
                "id": assistant_msg_id,
                "conversation_id": conv_id,
                "role": "assistant",
                "content": "Reply",
                "created_at": "2026-12-28T10:00:01+00:00",
            }
        ],
    )
    override_auth_and_db(user_a, db)

    resp = client.post(
        "/api/v1/chat/stream",
        json={
            "message": "Edited",
            "conversation_id": conv_id,
            "edit_message_id": assistant_msg_id,
        },
    )

    assert resp.status_code == 400
    assert db.tables["messages"][0]["content"] == "Reply"


def test_list_conversation_messages_pages_newest_first_with_tie_breaking(override_auth_and_db):
    conv_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    ids = [
        "11111111-1111-4111-8111-111111111111",
        "22222222-2222-4222-8222-222222222222",
        "33333333-3333-4333-8333-333333333333",
        "44444444-4444-4444-8444-444444444444",
        "55555555-5555-4555-8555-555555555555",
    ]
    user_a = AuthUser(user_id="user-a", email="a@example.test", is_active=True)
    db = FakeDB(
        conversations=[
            {"id": conv_id, "user_id": "user-a", "title": "Paged", "project_id": None, "archived_at": None}
        ],
        messages=[
            {"id": ids[0], "conversation_id": conv_id, "role": "user", "content": "M1", "created_at": "2026-12-28T10:00:01+00:00"},
            {"id": ids[1], "conversation_id": conv_id, "role": "assistant", "content": "M2", "created_at": "2026-12-28T10:00:02+00:00"},
            {"id": ids[2], "conversation_id": conv_id, "role": "user", "content": "M3", "created_at": "2026-12-28T10:00:02+00:00"},
            {"id": ids[3], "conversation_id": conv_id, "role": "assistant", "content": "M4", "created_at": "2026-12-28T10:00:03+00:00"},
            {"id": ids[4], "conversation_id": conv_id, "role": "user", "content": "M5", "created_at": "2026-12-28T10:00:04+00:00"},
        ],
    )
    override_auth_and_db(user_a, db)

    page1 = client.get(f"/api/v1/chat/conversations/{conv_id}/messages", params={"limit": 2}).json()
    assert [m["content"] for m in page1["messages"]] == ["M4", "M5"]
    assert page1["has_more"] is True
    assert page1["next_cursor"] == ids[3]
    assert page1["project_id"] is None

    page2 = client.get(
        f"/api/v1/chat/conversations/{conv_id}/messages",
        params={"limit": 2, "before": page1["next_cursor"]},
    ).json()
    assert [m["content"] for m in page2["messages"]] == ["M2", "M3"]
    assert page2["has_more"] is True
    assert page2["next_cursor"] == ids[1]

    page3 = client.get(
        f"/api/v1/chat/conversations/{conv_id}/messages",
        params={"limit": 2, "before": page2["next_cursor"]},
    ).json()
    assert [m["content"] for m in page3["messages"]] == ["M1"]
    assert page3["has_more"] is False
    assert page3["next_cursor"] is None


def test_list_conversation_messages_validates_limit_bounds(override_auth_and_db):
    conv_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    user_a = AuthUser(user_id="user-a", email="a@example.test", is_active=True)
    override_auth_and_db(user_a, FakeDB())

    assert client.get(f"/api/v1/chat/conversations/{conv_id}/messages", params={"limit": 0}).status_code == 422
    assert client.get(f"/api/v1/chat/conversations/{conv_id}/messages", params={"limit": 201}).status_code == 422
