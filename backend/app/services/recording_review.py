import json
import os
import sqlite3
import time
from contextlib import closing
from functools import lru_cache
from math import hypot
from pathlib import Path
from threading import Lock
from uuid import UUID

from app.config import PROJECT_ROOT, settings
from app.domain.sources import decode_frame


SAMPLE_MS = 500
MODEL_LOCK = Lock()


def archive_path(session_id: UUID) -> Path:
    return settings.media_root / "session-recordings" / f"{session_id}.sqlite3"


def append_frame(
    session_id: UUID,
    series_id: UUID | None,
    image: bytes,
) -> int:
    path = archive_path(session_id)
    path.parent.mkdir(parents=True, exist_ok=True)

    with closing(sqlite3.connect(path, timeout=15)) as db:
        with db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS frames (
                    number INTEGER PRIMARY KEY,
                    received_ms INTEGER NOT NULL,
                    series_id TEXT,
                    image BLOB NOT NULL
                )
            """)
            cursor = db.execute(
                """
                INSERT INTO frames (received_ms, series_id, image)
                VALUES (?, ?, ?)
                """,
                (
                    time.time_ns() // 1_000_000,
                    str(series_id) if series_id else None,
                    image,
                ),
            )
            return int(cursor.lastrowid)


def frame_bytes(session_id: UUID, number: int) -> bytes | None:
    path = archive_path(session_id)
    if not path.is_file():
        return None

    with closing(sqlite3.connect(path)) as db:
        row = db.execute(
            "SELECT image FROM frames WHERE number = ?",
            (number,),
        ).fetchone()

    return None if row is None else row[0]


@lru_cache(maxsize=1)
def model():
    from ultralytics import YOLO

    path = Path(os.getenv(
        "YOLO_MODEL_PATH",
        str(PROJECT_ROOT / "data" / "models" / "best.pt"),
    ))
    if not path.is_file():
        raise FileNotFoundError(f"Файл модели отсутствует: {path}")

    return YOLO(str(path), task="detect")


def class_name(value: str) -> str:
    return " ".join(value.lower().replace("_", " ").replace("-", " ").split())


def detect(image: bytes) -> dict:
    frame = decode_frame(image)

    with MODEL_LOCK:
        detector = model()
        names = {int(i): class_name(v) for i, v in detector.names.items()}
        if "target" not in names.values() or not (
            {"bullet hole", "hole"} & set(names.values())
        ):
            raise ValueError(f"Ожидались классы Target и bullet hole. В модели: {names}")

        result = detector.predict(
            frame.image,
            imgsz=640,
            device=os.getenv("YOLO_DEVICE", "0"),
            verbose=False,
        )[0]

        boxes = result.boxes
        coordinates = boxes.xyxyn.cpu().tolist()
        classes = boxes.cls.int().cpu().tolist()
        scores = boxes.conf.cpu().tolist()

    target = None
    target_score = -1.0
    holes = []

    for box, class_id, confidence in zip(coordinates, classes, scores):
        name = names[class_id]
        if name == "target" and confidence > target_score:
            target = box
            target_score = confidence
        elif name in {"hole", "bullet hole"}:
            holes.append(box)

    return {"target": target, "holes": holes}


def center(box: list[float]) -> tuple[float, float]:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def same_view(a, b) -> bool:
    if a is None or b is None:
        return False

    width = min(a[2] - a[0], b[2] - b[0])
    height = min(a[3] - a[1], b[3] - b[1])
    if width <= 0 or height <= 0:
        return False

    return (
        max(abs(a[0] - b[0]), abs(a[2] - b[2])) <= width * 0.02
        and max(abs(a[1] - b[1]), abs(a[3] - b[3])) <= height * 0.02
    )


def distance_if_close(a, b):
    ax, ay = center(a)
    bx, by = center(b)

    # Допуск выражен в размерах меньшей из двух рамок.
    width = min(a[2] - a[0], b[2] - b[0])
    height = min(a[3] - a[1], b[3] - b[1])
    if width <= 0 or height <= 0:
        return None

    distance = hypot((ax - bx) / width, (ay - by) / height)
    return distance if distance <= 0.65 else None


def associate(events, observation):
    """Каждая рамка и каждое событие участвуют максимум в одной паре."""
    pairs = []
    for i, event in enumerate(events):
        if not same_view(event["view"], observation["target"]):
            continue
        for j, box in enumerate(observation["holes"]):
            distance = distance_if_close(event["box"], box)
            if distance is not None:
                pairs.append((distance, i, j))

    used_events = set()
    matched = {}
    for _, i, j in sorted(pairs):
        if i not in used_events and j not in matched:
            used_events.add(i)
            matched[j] = i
    return matched


def build_report(session_id: UUID, series_id: UUID | None) -> dict:
    path = archive_path(session_id)
    empty = {"last": None, "events": [], "frames": 0, "checked": 0}
    if not path.exists():
        return empty

    scope = str(series_id) if series_id else "session"

    with closing(sqlite3.connect(path, timeout=30)) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS reports (
                scope TEXT PRIMARY KEY,
                content TEXT NOT NULL
            )
        """)
        cached = db.execute(
            "SELECT content FROM reports WHERE scope = ?", (scope,)
        ).fetchone()
        if cached:
            return json.loads(cached[0])

        if series_id:
            frames = db.execute(
                """
                SELECT number, received_ms FROM frames
                WHERE series_id = ? ORDER BY number
                """,
                (scope,),
            ).fetchall()
        else:
            frames = db.execute(
                "SELECT number, received_ms FROM frames ORDER BY number"
            ).fetchall()

        if not frames:
            return empty

        observations = {}

        def inspect(index):
            if index not in observations:
                number = frames[index][0]
                data = db.execute(
                    "SELECT image FROM frames WHERE number = ?", (number,)
                ).fetchone()[0]
                observations[index] = detect(data)
            return observations[index]

        samples = [0]
        for i in range(1, len(frames) - 1):
            if frames[i][1] - frames[samples[-1]][1] >= SAMPLE_MS:
                samples.append(i)
        if samples[-1] != len(frames) - 1:
            samples.append(len(frames) - 1)

        # Первый проход выбирает интервалы, где появился новый кандидат.
        coarse = []
        previous = 0
        for i in samples:
            obs = inspect(i)
            matched = associate(coarse, obs)
            new_boxes = [
                box for j, box in enumerate(obs["holes"])
                if j not in matched
            ]
            if new_boxes:
                for k in range(previous + 1, i):
                    inspect(k)
                coarse.extend(
                    {"box": box, "view": obs["target"]}
                    for box in new_boxes
                )
            previous = i

        # Второй проход идёт в хронологическом порядке, включая уточнение.
        events = []
        for i in sorted(observations):
            obs = observations[i]
            matched = associate(events, obs)
            for j, box in enumerate(obs["holes"]):
                if j in matched:
                    event = events[matched[j]]
                    event["observations"] += 1
                    continue

                events.append({
                    "id": len(events) + 1,
                    "first": frames[i][0],
                    "elapsed_ms": max(0, frames[i][1] - frames[0][1]),
                    "box": box,
                    "view": obs["target"],
                    "observations": 1,
                    "initial": i == 0,
                })

        # Берём последний проверенный кадр, на котором модель видит мишень.
        visible = [i for i in observations if observations[i]["target"] is not None]
        last_index = max(visible) if visible else len(frames) - 1
        final_obs = observations[last_index]
        final_matches = associate(events, final_obs)
        final_boxes = {
            event_index: final_obs["holes"][j]
            for j, event_index in final_matches.items()
        }

        for i, event in enumerate(events):
            if i in final_boxes:
                event["final_box"] = final_boxes[i]
                event["position"] = "observed"
            elif same_view(event["view"], final_obs["target"]):
                event["final_box"] = event["box"]
                event["position"] = "estimated"
            else:
                event["final_box"] = None
                event["position"] = "unknown"
            del event["view"]

        report = {
            "last": frames[last_index][0],
            "events": events,
            "frames": len(frames),
            "checked": len(observations),
        }

        with db:
            db.execute(
                "INSERT OR IGNORE INTO reports (scope, content) VALUES (?, ?)",
                (scope, json.dumps(report, allow_nan=False)),
            )
        return report