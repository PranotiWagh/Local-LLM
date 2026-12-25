"""FastAPI application for the local Ollama chatbot."""

import json
import sqlite3
from pathlib import Path
from typing import AsyncIterator, Optional

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Response, status
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import auth, database

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"
OLLAMA_URL = "http://127.0.0.1:11434"

app = FastAPI(title="Local Ollama Chatbot")
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=1, max_length=100)
    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=8, max_length=200)


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=200)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=20_000)
    model: str = Field(min_length=1, max_length=200)
    conversation_id: Optional[int] = None


def public_user(user: dict) -> dict:
    return {
        "id": user["id"],
        "full_name": user["full_name"],
        "username": user["username"],
    }


@app.get("/", include_in_schema=False)
async def home() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/login", include_in_schema=False)
async def login_page() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "login.html")


@app.get("/register", include_in_schema=False)
async def register_page() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "register.html")


@app.get("/chat", include_in_schema=False)
async def chat_page() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "chat.html")


@app.post("/api/register", status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterRequest) -> dict:
    full_name = payload.full_name.strip()
    username = payload.username.strip()
    if not full_name or not username:
        raise HTTPException(status_code=422, detail="Name and username are required.")

    password_hash, salt = auth.hash_password(payload.password)
    try:
        user_id = database.create_user(full_name, username, password_hash, salt)
    except sqlite3.IntegrityError as exc:
        if database.get_user_by_username(username) is not None:
            raise HTTPException(
                status_code=409, detail="That username is already registered."
            ) from exc
        raise

    user = database.get_user_by_id(user_id)
    if user is None:
        raise RuntimeError("The newly created user could not be loaded.")
    token = auth.create_session(user_id)
    return {"token": token, "user": public_user(dict(user))}


@app.post("/api/login")
async def login(payload: LoginRequest) -> dict:
    user = database.get_user_by_username(payload.username.strip())
    if user is None or not auth.verify_password(
        payload.password, user["password_hash"], user["salt"]
    ):
        raise HTTPException(status_code=401, detail="Incorrect username or password.")
    return {
        "token": auth.create_session(int(user["id"])),
        "user": public_user(dict(user)),
    }


@app.post("/api/logout")
async def logout(
    user: dict = Depends(auth.get_current_user),
    authorization: Optional[str] = Header(default=None),
) -> dict:
    del user
    # The token is extracted in the dependency; repeat the header for revocation.
    if authorization:
        _, _, token = authorization.partition(" ")
        database.delete_session(token.strip())
    return {"ok": True}


@app.get("/api/me")
async def me(user: dict = Depends(auth.get_current_user)) -> dict:
    return {"user": public_user(user)}


@app.get("/api/models")
async def models(user: dict = Depends(auth.get_current_user)) -> dict:
    del user
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            response = await client.get(f"{OLLAMA_URL}/api/tags")
            response.raise_for_status()
            payload = response.json()
    except (httpx.RequestError, httpx.HTTPStatusError, ValueError):
        return {"ollama_online": False, "models": []}

    models_list = [
        model["name"]
        for model in payload.get("models", [])
        if isinstance(model, dict) and isinstance(model.get("name"), str)
    ]
    return {"ollama_online": True, "models": models_list}


@app.get("/api/conversations")
async def conversations(user: dict = Depends(auth.get_current_user)) -> dict:
    rows = database.list_conversations(int(user["id"]))
    return {"conversations": [dict(row) for row in rows]}


@app.get("/api/conversations/{conversation_id}/messages")
async def conversation_messages(
    conversation_id: int, user: dict = Depends(auth.get_current_user)
) -> dict:
    conversation = database.get_conversation(conversation_id, int(user["id"]))
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return {"messages": [dict(row) for row in database.list_messages(conversation_id)]}


@app.delete("/api/conversations/{conversation_id}")
async def remove_conversation(
    conversation_id: int, user: dict = Depends(auth.get_current_user)
) -> Response:
    if not database.delete_conversation(conversation_id, int(user["id"])):
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.post("/api/chat")
async def chat(
    payload: ChatRequest, user: dict = Depends(auth.get_current_user)
) -> StreamingResponse:
    message = payload.message.strip()
    if not message:
        raise HTTPException(status_code=422, detail="Message cannot be empty.")

    conversation = None
    if payload.conversation_id is not None:
        conversation = database.get_conversation(
            payload.conversation_id, int(user["id"])
        )
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        conversation_id = int(conversation["id"])
        model = str(conversation["model"])
    else:
        model = payload.model.strip()
        if not model:
            raise HTTPException(status_code=422, detail="Choose an Ollama model.")
        title = message[:60].strip() or "New conversation"
        conversation_id = database.create_conversation(
            int(user["id"]), title, model
        )

    database.add_message(conversation_id, "user", message)
    thread = database.list_messages(conversation_id)
    ollama_messages = [
        {"role": row["role"], "content": row["content"]} for row in thread
    ]

    async def stream_reply() -> AsyncIterator[str]:
        reply_parts: list[str] = []
        try:
            async with httpx.AsyncClient(timeout=None) as client:
                async with client.stream(
                    "POST",
                    f"{OLLAMA_URL}/api/chat",
                    json={
                        "model": model,
                        "messages": ollama_messages,
                        "stream": True,
                    },
                ) as response:
                    response.raise_for_status()
                    async for line in response.aiter_lines():
                        if not line:
                            continue
                        chunk = json.loads(line)
                        if "error" in chunk:
                            raise RuntimeError(str(chunk["error"]))
                        content = chunk.get("message", {}).get("content", "")
                        if content:
                            reply_parts.append(content)
                            yield content
        except (httpx.RequestError, httpx.HTTPStatusError, json.JSONDecodeError, RuntimeError) as exc:
            if not reply_parts:
                yield f"\n\n[Ollama is unavailable or returned an error: {exc}]"
            return

        if reply_parts:
            database.add_message(conversation_id, "assistant", "".join(reply_parts))

    return StreamingResponse(
        stream_reply(),
        media_type="text/plain; charset=utf-8",
        headers={"X-Conversation-Id": str(conversation_id)},
    )
