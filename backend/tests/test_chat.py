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
    create_conversation,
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
