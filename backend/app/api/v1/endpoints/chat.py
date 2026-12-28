"""Chat streaming endpoint stub."""

import asyncio
import json
import re
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from supabase import Client

from app.api.deps import get_db, get_user
from app.core.security import AuthUser


router = APIRouter()


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=10000)
    project_id: Optional[UUID] = None
    conversation_id: Optional[UUID] = None
    regenerate_message_id: Optional[UUID] = None
    edit_message_id: Optional[UUID] = None

    @model_validator(mode="after")
    def validate_message_targets(self) -> "ChatRequest":
        if self.regenerate_message_id is not None and self.edit_message_id is not None:
            raise ValueError("Cannot regenerate and edit a message in the same request")
        if (
            self.regenerate_message_id is not None or self.edit_message_id is not None
        ) and self.conversation_id is None:
            raise ValueError("conversation_id is required when regenerating or editing a message")
        return self


class ConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=500)
    project_id: Optional[UUID] = None


CONVERSATION_FIELDS = "id,title,scope,project_id,archived_at,created_at"
MESSAGE_FIELDS = "id,conversation_id,role,content,citations,metadata,created_at"
DEFAULT_MESSAGE_PAGE_SIZE = 50
MAX_MESSAGE_PAGE_SIZE = 200
SEARCH_CONVERSATION_LIMIT = 500
SEARCH_RESULT_LIMIT = 50
SNIPPET_RADIUS = 60


def require_owned_conversation(db: Client, conversation_id: UUID, user_id: str) -> dict:
    """Return the conversation row if it belongs to user_id, else raise 404."""
    result = (
        db.table("conversations")
        .select(CONVERSATION_FIELDS)
        .eq("id", str(conversation_id))
        .eq("user_id", user_id)
        .limit(1)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    return result.data[0]


def require_conversation_message(
    db: Client,
    conversation_id: str,
    message_id: UUID,
    *,
    expected_role: Optional[str] = None,
) -> dict:
    """Return a message row belonging to conversation_id, else raise 404 (or 400 on role mismatch)."""
    result = (
        db.table("messages")
        .select(MESSAGE_FIELDS)
        .eq("id", str(message_id))
        .eq("conversation_id", conversation_id)
        .limit(1)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found")
    message = result.data[0]
    if expected_role is not None and message.get("role") != expected_role:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Message must be a {expected_role} message",
        )
    return message


def save_message(db: Client, conversation_id: str, role: str, content: str) -> dict:
    """Persist a single chat message row."""
    result = (
        db.table("messages")
        .insert({"conversation_id": conversation_id, "role": role, "content": content})
        .execute()
    )
    if not result.data:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save message",
        )
    return result.data[0]


def update_message_content(
    db: Client,
    conversation_id: str,
    message_id: str,
    content: str,
    *,
    clear_citations: bool = False,
) -> dict:
    """Update a message's content scoped to its conversation."""
    changes: dict = {"content": content}
    if clear_citations:
        changes["citations"] = []
    result = (
        db.table("messages")
        .update(changes)
        .eq("id", message_id)
        .eq("conversation_id", conversation_id)
        .execute()
    )
    if not result.data:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update message",
        )
    return result.data[0]


def delete_messages_after(db: Client, conversation_id: str, target_message: dict) -> list[str]:
    """Delete all messages in conversation_id ordered after target_message."""
    rows = (
        db.table("messages")
        .select("id,created_at")
        .eq("conversation_id", conversation_id)
        .gte("created_at", target_message["created_at"])
        .order("created_at", desc=False)
        .order("id", desc=False)
        .execute()
    ).data or []
    target_id = target_message["id"]
    target_index = next((idx for idx, row in enumerate(rows) if row.get("id") == target_id), None)
    if target_index is None:
        return []
    ids_to_delete = [row["id"] for row in rows[target_index + 1 :]]
    if not ids_to_delete:
        return []
    (
        db.table("messages")
        .delete()
        .eq("conversation_id", conversation_id)
        .in_("id", ids_to_delete)
        .execute()
    )
    return ids_to_delete


def format_postgrest_timestamp(raw: str) -> str:
    """Normalize ISO timestamps to UTC 'Z' form for safe PostgREST filter strings."""
    return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


