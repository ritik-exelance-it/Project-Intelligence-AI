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


class ConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=500)
    project_id: Optional[UUID] = None


CONVERSATION_FIELDS = "id,title,scope,project_id,archived_at,created_at"
MESSAGE_FIELDS = "id,conversation_id,role,content,citations,metadata,created_at"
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
    current_user: AuthUser = Depends(get_user),
    db: Client = Depends(get_db),
) -> list[dict]:
    """Return ordered messages for a conversation owned by the current user."""
    require_owned_conversation(db, conversation_id, current_user.user_id)
    result = (
        db.table("messages")
        .select(MESSAGE_FIELDS)
        .eq("conversation_id", str(conversation_id))
        .order("created_at", desc=False)
        .execute()
    )
    return result.data or []


@router.post("/stream")
async def stream_chat(
    request: ChatRequest,
    current_user: AuthUser = Depends(get_user),
    db: Client = Depends(get_db),
) -> StreamingResponse:
    conversation_id: Optional[str] = None
    if request.conversation_id is not None:
        require_owned_conversation(db, request.conversation_id, current_user.user_id)
        conversation_id = str(request.conversation_id)
        save_message(db, conversation_id, "user", request.message)

    async def generate():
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
            if conversation_id is not None and sent:
                save_message(db, conversation_id, "assistant", "".join(sent))
            raise
        if conversation_id is not None:
            save_message(db, conversation_id, "assistant", response)
        yield "event: done\ndata: [DONE]\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
