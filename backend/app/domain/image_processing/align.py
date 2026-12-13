"""Совмещение фотографии мишени с эталоном.

Порядок как в проекте Scan: сначала по внешней рамке листа,
затем уточнение по ORB-признакам; если рамка не найдена —
только по признакам.
"""

import logging
from dataclasses import dataclass

import cv2
import numpy as np


logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class AlignmentResult:
    aligned: np.ndarray
    homography: np.ndarray | None
    inliers: int
    total_matches: int
    method: str
    template_quad: np.ndarray | None = None


def _order_points(points: np.ndarray) -> np.ndarray:
    """Порядок углов: левый верхний, правый верхний,
    правый нижний, левый нижний."""

    rect = np.zeros((4, 2), dtype=np.float32)

    sums = points.sum(axis=1)
    rect[0] = points[np.argmin(sums)]
    rect[2] = points[np.argmax(sums)]

    diffs = np.diff(points, axis=1)
    rect[1] = points[np.argmin(diffs)]
    rect[3] = points[np.argmax(diffs)]

    return rect


def quad_aspect_ratio(quad: np.ndarray) -> float:
    tl, tr, br, bl = quad

    width = (
        np.linalg.norm(tr - tl)
        + np.linalg.norm(br - bl)
    ) / 2.0

    height = (
        np.linalg.norm(bl - tl)
        + np.linalg.norm(br - tr)
    ) / 2.0

    if height == 0:
        return 0.0

    return float(width / height)


def detect_border_quad(
    gray: np.ndarray,
    aspect_ratio: float,
    min_area_ratio: float = 0.4,
    aspect_tolerance: float = 0.2,
) -> np.ndarray | None:
    """Ищет внешнюю прямоугольную рамку мишени.

    Возвращает 4×2 float32 (TL, TR, BR, BL) или None.
    """

    blur = cv2.GaussianBlur(gray, (5, 5), 0)

    edges = cv2.Canny(blur, 40, 120)
    edges = cv2.dilate(edges, None, iterations=2)
    edges = cv2.morphologyEx(
        edges,
        cv2.MORPH_CLOSE,
        np.ones((5, 5), np.uint8),
    )

    contours, _ = cv2.findContours(
        edges,
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE,
    )

    if not contours:
        return None

    height, width = gray.shape[:2]
    min_area = min_area_ratio * width * height

    lower = aspect_ratio * (1 - aspect_tolerance)
    upper = aspect_ratio * (1 + aspect_tolerance)

    for contour in sorted(
        contours,
        key=cv2.contourArea,
        reverse=True,
    ):
        if cv2.contourArea(contour) < min_area:
            # Контуры отсортированы по убыванию площади.
            break

        perimeter = cv2.arcLength(contour, True)

        approx = cv2.approxPolyDP(
            contour,
            0.02 * perimeter,
            True,
        )

        if len(approx) != 4:
            continue

        quad = _order_points(approx.reshape(4, 2))

        if lower <= quad_aspect_ratio(quad) <= upper:
            return quad

    return None


