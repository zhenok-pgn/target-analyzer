from dataclasses import dataclass
from io import BytesIO

import numpy as np
from PIL import Image, UnidentifiedImageError


MAX_FRAME_BYTES = 8 * 1024 * 1024
MAX_FRAME_PIXELS = 8_500_000
MAX_FRAME_DIMENSION = 4096


class InvalidFrameError(ValueError):
    """Некорректное или неподдерживаемое изображение."""


class FrameTooLargeError(InvalidFrameError):
    """Превышен допустимый размер изображения."""


@dataclass(frozen=True, slots=True)
class Frame:
    """Декодированный кадр."""

    image: np.ndarray
    mime_type: str

    @property
    def width(self) -> int:
        return int(self.image.shape[1])

    @property
    def height(self) -> int:
        return int(self.image.shape[0])

    @property
    def extension(self) -> str:
        return {
            "image/jpeg": ".jpg",
            "image/png": ".png",
        }[self.mime_type]


def decode_frame(data: bytes) -> Frame:
    """
    Декодирует JPEG или PNG в массив BGR.

    Формат определяется по содержимому,
    а не по расширению имени файла.
    """

    if not data:
        raise InvalidFrameError(
            "Empty frame"
        )

    if len(data) > MAX_FRAME_BYTES:
        raise FrameTooLargeError(
            "Frame exceeds maximum byte size"
        )

    try:
        with Image.open(
            BytesIO(data),
            formats=["JPEG", "PNG"],
        ) as image:

            width, height = image.size

            if (
                width <= 0
                or height <= 0
            ):
                raise InvalidFrameError(
                    "Invalid image dimensions"
                )

            if (
                width > MAX_FRAME_DIMENSION
                or height > MAX_FRAME_DIMENSION
                or width * height > MAX_FRAME_PIXELS
            ):
                raise FrameTooLargeError(
                    "Image resolution is too large"
                )

            if getattr(
                image,
                "n_frames",
                1,
            ) != 1:
                raise InvalidFrameError(
                    "Animated images are not supported"
                )

            orientation = image.getexif().get(
                274,
                1,
            )

            if orientation != 1:
                raise InvalidFrameError(
                    "Normalize EXIF orientation before upload"
                )

            mime_type = {
                "JPEG": "image/jpeg",
                "PNG": "image/png",
            }.get(image.format)

            if mime_type is None:
                raise InvalidFrameError(
                    "Unsupported image format"
                )

            image.load()

            rgb = np.asarray(
                image.convert("RGB"),
                dtype=np.uint8,
            )

            bgr = np.ascontiguousarray(
                rgb[:, :, ::-1]
            )

    except InvalidFrameError:
        raise

    except Image.DecompressionBombError as exc:
        raise FrameTooLargeError(
            "Image resolution is too large"
        ) from exc

    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        SyntaxError,
    ) as exc:
        raise InvalidFrameError(
            "Cannot decode image"
        ) from exc

    return Frame(
        image=bgr,
        mime_type=mime_type,
    )