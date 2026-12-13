"""Анализ фотографии бумажной мишени по эталону.

Конвейер повторяет проект Scan:
выравнивание → вычитание эталона и порог → поиск пробоин →
метрики → наложение результата.

Работает только с неподвижными изображениями.
"""

from dataclasses import dataclass, field

import cv2
import numpy as np

from app.domain.analytics import compute_metrics
from app.domain.analytics.models import ShotMetrics, ShotPoint
from app.domain.image_processing.align import (
    AlignmentResult,
    align_with_border,
    detect_border_quad,
)
from app.domain.image_processing.detect_hits import (
    DetectedHit,
    DetectionParams,
    detect_hits,
)
from app.domain.image_processing.diff_threshold import (
    DiffThresholdParams,
    diff_and_threshold,
)
from app.domain.image_processing.overlay import render_overlay


# Рабочее разрешение: длинная сторона не больше этого значения.
WORK_MAX_EDGE = 1600


class ImageAnalysisError(ValueError):
    """Ошибка анализа изображения."""


class AlignmentError(ImageAnalysisError):
    """Снимок не удалось совместить с эталоном."""


class ScaleError(ImageAnalysisError):
    """Невозможно определить масштаб в миллиметрах."""


@dataclass(frozen=True, slots=True)
class SheetSpec:
    """Размеры листа и точка прицеливания (мм, ось Y вниз,
    начало в левом верхнем углу листа)."""

    width_mm: float
    height_mm: float
    aim_x_mm: float
    aim_y_mm: float


@dataclass(frozen=True, slots=True)
class AnalysisParams:
    # Масштаб эталона в исходном разрешении, мм на пиксель.
    # Если не задан, берётся из рамки листа и размеров профиля.
    mm_per_pixel: float | None = None

    bullet_diameter_mm: float = 9.0
    min_hole_diameter_mm: float = 2.0
    max_hole_diameter_mm: float = 30.0
    min_circularity: float = 0.6
    min_intensity_drop: float = 8.0

    gaussian_sigma: float = 1.5
    clahe_clip_limit: float = 1.5
    use_adaptive_threshold: bool = False

    show_r50: bool = True
    show_r90: bool = False


@dataclass(frozen=True, slots=True)
class DetectedShot:
    number: int
    x_mm: float
    y_mm: float
    x_px: float
    y_px: float
    radius_mm: float
    confidence: float


@dataclass(frozen=True, slots=True)
class AnalysisResult:
    width: int
    height: int

    mm_per_pixel: float
    scale_source: str

    alignment_method: str
    alignment_inliers: int

    shots: list[DetectedShot]
    metrics: ShotMetrics | None

    overlay: np.ndarray
    mask: np.ndarray
    aligned: np.ndarray

    notes: list[str] = field(default_factory=list)


class SheetMapping:
    """Преобразование пикселей выровненного изображения
    в миллиметры относительно точки прицеливания."""

    def __init__(
        self,
        matrix: np.ndarray,
        aim_mm: tuple[float, float],
        mm_per_pixel: float,
    ) -> None:
        self.matrix = np.asarray(matrix, dtype=np.float64)
        self.aim_mm = np.asarray(aim_mm, dtype=np.float64)
        self.mm_per_pixel = float(mm_per_pixel)
        self._inverse = np.linalg.inv(self.matrix)

    @staticmethod
    def _apply(
        matrix: np.ndarray,
        points: np.ndarray,
    ) -> np.ndarray:
        data = np.asarray(points, dtype=np.float64).reshape(-1, 1, 2)
        return cv2.perspectiveTransform(data, matrix).reshape(-1, 2)

    def to_mm(self, points_px: np.ndarray) -> np.ndarray:
        return self._apply(self.matrix, points_px) - self.aim_mm

    def to_px(self, points_mm: np.ndarray) -> np.ndarray:
        shifted = np.asarray(points_mm, dtype=np.float64) + self.aim_mm
        return self._apply(self._inverse, shifted)


def _resize_to_work(image: np.ndarray) -> tuple[np.ndarray, float]:
    """Уменьшает изображение до рабочего разрешения.

    Возвращает изображение и коэффициент уменьшения (>= 1)."""

    longest = max(image.shape[:2])

    if longest <= WORK_MAX_EDGE:
        return image, 1.0

    factor = longest / WORK_MAX_EDGE

    height, width = image.shape[:2]

    resized = cv2.resize(
        image,
        (
            max(1, round(width / factor)),
            max(1, round(height / factor)),
        ),
        interpolation=cv2.INTER_AREA,
    )

    return resized, factor


def _build_mapping(
    reference_gray: np.ndarray,
    reference_quad: np.ndarray | None,
    reference_factor: float,
    sheet: SheetSpec | None,
    params: AnalysisParams,
) -> tuple[SheetMapping, str]:
    """Определяет масштаб и начало координат."""

    height, width = reference_gray.shape[:2]

    if params.mm_per_pixel is not None:
        scale = params.mm_per_pixel * reference_factor

        if reference_quad is not None:
            origin = reference_quad.mean(axis=0)
        else:
            origin = np.array([width / 2.0, height / 2.0])

        matrix = np.array(
            [
                [scale, 0.0, -origin[0] * scale],
                [0.0, scale, -origin[1] * scale],
                [0.0, 0.0, 1.0],
            ]
        )

        return SheetMapping(matrix, (0.0, 0.0), scale), "request"

    if sheet is None or reference_quad is None:
        raise ScaleError(
            "Не найдена рамка листа на эталоне. "
            "Укажите масштаб (мм на пиксель) вручную."
        )

    corners = np.array(
        [
            [0.0, 0.0],
            [sheet.width_mm, 0.0],
            [sheet.width_mm, sheet.height_mm],
            [0.0, sheet.height_mm],
        ],
        dtype=np.float32,
    )

    matrix = cv2.getPerspectiveTransform(
        reference_quad.astype(np.float32),
        corners,
    )

    edges = np.roll(reference_quad, -1, axis=0) - reference_quad
    pixel_perimeter = float(np.linalg.norm(edges, axis=1).sum())

    scale = (
        2.0 * (sheet.width_mm + sheet.height_mm)
        / pixel_perimeter
    )

    return (
        SheetMapping(
            matrix,
            (sheet.aim_x_mm, sheet.aim_y_mm),
            scale,
        ),
        "sheet",
    )


