"""Наложение результата на выровненное изображение (overlay проекта Scan)."""

import cv2
import numpy as np

from app.domain.analytics.models import ShotMetrics


def render_overlay(
    base_gray: np.ndarray,
    hits_px: np.ndarray,
    hit_radii_px: list[float],
    aim_px: tuple[float, float],
    stp_px: tuple[float, float] | None,
    metrics: ShotMetrics | None,
    mm_per_pixel: float,
    show_r50: bool = True,
    show_r90: bool = False,
) -> np.ndarray:
    """Возвращает BGR-копию изображения с номерами пробоин,
    точкой прицеливания, СТП и окружностью R50."""

    annotated = cv2.cvtColor(base_gray, cv2.COLOR_GRAY2BGR)

    height, width = annotated.shape[:2]
    factor = max(1.0, min(5.0, min(height, width) / 1200.0))

    def scaled(value: float, minimum: int = 1) -> int:
        return max(minimum, int(round(value * factor)))

    text_scale = 0.5 * factor
    text_thickness = scaled(1)

    cv2.drawMarker(
        annotated,
        (int(round(aim_px[0])), int(round(aim_px[1]))),
        (0, 255, 0),
        markerType=cv2.MARKER_CROSS,
        markerSize=scaled(24),
        thickness=scaled(2),
    )

    for number, ((x, y), radius) in enumerate(
        zip(hits_px, hit_radii_px),
        start=1,
    ):
        cx, cy = int(round(x)), int(round(y))

        cv2.circle(
            annotated,
            (cx, cy),
            int(max(scaled(3), round(radius))),
            (0, 0, 255),
            scaled(2),
        )

        cv2.putText(
            annotated,
            str(number),
            (cx + 4, cy - 4),
            cv2.FONT_HERSHEY_SIMPLEX,
            text_scale,
            (255, 255, 255),
            text_thickness,
            cv2.LINE_AA,
        )

    if metrics is not None and stp_px is not None:
        center = (
            int(round(stp_px[0])),
            int(round(stp_px[1])),
        )

        cv2.circle(
            annotated,
            center,
            scaled(6),
            (255, 200, 0),
            -1,
        )

        cv2.putText(
            annotated,
            "STP",
            (center[0] + 8, center[1] + 12),
            cv2.FONT_HERSHEY_SIMPLEX,
            text_scale,
            (255, 200, 0),
            text_thickness,
            cv2.LINE_AA,
        )

        if show_r50:
            radius = int(round(metrics.r50_mm / mm_per_pixel))

            if radius > 0:
                cv2.circle(
                    annotated,
                    center,
                    radius,
                    (0, 200, 255),
                    scaled(2),
                )

        if show_r90:
            r90_mm = 1.2816 * max(
                metrics.std_x_mm,
                metrics.std_y_mm,
            )

            radius = int(round(r90_mm / mm_per_pixel))

            if radius > 0:
                cv2.circle(
                    annotated,
                    center,
                    radius,
                    (128, 0, 255),
                    scaled(2),
                )

    return annotated
