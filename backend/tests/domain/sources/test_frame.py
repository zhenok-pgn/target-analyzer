from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from app.domain.sources import (
    FrameTooLargeError,
    InvalidFrameError,
    MAX_FRAME_BYTES,
    MAX_FRAME_DIMENSION,
    decode_frame,
)


def make_image(
    image_format="PNG",
    size=(100, 80),
):
    buffer = BytesIO()

    image = Image.new(
        "RGB",
        size,
        color=(255, 0, 0),
    )

    image.save(
        buffer,
        format=image_format,
    )

    return buffer.getvalue()


def test_decode_png():
    data = make_image("PNG")

    frame = decode_frame(data)

    assert frame.width == 100
    assert frame.height == 80
    assert frame.mime_type == "image/png"

    assert frame.image.shape == (
        80,
        100,
        3,
    )

    assert frame.image.dtype == np.uint8


def test_decode_jpeg():
    data = make_image("JPEG")

    frame = decode_frame(data)

    assert frame.mime_type == "image/jpeg"
    assert frame.extension == ".jpg"

    assert frame.width == 100
    assert frame.height == 80


def test_bgr_channel_order():
    frame = decode_frame(
        make_image("PNG")
    )

    np.testing.assert_array_equal(
        frame.image[0, 0],
        [0, 0, 255],
    )


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"invalid image",
    ],
)
def test_invalid_image(data):

    with pytest.raises(InvalidFrameError):
        decode_frame(data)


def test_frame_byte_limit():

    data = b"x" * (
        MAX_FRAME_BYTES + 1
    )

    with pytest.raises(FrameTooLargeError):
        decode_frame(data)


def test_frame_resolution_limit():

    data = make_image(
        size=(
            MAX_FRAME_DIMENSION + 1,
            100,
        )
    )

    with pytest.raises(FrameTooLargeError):
        decode_frame(data)


def test_unsupported_format():

    data = make_image("BMP")

    with pytest.raises(InvalidFrameError):
        decode_frame(data)