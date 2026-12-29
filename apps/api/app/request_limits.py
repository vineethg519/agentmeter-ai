"""Bound ingestion bodies before JSON parsing; never echo invalid inputs."""
from starlette.responses import JSONResponse


class IngestionBodyLimit:
    def __init__(self, app, max_bytes=262144):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not (
            scope["method"] == "POST" and
            scope["path"].rstrip("/") in {"/api/v1/events", "/api/v1/events/batch", "/api/v1/pricing"}
        ):
            await self.app(scope, receive, send)
            return
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > self.max_bytes:
                await JSONResponse({"detail": "Request body too large"}, 413)(
                    scope, receive, send)
                return
            body.extend(chunk)
            if not message.get("more_body", False):
                break
        delivered = False

        async def replay():
            nonlocal delivered
            if delivered:
                return await receive()
            delivered = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, replay, send)
