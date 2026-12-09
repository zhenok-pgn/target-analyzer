import math
import time
from collections.abc import Iterator
from pathlib import Path

import cv2
import numpy as np

from app.domain.sources.frame import MAX_FRAME_DIMENSION, MAX_FRAME_PIXELS


class VideoReadError(ValueError):
    """Файл не удалось открыть или прочитать."""


def read_video(path: Path, *, realtime: bool = False) -> Iterator[np.ndarray]:
    """Выдаёт декодированные BGR-кадры локального видео по порядку."""
    if not path.is_file():
        raise FileNotFoundError(f"Видеофайл не найден: {path}")

    capture = cv2.VideoCapture(str(path))
    try:
        if not capture.isOpened():
            raise VideoReadError(f"Не удалось открыть видео: {path.name}")

        period = 0.0
        if realtime:
            fps = capture.get(cv2.CAP_PROP_FPS)
            if not math.isfinite(fps) or fps <= 0:
                raise VideoReadError("Не удалось определить частоту кадров.")
            period = 1.0 / fps

        count = 0
        started = time.monotonic()

        while True:
            ok, image = capture.read()

            if not ok:
                if count == 0:
                    raise VideoReadError("В файле нет доступных кадров.")
                return

            if image.ndim != 3 or image.shape[2] != 3 or image.dtype != np.uint8:
                raise VideoReadError("Ожидался цветной кадр BGR uint8.")

            height, width = image.shape[:2]
            if (
                max(width, height) > MAX_FRAME_DIMENSION
                or width * height > MAX_FRAME_PIXELS
            ):
                raise VideoReadError(
                    f"Слишком большое разрешение: {width} × {height}."
                )

            if realtime:
                delay = started + count * period - time.monotonic()
                if delay > 0:
                    time.sleep(delay)

            count += 1
            yield image

    finally:
        capture.release()