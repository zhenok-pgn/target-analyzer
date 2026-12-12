import argparse
import json
import sys
from pathlib import Path

import bpy
import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.domain.calibration.homography import (
    InvalidGeometryError,
    calculate_homography,
    project_points,
)


def to_pixels(point, frame_size):
    """Переводит координаты Blender в пиксели с началом вверху слева."""
    u, v = point
    width, height = frame_size
    return [u * width, (1 - v) * height]


def plane_corners(marker, frame_size):
    return np.array(
        [to_pixels(point, frame_size) for point in marker.corners],
        dtype=float,
    )


def track_recording(clip, sheet):
    """Строит трек плоскости по деталям внутри выбранного листа."""
    scene = bpy.context.scene
    scene.frame_start = 1
    scene.frame_end = clip.frame_duration
    scene.frame_set(1)

    area = next(area for area in bpy.context.screen.areas if area.type == "VIEW_3D")
    area.type = "CLIP_EDITOR"
    area.spaces.active.clip = clip
    region = next(region for region in area.regions if region.type == "WINDOW")

    tracking_object = clip.tracking.objects[0]
    edges = np.roll(sheet, -1, axis=0) - sheet

    with bpy.context.temp_override(area=area, region=region):
        bpy.ops.clip.detect_features(threshold=0.001, min_distance=16)

        selected = []
        for track in tracking_object.tracks:
            point = np.array(to_pixels(track.markers[0].co, clip.size))
            delta = point - sheet

            # Углы листа заданы по часовой стрелке в экранных координатах.
            inside = np.all(
                edges[:, 0] * delta[:, 1] > edges[:, 1] * delta[:, 0]
            )
            track.select = bool(inside)

            if inside:
                selected.append(track)

        if len(selected) < 4:
            raise ValueError(
                "На первом кадре недостаточно различимых деталей внутри листа."
            )

        bpy.ops.clip.track_markers(
            "EXEC_DEFAULT",
            backwards=False,
            sequence=True,
        )

        scene.frame_set(1)
        for track in selected:
            track.select = True

        result = bpy.ops.clip.create_plane_track()
        if "FINISHED" not in result:
            raise ValueError("Не удалось построить трек плоскости листа.")

    return tracking_object.plane_tracks.active, selected


def export_recording(video_path, setup, output_path):
    clip = bpy.data.movieclips.load(str(video_path.resolve()))
    frame_size = tuple(clip.size)

    if list(frame_size) != setup["frame_size"]:
        raise ValueError(
            f"Размер видео {frame_size} не совпадает с размером опорного кадра "
            f"{setup['frame_size']}."
        )

    sheet = np.array(setup["corners_px"], dtype=float)
    width_mm = float(setup["sheet_width_mm"])
    height_mm = float(setup["sheet_height_mm"])

    # Матрица первого кадра: пиксели → миллиметры от верхнего левого угла.
    first_to_sheet = calculate_homography(
        sheet, width_mm, height_mm
    ).matrix

    if "center_px" in setup:
        aim_mm = project_points(first_to_sheet, [setup["center_px"]])[0]
    else:
        aim_mm = np.array(
            [setup["aim_x_mm"], setup["aim_y_mm"]], dtype=float
        )

    if not (0 <= aim_mm[0] <= width_mm and 0 <= aim_mm[1] <= height_mm):
        raise ValueError("Указанный центр находится за пределами листа.")

    center_on_first_frame = project_points(
        np.linalg.inv(first_to_sheet), [aim_mm]
    )[0]

    plane, feature_tracks = track_recording(clip, sheet)
    first_marker = plane.markers.find_frame(1, exact=True)

    if first_marker is None or first_marker.mute:
        raise ValueError("На первом кадре отсутствует опорная плоскость.")

    # Собственная рамка трекера может отличаться от границ листа.
    # Один раз привязываем к ней реальные четыре угла и выбранный центр.
    first_quad = plane_corners(first_marker, frame_size)
    offsets = first_quad - first_quad.mean(axis=0)
    order = np.argsort(np.arctan2(offsets[:, 1], offsets[:, 0]))

    first_to_plane = calculate_homography(
        first_quad[order], 1, 1
    ).matrix

    fixed_points = project_points(
        first_to_plane,
        np.vstack([sheet, center_on_first_frame]),
    )

    frames = []
    for frame_number in range(1, clip.frame_duration + 1):
        marker = plane.markers.find_frame(frame_number, exact=True)

        visible_features = 0
        for track in feature_tracks:
            key = track.markers.find_frame(frame_number, exact=True)
            if key is not None and not key.mute:
                visible_features += 1

        entry = None
        if marker is not None and not marker.mute and visible_features >= 4:
            try:
                current_quad = plane_corners(marker, frame_size)
                current_to_plane = calculate_homography(
                    current_quad[order], 1, 1
                ).matrix
                points_px = project_points(
                    np.linalg.inv(current_to_plane), fixed_points
                ).round(2)

                entry = {
                    "corners_px": points_px[:4].tolist(),
                    "center_px": points_px[4].tolist(),
                }
            except (InvalidGeometryError, np.linalg.LinAlgError):
                # Для этого кадра нет корректного преобразования.
                pass

        frames.append(entry)

    result = {
        "video": video_path.name,
        "frame_size": list(frame_size),
        "fps_nominal": clip.fps,
        "aim_mm": aim_mm.tolist(),
        "frames": frames,
    }
    output_path.write_text(
        json.dumps(result, ensure_ascii=False, allow_nan=False),
        encoding="utf-8",
    )

    tracked = sum(frame is not None for frame in frames)
    print(f"Результат: {output_path}. Привязка получена для {tracked}/{len(frames)} кадров.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Отслеживание листа и его центра на готовой записи."
    )
    parser.add_argument("video", type=Path)
    parser.add_argument("setup", type=Path)
    parser.add_argument("output", type=Path)

    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    if args.output.resolve() in (args.video.resolve(), args.setup.resolve()):
        parser.error("Для результата укажи отдельный JSON-файл.")

    setup = json.loads(args.setup.read_text(encoding="utf-8-sig"))
    export_recording(args.video, setup, args.output)