@router.get("/conversations")
async def list_conversations(
    archived: bool = Query(False),
    current_user: AuthUser = Depends(get_user),
    db: Client = Depends(get_db),
) -> list[dict]:
    query = db.table("conversations").select(CONVERSATION_FIELDS).eq("user_id", current_user.user_id)
    query = query.not_.is_("archived_at", "null") if archived else query.is_("archived_at", "null")
    result = query.order("created_at", desc=True).execute()
    return result.data or []


def normalize_search_term(raw: str) -> str:
    """Strip LIKE/PostgREST wildcard characters so user input is matched literally."""
    return " ".join(re.sub(r"[%_*\\]", " ", raw).split())


def build_snippet(content: str, term: str) -> str:
    position = content.lower().find(term.lower())
    if position < 0:
        return content[: SNIPPET_RADIUS * 2].strip()
    start = max(position - SNIPPET_RADIUS, 0)
    end = min(position + len(term) + SNIPPET_RADIUS, len(content))
    snippet = " ".join(content[start:end].split())
    return f"{'...' if start > 0 else ''}{snippet}{'...' if end < len(content) else ''}"


@router.get("/conversations/search")
async def search_conversations(
    q: str = Query(..., min_length=1, max_length=200),
    current_user: AuthUser = Depends(get_user),
    db: Client = Depends(get_db),
) -> list[dict]:
    """Search the current user's chat titles and message text by keyword."""
    term = normalize_search_term(q)
    if not term:
        return []

    conversations = (
        db.table("conversations")
        .select(CONVERSATION_FIELDS)
        .eq("user_id", current_user.user_id)
        .order("created_at", desc=True)
        .limit(SEARCH_CONVERSATION_LIMIT)
        .execute()
    ).data or []
    if not conversations:
        return []

    by_id = {conversation["id"]: conversation for conversation in conversations}
    snippets: dict[str, str] = {}
    messages = (
        db.table("messages")
        .select("conversation_id,content")
        .in_("conversation_id", list(by_id))
        .ilike("content", f"%{term}%")
        .order("created_at", desc=True)
        .limit(SEARCH_RESULT_LIMIT * 4)
        .execute()
    ).data or []
    for message in messages:
        conversation_id = message.get("conversation_id")
        if conversation_id in by_id and conversation_id not in snippets:
            snippets[conversation_id] = build_snippet(message.get("content") or "", term)

    lowered = term.lower()
    results = []
    for conversation in conversations:
        title_match = lowered in (conversation.get("title") or "").lower()
        if title_match or conversation["id"] in snippets:
            results.append({**conversation, "snippet": snippets.get(conversation["id"])})
        if len(results) >= SEARCH_RESULT_LIMIT:
            break
    return results


@router.post("/conversations", status_code=status.HTTP_201_CREATED)
async def create_conversation(
    request: ConversationCreate,
    current_user: AuthUser = Depends(get_user),
    db: Client = Depends(get_db),
) -> dict:
    row = {"user_id": current_user.user_id, "title": request.title, "scope": "all_projects"}
    if request.project_id is not None:
        project = db.table("projects").select("id").eq("id", str(request.project_id)).limit(1).execute()
        if not project.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
        row.update({"project_id": str(request.project_id), "scope": "single_project"})

    result = db.table("conversations").insert(row).execute()
    if not result.data:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create conversation",
        )
    return result.data[0]


class ConversationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Optional[str] = Field(None, min_length=1, max_length=500)
    archived: Optional[bool] = None

    @model_validator(mode="after")
    def require_change(self) -> "ConversationUpdate":
        if self.title is not None and not self.title.strip():
            raise ValueError("Title cannot be blank")
        if self.title is None and self.archived is None:
            raise ValueError("Provide a title or archived flag")
        return self


