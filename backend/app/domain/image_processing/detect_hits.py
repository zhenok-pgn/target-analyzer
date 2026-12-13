"""Поиск пробоин в бинарной маске (этап detect_hits проекта Scan).

Координаты возвращаются в пикселях выровненного изображения;
перевод в миллиметры выполняется отдельно.
"""

import math
from dataclasses import dataclass

import cv2
import numpy as np
from scipy import ndimage


@dataclass(frozen=True, slots=True)
class DetectionParams:
    min_diameter_mm: float = 2.0
    max_diameter_mm: float = 30.0
    min_circularity: float = 0.6
    min_intensity_drop: float = 8.0
    split_large_components: bool = True
    split_min_distance_mm: float = 5.0
    min_diameter_relaxation: float = 0.5


@dataclass(frozen=True, slots=True)
class DetectedHit:
    x_px: float
    y_px: float
    radius_mm: float
    confidence: float


def _centroid(
    contour: np.ndarray,
) -> tuple[float, float] | None:
    moments = cv2.moments(contour)

    if moments["m00"] == 0:
        return None

    return (
        moments["m10"] / moments["m00"],
        moments["m01"] / moments["m00"],
    )


def _split_component(
    component_mask: np.ndarray,
    min_distance_px: float,
) -> list[tuple[float, float]]:
    """Делит слипшуюся область водоразделом по карте расстояний."""

    ys, xs = np.where(component_mask > 0)

    if len(xs) < 2:
        return []

    y_min, y_max = ys.min(), ys.max()
    x_min, x_max = xs.min(), xs.max()

    roi = component_mask[
        y_min:y_max + 1,
        x_min:x_max + 1,
    ]

    distance = np.asarray(
        ndimage.distance_transform_edt(roi),
        dtype=np.float32,
    )

    max_distance = float(distance.max())

    if max_distance < min_distance_px * 0.5:
        return []

    kernel_size = max(3, int(min_distance_px) * 2 + 1)
    kernel_size = min(kernel_size, max(roi.shape))

    if kernel_size % 2 == 0:
        kernel_size += 1

    dilated = cv2.dilate(
        distance,
        np.ones((kernel_size, kernel_size), np.uint8),
    )

    peaks = (
        (distance == dilated)
        & (distance > 0.5 * max_distance)
    ).astype(np.uint8)

    label_count, markers = cv2.connectedComponents(peaks)

    if label_count <= 1:
        return []

    markers = markers.astype(np.int32) + 1
    markers[roi == 0] = 0

    color = cv2.cvtColor(
        (roi > 0).astype(np.uint8) * 255,
        cv2.COLOR_GRAY2BGR,
    )

    labels = cv2.watershed(color, markers)

    centers = []

    for label in np.unique(labels):
        if label <= 1:
            continue

        mask = labels == label

        if not mask.any():
            continue

        cy, cx = ndimage.center_of_mass(mask)
        centers.append(
            (float(x_min + cx), float(y_min + cy))
        )

    return centers


def detect_hits(
    binary_mask: np.ndarray,
    aligned_gray: np.ndarray,
    mm_per_pixel: float,
    params: DetectionParams,
    bullet_diameter_mm: float | None = None,
    template_gray: np.ndarray | None = None,
) -> list[DetectedHit]:
    """Извлекает центры пробоин из бинарной маски."""

    if mm_per_pixel <= 0:
        raise ValueError("mm_per_pixel must be positive")

    contours, _ = cv2.findContours(
        binary_mask,
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE,
    )

    min_radius = params.min_diameter_mm / 2.0 / mm_per_pixel
    max_radius = params.max_diameter_mm / 2.0 / mm_per_pixel
    min_distance = params.split_min_distance_mm / mm_per_pixel

    relaxation = min(
        max(params.min_diameter_relaxation, 0.0),
        1.0,
    )

    relaxed_radius = min_radius * relaxation

    display_radius_mm = (
        bullet_diameter_mm / 2.0
        if bullet_diameter_mm and bullet_diameter_mm > 0
        else None
    )

    hits: list[DetectedHit] = []

    for contour in contours:
        area = cv2.contourArea(contour)

        if area <= 0:
            continue

        perimeter = max(cv2.arcLength(contour, True), 1e-6)
        circularity = 4.0 * math.pi * area / perimeter ** 2

        _, enclosing_radius = cv2.minEnclosingCircle(contour)
        eq_radius = math.sqrt(area / math.pi)

        if (
            eq_radius < relaxed_radius
            or eq_radius > max_radius
            or circularity < params.min_circularity
        ):
            continue

        local_mask = np.zeros(binary_mask.shape, np.uint8)
        cv2.drawContours(local_mask, [contour], -1, 255, -1)

        mean_inside = float(
            cv2.mean(aligned_gray, mask=local_mask)[0]
        )

        ring = cv2.subtract(
            cv2.dilate(local_mask, np.ones((5, 5), np.uint8)),
            local_mask,
        )

        mean_outside = float(
            cv2.mean(aligned_gray, mask=ring)[0]
        )

        contrast = abs(mean_outside - mean_inside)

        if template_gray is not None:
            template_inside = float(
                cv2.mean(template_gray, mask=local_mask)[0]
            )

            contrast = max(
                contrast,
                abs(template_inside - mean_inside),
            )

        small = eq_radius < min_radius

        threshold = float(params.min_intensity_drop)

        if small:
            threshold = max(threshold * 1.3, threshold + 5.0)

        if contrast < threshold:
            continue

        radius_mm = display_radius_mm or eq_radius * mm_per_pixel

        if (
            params.split_large_components
            and enclosing_radius > max_radius * 1.2
        ):
            centers = _split_component(local_mask, min_distance)

            if len(centers) > 1:
                hits.extend(
                    DetectedHit(cx, cy, radius_mm, 0.7)
                    for cx, cy in centers
                )
                continue

        center = _centroid(contour)

        if center is None:
            continue

        hits.append(
            DetectedHit(
                center[0],
                center[1],
                radius_mm,
                0.7 if small else 1.0,
            )
        )

    if hits or not contours:
        return hits

    # Ничего не принято: повторяем, проверяя только размер и форму.
    for contour in contours:
        area = cv2.contourArea(contour)

        if area <= 0:
            continue

        perimeter = max(cv2.arcLength(contour, True), 1e-6)
        circularity = 4.0 * math.pi * area / perimeter ** 2
        eq_radius = math.sqrt(area / math.pi)

        if (
            eq_radius < relaxed_radius
            or eq_radius > max_radius
            or circularity < params.min_circularity * 0.8
        ):
            continue

        center = _centroid(contour)

        if center is None:
            continue

        hits.append(
            DetectedHit(
                center[0],
                center[1],
                display_radius_mm or eq_radius * mm_per_pixel,
                0.4,
            )
        )

    return hits
