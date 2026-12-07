import asyncio
from pathlib import Path

import pytest

from app.api.limits import BodyLimitMiddleware
from app.jobs.artifacts import inside, write_private


def test_streaming_limit_stops_before_parser():
    called = False
    sent = []
    async def application(scope, receive, send):
        nonlocal called
        called = True
    messages = iter([{"type": "http.request", "body": b"123", "more_body": True},
                     {"type": "http.request", "body": b"456", "more_body": False}])
    async def receive():
        return next(messages)
    async def send(message):
        sent.append(message)
    asyncio.run(BodyLimitMiddleware(application, 5)({"type": "http", "method": "POST"}, receive, send))
    assert not called
    assert sent[0]["status"] == 413


def test_streaming_limit_replays_bounded_body():
    sent = []
    seen = []
    messages = iter([{"type": "http.request", "body": b"123", "more_body": False}])
    async def application(scope, receive, send):
        seen.append(await receive())
    async def receive():
        return next(messages)
    async def send(message):
        sent.append(message)
    asyncio.run(BodyLimitMiddleware(application, 5)({"type": "http", "method": "POST"}, receive, send))
    assert seen[0]["body"] == b"123"


@pytest.mark.parametrize("relative", ["../outside", "/outside", "a/../../outside", "C:/outside", "a\\outside", "./a", "a//b"])
def test_artifact_paths_reject_traversal(tmp_path, relative):
    with pytest.raises(ValueError):
        inside(tmp_path, relative)


def test_immutable_retry_write(tmp_path):
    path = tmp_path / "original"
    write_private(path, b"first")
    write_private(path, b"first", same_content_ok=True)
    with pytest.raises(ValueError, match="differs"):
        write_private(path, b"second", same_content_ok=True)
    assert path.read_bytes() == b"first"
