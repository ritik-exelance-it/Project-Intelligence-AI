"""Chat streaming endpoint stub."""

import asyncio
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from supabase import Client

from app.api.deps import get_db, get_user
from app.core.security import AuthUser


router = APIRouter()


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=10000)
    project_id: Optional[UUID] = None


class ConversationCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=500)


@router.get("/conversations")
async def list_conversations(
    current_user: AuthUser = Depends(get_user),
    db: Client = Depends(get_db),
) -> list[dict]:
    result = (
        db.table("conversations")
        .select("id,title,scope,created_at")
        .eq("user_id", current_user.user_id)
        .order("created_at", desc=True)
        .execute()
    )
    return result.data or []


@router.post("/conversations", status_code=status.HTTP_201_CREATED)
async def create_conversation(
    request: ConversationCreate,
    current_user: AuthUser = Depends(get_user),
    db: Client = Depends(get_db),
) -> dict:
    result = (
        db.table("conversations")
        .insert({
            "user_id": current_user.user_id,
            "title": request.title,
            "scope": "all_projects",
        })
        .execute()
    )
    if not result.data:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create conversation",
        )
    return result.data[0]


class ConversationUpdate(BaseModel):
    title: str = Field(..., min_length=1, max_length=500)


@router.patch("/conversations/{conversation_id}")
async def rename_conversation(
    conversation_id: UUID,
    request: ConversationUpdate,
    current_user: AuthUser = Depends(get_user),
    db: Client = Depends(get_db),
) -> dict:
    result = (
        db.table("conversations")
        .update({"title": request.title.strip()})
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


@router.post("/stream")
async def stream_chat(
    request: ChatRequest,
    current_user: AuthUser = Depends(get_user),
) -> StreamingResponse:
    del current_user

    async def generate():
        response = (
            "Chat streaming is ready. "
            "The retrieval and language-model pipeline is the next implementation step. "
            f"Received: {request.message}"
        )
        import json
        for chunk in (response[i:i + 24] for i in range(0, len(response), 24)):
            yield f"data: {json.dumps({'chunk': chunk}, ensure_ascii=False)}\n\n"
            await asyncio.sleep(0.02)
        yield "event: done\ndata: [DONE]\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
