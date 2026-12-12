import asyncio
import json
import logging
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from app.api.v1.dependencies import CurrentUser, DatabaseSession
from app.domain.image_processing.quality import mean_brightness
from app.domain.sources import FrameTooLargeError, InvalidFrameError, decode_frame
from app.security import InvalidTokenError, decode_access_token
from app.services.auth_service import get_user_by_id
from app.services.recording_review import append_frame, build_report, frame_bytes
from app.services.session_service import SessionNotFoundError, get_session
from app.storage.database import SessionLocal
from app.storage.models import Series


router = APIRouter(tags=["Stream"])
logger = logging.getLogger(__name__)


class StreamAccessError(PermissionError):
    pass


def parse_auth_message(message: dict) -> str:
    raw = message.get("text")
    if not isinstance(raw, str) or len(raw) > 4096:
        raise StreamAccessError()

    try:
        payload = json.loads(raw)
    except ValueError as exc:
        raise StreamAccessError() from exc

    token = payload.get("access_token") if isinstance(payload, dict) else None
    if not isinstance(token, str) or not token:
        raise StreamAccessError()
    return token


def check_stream(db, session_id, token, *, lock=False):
    user_id = decode_access_token(token)
    user = get_user_by_id(db=db, user_id=user_id)
    if user is None or not user.is_active:
        raise StreamAccessError()

    session = get_session(
        db=db, session_id=session_id, user_id=user_id, lock=lock,
    )
    if session.source_type != "browser" or session.status != "processing":
        raise StreamAccessError()


def authorize_stream(token, session_id):
    with SessionLocal() as db:
        check_stream(db, session_id, token)


def process_stream_frame(data: bytes):
    frame = decode_frame(data)
    return {
        "width": frame.width,
        "height": frame.height,
        "mean_brightness": mean_brightness(frame),
    }


def save_frame(session_id, token, data):
    info = process_stream_frame(data)
    with SessionLocal() as db:
        check_stream(db, session_id, token, lock=True)
        series_id = db.scalar(
            select(Series.id).where(
                Series.session_id == session_id,
                Series.status == "active",
            )
        )
        number = append_frame(session_id, series_id, data)
    return {**info, "recording_number": number}


@router.websocket("/sessions/{session_id}/stream")
async def receive_stream(websocket: WebSocket, session_id: UUID):
    await websocket.accept()
    try:
        message = await asyncio.wait_for(websocket.receive(), 10)
        if message["type"] == "websocket.disconnect":
            return

        token = parse_auth_message(message)
        await run_in_threadpool(authorize_stream, token, session_id)
        await websocket.send_json({"type": "ready", "session_id": str(session_id)})

        received = 0
        while True:
            message = await asyncio.wait_for(websocket.receive(), 30)
            if message["type"] == "websocket.disconnect":
                return

            data = message.get("bytes")
            if data is None:
                await websocket.close(code=1003, reason="Binary frames required")
                return

            try:
                info = await run_in_threadpool(save_frame, session_id, token, data)
            except FrameTooLargeError:
                await websocket.close(code=1009, reason="Frame too large")
                return
            except InvalidFrameError:
                await websocket.send_json({"type": "error", "code": "invalid_frame"})
                continue

            received += 1
            await websocket.send_json({
                "type": "frame_received",
                "frame_number": received,
                **info,
            })

    except WebSocketDisconnect:
        return
    except (StreamAccessError, InvalidTokenError, SessionNotFoundError):
        await websocket.close(code=1008, reason="Access denied")
    except TimeoutError:
        await websocket.close(code=1008, reason="Connection timeout")
    except Exception:
        logger.exception("Stream failed for session %s", session_id)
        await websocket.close(code=1011, reason="Internal server error")


def require_completed(db, session_id, user_id):
    try:
        session = get_session(db=db, session_id=session_id, user_id=user_id)
    except SessionNotFoundError as exc:
        raise HTTPException(404, "Сессия не найдена.") from exc

    if session.status != "completed":
        raise HTTPException(409, "Разбор доступен после завершения сессии.")


@router.post("/sessions/{session_id}/review")
def review(
    session_id: UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
    series_id: UUID | None = None,
):
    require_completed(db, session_id, current_user.id)

    if series_id is not None:
        series = db.scalar(
            select(Series.id).where(
                Series.id == series_id,
                Series.session_id == session_id,
                Series.status == "completed",
            )
        )
        if series is None:
            raise HTTPException(404, "Завершённая серия не найдена.")

    # Распознавание может занять время. Соединение PostgreSQL уже не нужно.
    db.close()
    try:
        return build_report(session_id, series_id)
    except (FileNotFoundError, ImportError, ValueError) as exc:
        logger.exception("Cannot build recording review")
        raise HTTPException(503, str(exc)) from exc
    except RuntimeError as exc:
        logger.exception("Inference failed")
        raise HTTPException(
            503, "Ошибка запуска модели. Проверьте веса и устройство YOLO_DEVICE."
        ) from exc


@router.get("/sessions/{session_id}/review/frames/{number}")
def review_image(
    session_id: UUID,
    number: int,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    require_completed(db, session_id, current_user.id)
    data = frame_bytes(session_id, number)
    if data is None:
        raise HTTPException(404, "Кадр отсутствует.")

    mime = "image/png" if data.startswith(b"\x89PNG") else "image/jpeg"
    return Response(data, media_type=mime, headers={"Cache-Control": "private"})