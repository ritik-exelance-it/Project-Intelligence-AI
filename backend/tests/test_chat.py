"""Tests for chat endpoint auth and input validation."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.v1.endpoints.chat import (
    ChatRequest,
    ConversationCreate,
    ConversationUpdate,
    build_snippet,
    create_conversation,
    normalize_search_term,
    search_conversations,
    update_conversation,
)
from app.core.security import AuthUser
from app.main import app

client = TestClient(app)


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
