import os
import sqlite3
from contextlib import closing
from pathlib import Path
from threading import Lock
from uuid import UUID

from app.config import PROJECT_ROOT, settings
from app.domain.sources import decode_frame


class RecognitionUnavailableError(RuntimeError):
    """Модель или устройство распознавания недоступны."""


_model = None
_model_lock = Lock()


def recording_path(session_id: UUID) -> Path:
    return settings.media_root / "recordings" / f"{session_id}.sqlite3"


def append_frame(session_id: UUID, data: bytes) -> int:
    path = recording_path(session_id)
    path.parent.mkdir(parents=True, exist_ok=True)

    with closing(sqlite3.connect(path, timeout=10)) as connection:
        with connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS frames (
                    number INTEGER PRIMARY KEY,
                    image BLOB NOT NULL
                )
                """
            )
            cursor = connection.execute(
                "INSERT INTO frames (image) VALUES (?)",
                (data,),
            )
            number = cursor.lastrowid

    return int(number)


def frame_count(session_id: UUID) -> int:
    path = recording_path(session_id)
    if not path.is_file():
        return 0

    with closing(sqlite3.connect(path, timeout=10)) as connection:
        row = connection.execute(
            "SELECT COALESCE(MAX(number), 0) FROM frames"
        ).fetchone()

    return int(row[0])


def read_frame(session_id: UUID, number: int) -> bytes | None:
    path = recording_path(session_id)
    if not path.is_file():
        return None

    with closing(sqlite3.connect(path, timeout=10)) as connection:
        row = connection.execute(
            "SELECT image FROM frames WHERE number = ?",
            (number,),
        ).fetchone()

    return None if row is None else row[0]


def recognize_recorded_frame(data: bytes) -> bytes:
    """Возвращает JPEG с рамками модели для одного сохранённого кадра."""
    global _model

    try:
        import cv2
        import torch
        from ultralytics import YOLO
    except ImportError as exc:
        raise RecognitionUnavailableError(
            "В окружении сервера должны быть установлены "
            "ultralytics, torch и OpenCV."
        ) from exc

    device = os.getenv("YOLO_DEVICE", "0")

    if device != "cpu" and not torch.cuda.is_available():
        raise RecognitionUnavailableError(
            "В окружении сервера PyTorch не видит CUDA. "
            "Проверьте установку PyTorch с поддержкой видеокарты."
        )

    image = decode_frame(data).image

    # Один экземпляр модели на процесс Uvicorn.
    # Параллельные запросы редактора не вызывают predict одновременно.
    with _model_lock:
        if _model is None:
            model_path = Path(
                os.getenv(
                    "YOLO_MODEL_PATH",
                    str(PROJECT_ROOT / "data" / "models" / "best.pt"),
                )
            )

            if not model_path.is_file():
                raise RecognitionUnavailableError(
                    f"Файл модели не найден: {model_path}"
                )

            _model = YOLO(str(model_path), task="detect")

        result = _model.predict(
            source=image,
            device=device,
            imgsz=640,
            verbose=False,
        )[0]

        annotated = result.plot()

    success, encoded = cv2.imencode(
        ".jpg",
        annotated,
        [cv2.IMWRITE_JPEG_QUALITY, 88],
    )
    if not success:
        raise RuntimeError("Не удалось закодировать результат распознавания.")

    return encoded.tobytes()