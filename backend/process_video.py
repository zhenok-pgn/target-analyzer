import argparse
import sys
import time
from contextlib import closing
from pathlib import Path

import cv2

from app.domain.image_processing.quality import mean_brightness_bgr
from app.domain.sources.video_file import VideoReadError, read_video


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Последовательная обработка кадров локального видео."
    )
    parser.add_argument("video", type=Path, help="Путь к видеофайлу")
    parser.add_argument(
        "--limit",
        type=int,
        help="Остановиться после указанного количества кадров",
    )
    parser.add_argument(
        "--realtime",
        action="store_true",
        help="Соблюдать номинальную частоту кадров записи",
    )
    args = parser.parse_args()

    if args.limit is not None and args.limit < 1:
        parser.error("--limit должен быть больше нуля")

    started = time.perf_counter()
    count = 0
    last_brightness = 0.0

    try:
        with closing(read_video(args.video, realtime=args.realtime)) as frames:
            for count, image in enumerate(frames, start=1):
                last_brightness = mean_brightness_bgr(image)

                if count == 1:
                    height, width = image.shape[:2]
                    print(f"Разрешение: {width} × {height}")
                    print(f"Яркость первого кадра: {last_brightness:.1f}")

                if args.limit is not None and count >= args.limit:
                    break

    except (OSError, VideoReadError, cv2.error) as exc:
        print(f"Ошибка обработки: {exc}", file=sys.stderr)
        return 1

    elapsed = time.perf_counter() - started
    print(f"Обработано кадров: {count}")
    print(f"Яркость последнего кадра: {last_brightness:.1f}")
    print(f"Время прогона: {elapsed:.2f} с")
    if elapsed > 0:
        print(f"Скорость прогона: {count / elapsed:.1f} кадр/с")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())