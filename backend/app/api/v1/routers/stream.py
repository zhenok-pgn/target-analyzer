import asyncio
import json
import logging
from uuid import UUID

from fastapi import (
    APIRouter,
    WebSocket,
    WebSocketDisconnect,
)
from starlette.concurrency import run_in_threadpool

from app.domain.sources import (
    FrameTooLargeError,
    InvalidFrameError,
    decode_frame,
)
from app.security import (
    InvalidTokenError,
    decode_access_token,
)
from app.services.auth_service import get_user_by_id
from app.services.session_service import (
    SessionNotFoundError,
    get_session,
)
from app.storage.database import SessionLocal
from app.domain.image_processing.quality import mean_brightness


router = APIRouter(
    tags=["Stream"],
)

logger = logging.getLogger(__name__)


AUTH_TIMEOUT_SECONDS = 10
FRAME_TIMEOUT_SECONDS = 30


class StreamAccessError(PermissionError):
    """Подключение к видеопотоку запрещено."""


def authorize_stream(
    token: str,
    session_id: UUID,
) -> None:
    """
    Проверяет токен, пользователя,
    принадлежность и состояние сессии.

    Не удерживает соединение с БД между кадрами.
    """

    user_id = decode_access_token(
        token
    )

    with SessionLocal() as db:

        user = get_user_by_id(
            db=db,
            user_id=user_id,
        )

        if user is None or not user.is_active:
            raise StreamAccessError(
                "Invalid user"
            )

        session = get_session(
            db=db,
            session_id=session_id,
            user_id=user_id,
        )

        if session.source_type != "browser":
            raise StreamAccessError(
                "Session source is not browser"
            )

        if session.status not in (
            "created",
            "processing",
        ):
            raise StreamAccessError(
                "Session is not available"
            )


def parse_auth_message(message: dict) -> str:
    """Извлекает JWT из первого сообщения."""

    raw = message.get("text")

    if (
        not isinstance(raw, str)
        or len(raw) > 4096
    ):
        raise StreamAccessError(
            "Invalid authentication message"
        )

    try:
        payload = json.loads(raw)

    except json.JSONDecodeError as exc:
        raise StreamAccessError(
            "Invalid authentication message"
        ) from exc

    if not isinstance(payload, dict):
        raise StreamAccessError(
            "Invalid authentication message"
        )

    token = payload.get(
        "access_token"
    )

    if not isinstance(token, str) or not token:
        raise StreamAccessError(
            "Access token is required"
        )

    return token


def process_stream_frame(data: bytes) -> dict[str, int | float]:
    """Декодирует кадр и готовит результат для ответа WebSocket."""
    frame = decode_frame(data)

    return {
        "width": frame.width,
        "height": frame.height,
        "mean_brightness": mean_brightness(frame),
    }

@router.websocket(
    "/sessions/{session_id}/stream"
)
async def receive_stream(
    websocket: WebSocket,
    session_id: UUID,
):
    """Принимает последовательность бинарных кадров."""

    await websocket.accept()

    try:
        auth_message = await asyncio.wait_for(
            websocket.receive(),
            timeout=AUTH_TIMEOUT_SECONDS,
        )

        if (
            auth_message["type"]
            == "websocket.disconnect"
        ):
            return

        token = parse_auth_message(
            auth_message
        )

        await run_in_threadpool(
            authorize_stream,
            token,
            session_id,
        )

        await websocket.send_json(
            {
                "type": "ready",
                "session_id": str(session_id),
            }
        )

        frame_number = 0

        while True:
            message = await asyncio.wait_for(
                websocket.receive(),
                timeout=FRAME_TIMEOUT_SECONDS,
            )

            if (
                message["type"]
                == "websocket.disconnect"
            ):
                return

            data = message.get("bytes")

            if data is None:
                await websocket.close(
                    code=1003,
                    reason="Binary frames required",
                )

                return

            # Проверяем актуальность авторизации
            # и состояние сессии перед обработкой.
            await run_in_threadpool(
                authorize_stream,
                token,
                session_id,
            )

            try:
                result = await run_in_threadpool(
                    process_stream_frame,
                    data,
                )

            except FrameTooLargeError:
                await websocket.close(
                    code=1009,
                    reason="Frame too large",
                )

                return

            except InvalidFrameError:
                await websocket.send_json(
                    {
                        "type": "error",
                        "code": "invalid_frame",
                    }
                )

                continue

            frame_number += 1

            await websocket.send_json(
                {
                    "type": "frame_received",
                    "frame_number": frame_number,
                    **result,
                }
            )

    except WebSocketDisconnect:
        return

    except (
        InvalidTokenError,
        StreamAccessError,
        SessionNotFoundError,
    ):
        await websocket.close(
            code=1008,
            reason="Access denied",
        )

    except TimeoutError:
        await websocket.close(
            code=1008,
            reason="Connection timeout",
        )

    except Exception:
        logger.exception(
            "Unexpected stream error"
        )

        await websocket.close(
            code=1011,
            reason="Internal server error",
        )