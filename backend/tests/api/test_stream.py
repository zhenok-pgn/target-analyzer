from io import BytesIO
from uuid import uuid4

import pytest
from fastapi import FastAPI, WebSocketDisconnect
from fastapi.testclient import TestClient
from PIL import Image

from app.api.v1.routers import stream


@pytest.fixture
def client():

    app = FastAPI()

    app.include_router(
        stream.router,
        prefix="/api/v1",
    )

    with TestClient(app) as client:
        yield client


@pytest.fixture
def jpeg_frame():

    buffer = BytesIO()

    Image.new(
        "RGB",
        (320, 240),
        color="white",
    ).save(
        buffer,
        format="JPEG",
    )

    return buffer.getvalue()


def test_receive_frames(
    client,
    jpeg_frame,
    monkeypatch,
):
    monkeypatch.setattr(
        stream,
        "authorize_stream",
        lambda *args: None,
    )

    session_id = uuid4()

    with client.websocket_connect(
        f"/api/v1/sessions/{session_id}/stream"
    ) as websocket:

        websocket.send_json(
            {
                "access_token": "test-token"
            }
        )

        ready = websocket.receive_json()

        assert ready["type"] == "ready"

        for index in range(1, 3):

            websocket.send_bytes(
                jpeg_frame
            )

            response = websocket.receive_json()

            assert response == {
                "type": "frame_received",
                "frame_number": index,
                "width": 320,
                "height": 240,
            }


def test_stream_access_denied(
    client,
    monkeypatch,
):
    def deny_access(*args):

        raise stream.StreamAccessError(
            "Access denied"
        )

    monkeypatch.setattr(
        stream,
        "authorize_stream",
        deny_access,
    )

    session_id = uuid4()

    with client.websocket_connect(
        f"/api/v1/sessions/{session_id}/stream"
    ) as websocket:

        websocket.send_json(
            {
                "access_token": "invalid-token"
            }
        )

        with pytest.raises(
            WebSocketDisconnect
        ) as exc:

            websocket.receive_json()

        assert exc.value.code == 1008