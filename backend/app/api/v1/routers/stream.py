import asyncio
import json
import logging
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from app.api.v1.dependencies import CurrentUser, DatabaseSession
from app.domain.image_processing.quality import mean_brightness
from app.domain.sources import FrameTooLargeError, InvalidFrameError, decode_frame
from app.security import InvalidTokenError, decode_access_token
from app.services.auth_service import get_user_by_id
from app.services.recording_service import (
    RecognitionUnavailableError,
    append_frame,
    frame_count,
    read_frame,
    recognize_recorded_frame,
)
from app.services.session_service import SessionNotFoundError, get_session
from app.storage.database import SessionLocal


router = APIRouter(tags=["Stream"])
logger = logging.getLogger(__name__)

AUTH_TIMEOUT_SECONDS = 10
FRAME_TIMEOUT_SECONDS = 30


class StreamAccessError(PermissionError):
    """Подключение к видеопотоку запрещено."""


def parse_auth_message(message: dict) -> str:
    raw = message.get("text")

    if not isinstance(raw, str) or len(raw) > 4096:
        raise StreamAccessError("Invalid authentication message")

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise StreamAccessError("Invalid authentication message") from exc

    if not isinstance(payload, dict):
        raise StreamAccessError("Invalid authentication message")

    token = payload.get("access_token")
    if not isinstance(token, str) or not token:
        raise StreamAccessError("Access token is required")

    return token


def check_stream_access(db, token: str, session_id: UUID, *, lock: bool = False):
    user_id = decode_access_token(token)
    user = get_user_by_id(db=db, user_id=user_id)

    if user is None or not user.is_active:
        raise StreamAccessError("Invalid user")

    session = get_session(
        db=db,
        session_id=session_id,
        user_id=user_id,
        lock=lock,
    )

    if session.source_type != "browser":
        raise StreamAccessError("Session source is not browser")

    if session.status not in ("created", "processing"):
        raise StreamAccessError("Session is not available")


def authorize_stream(token: str, session_id: UUID) -> None:
    with SessionLocal() as db:
        check_stream_access(db, token, session_id)


def process_stream_frame(data: bytes) -> dict[str, int | float]:
    frame = decode_frame(data)
    return {
        "width": frame.width,
        "height": frame.height,
        "mean_brightness": mean_brightness(frame),
    }


def save_stream_frame(
    token: str,
    session_id: UUID,
    data: bytes,
) -> dict[str, int | float]:
    result = process_stream_frame(data)

    with SessionLocal() as db:
        # Завершение сессии и запись очередного кадра используют
        # одну блокировку строки сессии. После закрытия кадры не добавляются.
        check_stream_access(db, token, session_id, lock=True)
        number = append_frame(session_id, data)

    return {**result, "recording_number": number}


@router.websocket("/sessions/{session_id}/stream")
async def receive_stream(websocket: WebSocket, session_id: UUID):
    await websocket.accept()

    try:
        message = await asyncio.wait_for(
            websocket.receive(),
            timeout=AUTH_TIMEOUT_SECONDS,
        )
        if message["type"] == "websocket.disconnect":
            return

        token = parse_auth_message(message)
        await run_in_threadpool(authorize_stream, token, session_id)

        await websocket.send_json({
            "type": "ready",
            "session_id": str(session_id),
        })

        frame_number = 0

        while True:
            message = await asyncio.wait_for(
                websocket.receive(),
                timeout=FRAME_TIMEOUT_SECONDS,
            )

            if message["type"] == "websocket.disconnect":
                return

            data = message.get("bytes")
            if data is None:
                await websocket.close(code=1003, reason="Binary frames required")
                return

            try:
                result = await run_in_threadpool(
                    save_stream_frame,
                    token,
                    session_id,
                    data,
                )
            except FrameTooLargeError:
                await websocket.close(code=1009, reason="Frame too large")
                return
            except InvalidFrameError:
                await websocket.send_json({
                    "type": "error",
                    "code": "invalid_frame",
                })
                continue

            frame_number += 1
            await websocket.send_json({
                "type": "frame_received",
                "frame_number": frame_number,
                **result,
            })

    except WebSocketDisconnect:
        return
    except (InvalidTokenError, StreamAccessError, SessionNotFoundError):
        await websocket.close(code=1008, reason="Access denied")
    except TimeoutError:
        await websocket.close(code=1008, reason="Connection timeout")
    except Exception:
        logger.exception("Unexpected stream error for session %s", session_id)
        await websocket.close(code=1011, reason="Internal server error")


def require_completed_session(db, session_id: UUID, user_id: UUID) -> None:
    try:
        session = get_session(
            db=db,
            session_id=session_id,
            user_id=user_id,
        )
    except SessionNotFoundError as exc:
        raise HTTPException(404, "Сессия не найдена.") from exc

    if session.status != "completed":
        raise HTTPException(409, "Запись доступна после завершения сессии.")


@router.get("/sessions/{session_id}/recording")
def get_recording(
    session_id: UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    require_completed_session(db, session_id, current_user.id)
    return {"frame_count": frame_count(session_id)}


@router.get(
    "/sessions/{session_id}/recording/frames/{number}",
    response_class=Response,
)
def get_recognized_frame(
    session_id: UUID,
    number: int,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    require_completed_session(db, session_id, current_user.id)

    # После проверки владельца соединение с PostgreSQL больше
    # не требуется, в том числе при первом запуске модели на GPU.
    db.close()

    data = read_frame(session_id, number)
    if data is None:
        raise HTTPException(404, "Кадр отсутствует в записи.")

    try:
        jpeg = recognize_recorded_frame(data)
    except RecognitionUnavailableError as exc:
        raise HTTPException(503, str(exc)) from exc

    return Response(
        content=jpeg,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, no-store"},
    )