from pathlib import Path

import cv2
import numpy as np
import pytest

from app.domain.image_processing.quality import mean_brightness_bgr
from app.domain.sources.video_file import VideoReadError, read_video


def test_read_video_preserves_frame_order(tmp_path: Path) -> None:
    path = tmp_path / "brightness.avi"
    width, height = 64, 48
    levels = [30, 120, 220]

    writer = cv2.VideoWriter(
        str(path),
        cv2.VideoWriter_fourcc(*"MJPG"),
        10.0,
        (width, height),
    )
    try:
        if not writer.isOpened():
            pytest.skip("В данной сборке OpenCV недоступна запись MJPEG.")

        for level in levels:
            image = np.full((height, width, 3), level, dtype=np.uint8)
            writer.write(image)
    finally:
        writer.release()

    measured = []
    for frame in read_video(path):
        assert frame.shape == (height, width, 3)
        assert frame.dtype == np.uint8
        measured.append(mean_brightness_bgr(frame))

    # MJPEG допускает небольшое отклонение после сжатия.
    assert measured == pytest.approx(levels, abs=3)


def test_missing_video(tmp_path: Path) -> None:
    path = tmp_path / "missing.mp4"

    with pytest.raises(FileNotFoundError):
        list(read_video(path))


def test_unreadable_video(tmp_path: Path) -> None:
    path = tmp_path / "invalid.mp4"
    path.write_bytes(b"not a video")

    with pytest.raises(VideoReadError):
        list(read_video(path))