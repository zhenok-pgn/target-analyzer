"""Вычитание эталона и бинаризация (этап diff_threshold проекта Scan)."""

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True, slots=True)
class DiffThresholdParams:
    use_adaptive: bool = False
    gaussian_sigma: float = 1.5
    morph_kernel_size: int = 3
    morph_iterations: int = 1
    clahe_clip_limit: float = 1.5
    clahe_tile_grid_size: int = 8
    adaptive_block_size: int = 11
    adaptive_c: float = 0.0


def normalize_image(
    gray: np.ndarray,
    clahe_clip_limit: float,
    tile_grid_size: int,
) -> np.ndarray:
    clahe = cv2.createCLAHE(
        clipLimit=clahe_clip_limit,
        tileGridSize=(tile_grid_size, tile_grid_size),
    )

    return clahe.apply(gray)


def diff_and_threshold(
    aligned_gray: np.ndarray,
    template_gray: np.ndarray,
    params: DiffThresholdParams,
) -> np.ndarray:
    """Бинарная маска отличий снимка от эталона."""

    if aligned_gray.shape != template_gray.shape:
        raise ValueError(
            "Aligned image and template must have "
            "the same shape"
        )

    normalized_aligned = normalize_image(
        aligned_gray,
        params.clahe_clip_limit,
        params.clahe_tile_grid_size,
    )

    normalized_template = normalize_image(
        template_gray,
        params.clahe_clip_limit,
        params.clahe_tile_grid_size,
    )

    diff = cv2.absdiff(
        normalized_aligned,
        normalized_template,
    )

    if params.gaussian_sigma > 0:
        kernel = max(
            3,
            int(params.gaussian_sigma * 6 + 1) // 2 * 2 + 1,
        )

        diff = cv2.GaussianBlur(
            diff,
            (kernel, kernel),
            params.gaussian_sigma,
        )

    block_size = max(3, params.adaptive_block_size | 1)

    morph_kernel = cv2.getStructuringElement(
        cv2.MORPH_ELLIPSE,
        (params.morph_kernel_size, params.morph_kernel_size),
    )

    def clean(binary: np.ndarray) -> np.ndarray:
        binary = cv2.morphologyEx(
            binary,
            cv2.MORPH_OPEN,
            morph_kernel,
            iterations=params.morph_iterations,
        )

        return cv2.morphologyEx(
            binary,
            cv2.MORPH_CLOSE,
            morph_kernel,
            iterations=params.morph_iterations,
        )

    def adaptive(offset: float) -> np.ndarray:
        return cv2.adaptiveThreshold(
            diff,
            255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY,
            block_size,
            offset,
        )

    if params.use_adaptive:
        binary = adaptive(params.adaptive_c)
    else:
        _, binary = cv2.threshold(
            diff,
            0,
            255,
            cv2.THRESH_BINARY + cv2.THRESH_OTSU,
        )

    binary = clean(binary)
    best = int(np.count_nonzero(binary))

    # Если почти ничего не осталось, пробуем мягче.
    if best < 10:
        fallback = max(
            5.0,
            float(diff.mean()) + 0.5 * float(diff.std()),
        )

        _, loose = cv2.threshold(
            diff,
            fallback,
            255,
            cv2.THRESH_BINARY,
        )

        loose = clean(loose)
        count = int(np.count_nonzero(loose))

        if count > best:
            binary, best = loose, count

    if best < 10:
        aggressive = clean(adaptive(params.adaptive_c - 2.0))
        count = int(np.count_nonzero(aggressive))

        if count > best:
            binary = aggressive

    return binary