def analyze_target_image(
    reference_bgr: np.ndarray,
    current_bgr: np.ndarray,
    params: AnalysisParams,
    sheet: SheetSpec | None = None,
) -> AnalysisResult:
    """Находит пробоины на снимке мишени, сравнивая его с эталоном.

    Эталон — снимок чистой мишени. Текущий снимок — та же мишень
    после стрельбы. Размеры и ракурс снимков могут отличаться.
    """

    for name, image in (
        ("эталон", reference_bgr),
        ("снимок", current_bgr),
    ):
        if image.ndim != 3 or image.shape[2] != 3:
            raise ImageAnalysisError(
                f"Ожидается цветное изображение ({name})."
            )

    if params.mm_per_pixel is not None and params.mm_per_pixel <= 0:
        raise ImageAnalysisError(
            "Масштаб должен быть положительным."
        )

    reference_small, reference_factor = _resize_to_work(reference_bgr)
    current_small, _ = _resize_to_work(current_bgr)

    reference_gray = cv2.cvtColor(reference_small, cv2.COLOR_BGR2GRAY)
    current_gray = cv2.cvtColor(current_small, cv2.COLOR_BGR2GRAY)

    height, width = reference_gray.shape[:2]

    if sheet is not None:
        aspect = sheet.width_mm / sheet.height_mm
    else:
        aspect = width / float(height)

    reference_quad = detect_border_quad(
        reference_gray,
        aspect_ratio=aspect,
    )

    mapping, scale_source = _build_mapping(
        reference_gray,
        reference_quad,
        reference_factor,
        sheet,
        params,
    )

    alignment: AlignmentResult = align_with_border(
        current_gray,
        reference_gray,
        template_quad=reference_quad,
        detect_template_quad=False,
        aspect_ratio=aspect,
    )

    if alignment.homography is None:
        raise AlignmentError(
            "Не удалось совместить снимок с эталоном. "
            "Проверьте, что на обоих изображениях одна и та же "
            "мишень и она целиком в кадре."
        )

    aligned = alignment.aligned

    binary = diff_and_threshold(
        aligned,
        reference_gray,
        DiffThresholdParams(
            use_adaptive=params.use_adaptive_threshold,
            gaussian_sigma=params.gaussian_sigma,
            clahe_clip_limit=params.clahe_clip_limit,
        ),
    )

    detected: list[DetectedHit] = detect_hits(
        binary,
        aligned,
        mm_per_pixel=mapping.mm_per_pixel,
        params=DetectionParams(
            min_diameter_mm=params.min_hole_diameter_mm,
            max_diameter_mm=params.max_hole_diameter_mm,
            min_circularity=params.min_circularity,
            min_intensity_drop=params.min_intensity_drop,
        ),
        bullet_diameter_mm=params.bullet_diameter_mm,
        template_gray=reference_gray,
    )

    # Порядок нумерации не зависит от порядка контуров OpenCV.
    detected.sort(key=lambda hit: (hit.y_px, hit.x_px))

    if detected:
        hits_px = np.array(
            [(hit.x_px, hit.y_px) for hit in detected]
        )
        hits_mm = mapping.to_mm(hits_px)
    else:
        hits_px = np.empty((0, 2))
        hits_mm = np.empty((0, 2))

    shots = [
        DetectedShot(
            number=index,
            x_mm=float(mm[0]),
            y_mm=float(mm[1]),
            x_px=float(px[0]),
            y_px=float(px[1]),
            radius_mm=hit.radius_mm,
            confidence=hit.confidence,
        )
        for index, (hit, px, mm) in enumerate(
            zip(detected, hits_px, hits_mm),
            start=1,
        )
    ]

    metrics = (
        compute_metrics(
            ShotPoint(shot.x_mm, shot.y_mm) for shot in shots
        )
        if shots
        else None
    )

    aim_px = tuple(mapping.to_px(np.zeros((1, 2)))[0])

    stp_px = (
        tuple(
            mapping.to_px(
                np.array([[metrics.mean_x_mm, metrics.mean_y_mm]])
            )[0]
        )
        if metrics is not None
        else None
    )

    overlay = render_overlay(
        aligned,
        hits_px,
        [shot.radius_mm / mapping.mm_per_pixel for shot in shots],
        aim_px,
        stp_px,
        metrics,
        mapping.mm_per_pixel,
        show_r50=params.show_r50,
        show_r90=params.show_r90,
    )

    notes: list[str] = []

    if alignment.method == "features":
        notes.append(
            "Рамка листа не найдена, снимок совмещён "
            "только по характерным точкам."
        )

    if not shots:
        notes.append("Пробоины не обнаружены.")

    return AnalysisResult(
        width=width,
        height=height,
        mm_per_pixel=mapping.mm_per_pixel,
        scale_source=scale_source,
        alignment_method=alignment.method,
        alignment_inliers=alignment.inliers,
        shots=shots,
        metrics=metrics,
        overlay=overlay,
        mask=binary,
        aligned=aligned,
        notes=notes,
    )