@router.patch("/conversations/{conversation_id}")
async def update_conversation(
    conversation_id: UUID,
    request: ConversationUpdate,
    current_user: AuthUser = Depends(get_user),
    db: Client = Depends(get_db),
) -> dict:
    changes: dict = {}
    if request.title is not None:
        changes["title"] = request.title.strip()
    if request.archived is not None:
        changes["archived_at"] = datetime.now(timezone.utc).isoformat() if request.archived else None

    result = (
        db.table("conversations")
        .update(changes)
        .eq("id", str(conversation_id))
        .eq("user_id", current_user.user_id)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    return result.data[0]


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: UUID,
    current_user: AuthUser = Depends(get_user),
    db: Client = Depends(get_db),
) -> None:
    result = (
        db.table("conversations")
        .delete()
        .eq("id", str(conversation_id))
        .eq("user_id", current_user.user_id)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")


@router.get("/conversations/{conversation_id}/messages")
async def list_conversation_messages(
    conversation_id: UUID,
    limit: int = Query(DEFAULT_MESSAGE_PAGE_SIZE, ge=1, le=MAX_MESSAGE_PAGE_SIZE),
    before: Optional[UUID] = Query(None),
    current_user: AuthUser = Depends(get_user),
    db: Client = Depends(get_db),
) -> dict:
    """Return a page of the newest messages (ordered oldest-to-newest) for an owned conversation."""
    conversation = require_owned_conversation(db, conversation_id, current_user.user_id)
    query = db.table("messages").select(MESSAGE_FIELDS).eq("conversation_id", str(conversation_id))
    if before is not None:
        cursor = require_conversation_message(db, str(conversation_id), before)
        cursor_ts = format_postgrest_timestamp(cursor["created_at"])
        cursor_id = cursor["id"]
        query = query.or_(
            f"created_at.lt.{cursor_ts},and(created_at.eq.{cursor_ts},id.lt.{cursor_id})"
        )

    rows = (
        query.order("created_at", desc=True)
        .order("id", desc=True)
        .limit(limit + 1)
        .execute()
    ).data or []
    has_more = len(rows) > limit
    page = rows[:limit]
    next_cursor = page[-1]["id"] if has_more and page else None
    page.reverse()
    return {
        "messages": page,
        "has_more": has_more,
        "next_cursor": next_cursor,
        "project_id": conversation.get("project_id"),
    }


@router.post("/stream")
async def stream_chat(
    request: ChatRequest,
    current_user: AuthUser = Depends(get_user),
    db: Client = Depends(get_db),
) -> StreamingResponse:
    conversation_id: Optional[str] = None
    user_message_id: Optional[str] = None
    assistant_message_id: Optional[str] = None
    is_regenerate = request.regenerate_message_id is not None

    if request.conversation_id is not None:
        require_owned_conversation(db, request.conversation_id, current_user.user_id)
        conversation_id = str(request.conversation_id)

        if request.regenerate_message_id is not None:
            assistant_row = require_conversation_message(
                db,
                conversation_id,
                request.regenerate_message_id,
                expected_role="assistant",
            )
            assistant_message_id = assistant_row["id"]
        elif request.edit_message_id is not None:
            user_row = require_conversation_message(
                db,
                conversation_id,
                request.edit_message_id,
                expected_role="user",
            )
            update_message_content(db, conversation_id, user_row["id"], request.message)
            delete_messages_after(db, conversation_id, user_row)
            user_message_id = user_row["id"]
            assistant_row = save_message(db, conversation_id, "assistant", "")
            assistant_message_id = assistant_row["id"]
        else:
            user_row = save_message(db, conversation_id, "user", request.message)
            assistant_row = save_message(db, conversation_id, "assistant", "")
            user_message_id = user_row["id"]
            assistant_message_id = assistant_row["id"]

    async def generate():
        if assistant_message_id is not None:
            id_payload: dict[str, str] = {"assistant_message_id": assistant_message_id}
            if user_message_id is not None:
                id_payload["user_message_id"] = user_message_id
            yield f"event: message_ids\ndata: {json.dumps(id_payload)}\n\n"

        response = (
            "Chat streaming is ready. "
            "The retrieval and language-model pipeline is the next implementation step. "
            f"Received: {request.message}"
        )
        sent: list[str] = []
        try:
            for chunk in (response[i:i + 24] for i in range(0, len(response), 24)):
                sent.append(chunk)
                yield f"data: {json.dumps({'chunk': chunk}, ensure_ascii=False)}\n\n"
                await asyncio.sleep(0.02)
        except BaseException:
            if conversation_id is not None and assistant_message_id is not None and sent:
                update_message_content(
                    db,
                    conversation_id,
                    assistant_message_id,
                    "".join(sent),
                    clear_citations=is_regenerate,
                )
            raise
        if conversation_id is not None and assistant_message_id is not None:
            update_message_content(
                db,
                conversation_id,
                assistant_message_id,
                response,
                clear_citations=is_regenerate,
            )
        yield "event: done\ndata: [DONE]\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
