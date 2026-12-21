import json
import os
import re
import threading
import time
from collections import deque
from uuid import uuid4


ANALYSIS_PATH = re.compile(
    r"^/api/v1/apis/[^/]+/analyses$"
)


def _positive_setting(name: str, default: int) -> int:
    raw = os.getenv(name, str(default))

    if not raw.isascii() or not raw.isdecimal():
        raise ValueError(f"Invalid configuration: {name}")

    value = int(raw)

    if value < 1:
        raise ValueError(f"{name} must be positive")

    return value


class RestSecurityLimits:

    def __init__(
        self,
        *,
        max_upload_bytes: int = 5 * 1024 * 1024,
        multipart_overhead_bytes: int = 256 * 1024,
        max_concurrent_creations: int = 5,
        creation_requests_per_minute: int = 30,
        authentication_requests_per_minute: int = 60,
    ):
        settings = (
            max_upload_bytes,
            multipart_overhead_bytes,
            max_concurrent_creations,
            creation_requests_per_minute,
            authentication_requests_per_minute,
        )

        if any(type(x) is not int or x < 1 for x in settings):
            raise ValueError("Security limits must be positive")

        self.max_upload_bytes = max_upload_bytes
        self.max_body_bytes = (
            max_upload_bytes + multipart_overhead_bytes
        )
        self.max_concurrent_creations = max_concurrent_creations
        self.creation_requests_per_minute = (
            creation_requests_per_minute
        )
        self.authentication_requests_per_minute = (
            authentication_requests_per_minute
        )

        self._lock = threading.Lock()
        self._requests = {}
        self._active_creations = 0

    @classmethod
    def from_environment(cls):
        return cls(
            max_upload_bytes=_positive_setting(
                "REST_MAX_UPLOAD_BYTES", 5 * 1024 * 1024
            ),
            multipart_overhead_bytes=_positive_setting(
                "REST_MULTIPART_OVERHEAD_BYTES", 256 * 1024
            ),
            max_concurrent_creations=_positive_setting(
                "REST_MAX_CONCURRENT_CREATIONS", 5
            ),
            creation_requests_per_minute=_positive_setting(
                "REST_CREATION_REQUESTS_PER_MINUTE", 30
            ),
            authentication_requests_per_minute=_positive_setting(
                "REST_AUTH_REQUESTS_PER_MINUTE", 60
            ),
        )

    @staticmethod
    def _is_creation(method: str, path: str) -> bool:
        return method == "POST" and (
            path == "/api/v1/baselines/prepare"
            or ANALYSIS_PATH.fullmatch(path) is not None
        )

    @staticmethod
    def _client_key(scope) -> str:
        # Trust the ASGI client address. Never trust arbitrary
        # X-Forwarded-For headers supplied by a caller.
        client = scope.get("client")

        if client is None:
            return "unknown"

        return str(client[0])

    def check_rate(self, scope) -> int | None:
        path = scope.get("path", "")
        method = scope.get("method", "")

        if self._is_creation(method, path):
            category = "creation"
            limit = self.creation_requests_per_minute
        elif path.startswith("/api/v1/"):
            category = "authentication"
            limit = self.authentication_requests_per_minute
        else:
            return None

        key = (category, self._client_key(scope))
        now = time.monotonic()

        with self._lock:
            # Remove expired entries and bound retained client keys.
            expired = [
                k for k, values in self._requests.items()
                if not values or values[-1] <= now - 60
            ]
            for k in expired:
                del self._requests[k]

            if key not in self._requests:
                if len(self._requests) >= 4096:
                    # Fail closed rather than growing memory without limit.
                    return 60

                self._requests[key] = deque()

            entries = self._requests[key]

            while entries and entries[0] <= now - 60:
                entries.popleft()

            if len(entries) >= limit:
                return max(1, int(61 - (now - entries[0])))

            entries.append(now)

        return None

    def acquire_creation(self) -> bool:
        with self._lock:
            if (
                self._active_creations
                >= self.max_concurrent_creations
            ):
                return False

            self._active_creations += 1
            return True

    def release_creation(self) -> None:
        with self._lock:
            if self._active_creations > 0:
                self._active_creations -= 1


class RestSecurityMiddleware:

    def __init__(self, app, limits: RestSecurityLimits):
        self.app = app
        self.limits = limits

    @staticmethod
    async def _reject(
        send,
        status: int,
        code: str,
        message: str,
        *,
        retry_after: int | None = None,
    ):
        request_id = str(uuid4())

        body = json.dumps({
            "error": {
                "code": code,
                "message": message,
                "details": None,
                "requestId": request_id,
            }
        }).encode("utf-8")

        headers = [
            (b"content-type", b"application/json"),
            (b"cache-control", b"no-store"),
            (b"x-request-id", request_id.encode("ascii")),
        ]

        if retry_after is not None:
            headers.append((
                b"retry-after",
                str(retry_after).encode("ascii"),
            ))

        await send({
            "type": "http.response.start",
            "status": status,
            "headers": headers,
        })

        await send({
            "type": "http.response.body",
            "body": body,
        })

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        method = scope.get("method", "")

        if not path.startswith("/api/v1/"):
            await self.app(scope, receive, send)
            return

        retry_after = self.limits.check_rate(scope)

        if retry_after is not None:
            await self._reject(
                send,
                429,
                "RATE_LIMIT_EXCEEDED",
                "Request rate limit exceeded.",
                retry_after=retry_after,
            )
            return

        creation = self.limits._is_creation(method, path)

        if creation and not self.limits.acquire_creation():
            await self._reject(
                send,
                429,
                "RATE_LIMIT_EXCEEDED",
                "Too many concurrent creation requests.",
                retry_after=1,
            )
            return

        try:
            if not creation:
                await self.app(scope, receive, send)
                return

            headers = dict(scope.get("headers", []))

            media_type = headers.get(
                b"content-type", b""
            ).split(b";", 1)[0].strip().lower()

            if media_type != b"multipart/form-data":
                await self._reject(
                    send, 415,
                    "UNSUPPORTED_MEDIA_TYPE",
                    "Expected multipart/form-data.",
                )
                return

            length = headers.get(b"content-length")

            if length is not None:
                try:
                    declared = int(length)
                except ValueError:
                    declared = -1

                if declared < 0:
                    await self._reject(
                        send, 400, "INVALID_REQUEST",
                        "Invalid Content-Length.",
                    )
                    return

                if declared > self.limits.max_body_bytes:
                    await self._reject(
                        send, 413, "FILE_TOO_LARGE",
                        "Multipart request exceeds the configured limit.",
                    )
                    return

            chunks = bytearray()

            while True:
                message = await receive()

                if message["type"] == "http.disconnect":
                    return

                if message["type"] != "http.request":
                    continue

                chunks.extend(message.get("body", b""))

                if len(chunks) > self.limits.max_body_bytes:
                    await self._reject(
                        send, 413, "FILE_TOO_LARGE",
                        "Multipart request exceeds the configured limit.",
                    )
                    return

                if not message.get("more_body", False):
                    break

            body = bytes(chunks)
            delivered = False

            async def replay():
                nonlocal delivered

                if not delivered:
                    delivered = True
                    return {
                        "type": "http.request",
                        "body": body,
                        "more_body": False,
                    }

                # Subsequent receive calls must remain able to observe
                # a disconnect rather than receiving the body again.
                return await receive()

            await self.app(scope, replay, send)

        finally:
            if creation:
                self.limits.release_creation()
