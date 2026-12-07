"""Bound request bytes before multipart parsing can spool unbounded data."""
from starlette.responses import JSONResponse


class BodyLimitMiddleware:
    def __init__(self, app, maximum: int):
        self.app = app
        self.maximum = maximum

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        messages = []
        size = 0
        if scope.get("method") in {"POST", "PUT", "PATCH"}:
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                size += len(message.get("body", b""))
                if size > self.maximum:
                    response = JSONResponse({"detail": "Request body exceeds upload limit"}, status_code=413)
                    return await response(scope, receive, send)
                messages.append(message)
                if not message.get("more_body", False):
                    break
        index = 0
        async def bounded_receive():
            nonlocal index
            if index < len(messages):
                message = messages[index]
                index += 1
                return message
            return await receive()
        await self.app(scope, bounded_receive, send)