def align_to_template(
    frame_gray: np.ndarray,
    template_gray: np.ndarray,
    max_features: int = 1500,
    good_match_ratio: float = 0.75,
    ransac_reproj_threshold: float = 3.0,
) -> AlignmentResult:
    """Совмещение по ORB-признакам и RANSAC."""

    orb = cv2.ORB.create(max_features)

    kp1, des1 = orb.detectAndCompute(frame_gray, None)
    kp2, des2 = orb.detectAndCompute(template_gray, None)

    if (
        des1 is None
        or des2 is None
        or len(kp1) < 4
        or len(kp2) < 4
    ):
        logger.info("Not enough features for alignment")

        return AlignmentResult(
            aligned=frame_gray,
            homography=None,
            inliers=0,
            total_matches=0,
            method="failed",
        )

    matcher = cv2.BFMatcher(
        cv2.NORM_HAMMING,
        crossCheck=False,
    )

    pairs = matcher.knnMatch(des1, des2, k=2)

    good = [
        pair[0]
        for pair in pairs
        if len(pair) == 2
        and pair[0].distance
        < good_match_ratio * pair[1].distance
    ]

    if len(good) < 4:
        logger.info(
            "Insufficient good matches: %s",
            len(good),
        )

        return AlignmentResult(
            aligned=frame_gray,
            homography=None,
            inliers=0,
            total_matches=len(good),
            method="failed",
        )

    source = np.array(
        [kp1[m.queryIdx].pt for m in good],
        dtype=np.float32,
    ).reshape(-1, 1, 2)

    destination = np.array(
        [kp2[m.trainIdx].pt for m in good],
        dtype=np.float32,
    ).reshape(-1, 1, 2)

    matrix, status = cv2.findHomography(
        source,
        destination,
        cv2.RANSAC,
        ransac_reproj_threshold,
    )

    inliers = (
        int(status.sum())
        if status is not None
        else 0
    )

    if matrix is None or np.linalg.cond(matrix) > 1e6:
        logger.info("Homography estimation failed")

        return AlignmentResult(
            aligned=frame_gray,
            homography=None,
            inliers=inliers,
            total_matches=len(good),
            method="failed",
        )

    height, width = template_gray.shape[:2]

    aligned = cv2.warpPerspective(
        frame_gray,
        matrix,
        (width, height),
    )

    return AlignmentResult(
        aligned=aligned,
        homography=matrix,
        inliers=inliers,
        total_matches=len(good),
        method="features",
    )


def align_with_border(
    frame_gray: np.ndarray,
    template_gray: np.ndarray,
    template_quad: np.ndarray | None = None,
    detect_template_quad: bool = True,
    aspect_ratio: float | None = None,
    max_features: int = 1500,
    good_match_ratio: float = 0.75,
    ransac_reproj_threshold: float = 3.0,
    aspect_tolerance: float = 0.2,
    min_area_ratio: float = 0.4,
    refine_with_features: bool = True,
) -> AlignmentResult:
    """Совмещение по внешней рамке с уточнением по признакам.

    Если рамка на снимке или эталоне не найдена, либо
    преобразование неустойчиво, используется совмещение
    только по признакам.
    """

    height, width = template_gray.shape[:2]

    if aspect_ratio is None:
        aspect_ratio = width / float(height)

    if template_quad is None and detect_template_quad:
        template_quad = detect_border_quad(
            template_gray,
            aspect_ratio=aspect_ratio,
            min_area_ratio=min_area_ratio,
            aspect_tolerance=aspect_tolerance,
        )

    frame_quad = detect_border_quad(
        frame_gray,
        aspect_ratio=aspect_ratio,
        min_area_ratio=min_area_ratio,
        aspect_tolerance=aspect_tolerance,
    )

    def by_features() -> AlignmentResult:
        result = align_to_template(
            frame_gray,
            template_gray,
            max_features=max_features,
            good_match_ratio=good_match_ratio,
            ransac_reproj_threshold=ransac_reproj_threshold,
        )

        return AlignmentResult(
            aligned=result.aligned,
            homography=result.homography,
            inliers=result.inliers,
            total_matches=result.total_matches,
            method=result.method,
            template_quad=template_quad,
        )

    if frame_quad is None or template_quad is None:
        logger.info(
            "Border not found; using feature alignment"
        )
        return by_features()

    border_matrix = cv2.getPerspectiveTransform(
        frame_quad.astype(np.float32),
        template_quad.astype(np.float32),
    )

    if np.linalg.cond(border_matrix) > 1e6:
        logger.info(
            "Border homography unstable; "
            "using feature alignment"
        )
        return by_features()

    warped = cv2.warpPerspective(
        frame_gray,
        border_matrix,
        (width, height),
    )

    border_only = AlignmentResult(
        aligned=warped,
        homography=border_matrix,
        inliers=0,
        total_matches=0,
        method="border",
        template_quad=template_quad,
    )

    if not refine_with_features:
        return border_only

    refined = align_to_template(
        warped,
        template_gray,
        max_features=max_features,
        good_match_ratio=good_match_ratio,
        ransac_reproj_threshold=ransac_reproj_threshold,
    )

    if refined.homography is None:
        return border_only

    return AlignmentResult(
        aligned=refined.aligned,
        homography=refined.homography @ border_matrix,
        inliers=refined.inliers,
        total_matches=refined.total_matches,
        method="border+features",
        template_quad=template_quad,
    )
