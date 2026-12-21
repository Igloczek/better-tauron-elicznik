"""Fake aiohttp ClientSession for unit tests (real cookie jar, scripted responses)."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from aiohttp import CookieJar
from multidict import CIMultiDict
from yarl import URL


class FakeContent:
    def __init__(self, raw: bytes) -> None:
        self._raw = raw

    async def read(self, n: int = -1) -> bytes:
        if n < 0:
            return self._raw
        return self._raw[:n]


class FakeResponse:
    def __init__(
        self,
        *,
        status: int = 200,
        text: str = "",
        json: Any = None,
        headers: dict[str, str] | None = None,
        url: str = "",
    ) -> None:
        self.status = status
        self._text = text if json is None else __import__("json").dumps(json)
        self.headers = CIMultiDict(headers or {})
        if json is not None and "content-type" not in {k.lower() for k in self.headers}:
            self.headers["content-type"] = "application/json"
        self.url = URL(url)
        self.content = FakeContent(self._text.encode("utf-8"))

    async def text(self) -> str:
        return self._text

    async def __aenter__(self) -> FakeResponse:
        return self

    async def __aexit__(self, *args: Any) -> None:
        return None


Handler = Callable[[str, URL, Any, "FakeSession"], FakeResponse]


class FakeSession:
    def __init__(self) -> None:
        self.cookie_jar = CookieJar(unsafe=True)
        self.routes: list[tuple[str, Callable[[URL], bool], Handler]] = []
        self.calls: list[tuple[str, str, Any]] = []
        self.closed = False
        self.detached = False

    def route(
        self,
        method: str,
        matcher: str | Callable[[URL], bool],
        handler: Handler | FakeResponse,
    ) -> None:
        if isinstance(matcher, str):
            expected = matcher

            def match_url(url: URL) -> bool:
                return str(url) == expected or str(url).startswith(expected)
        else:
            match_url = matcher
        if isinstance(handler, FakeResponse):

            def handler_fn(method_name: str, url: URL, data: Any, session: FakeSession) -> FakeResponse:
                return handler
        else:
            handler_fn = handler
        self.routes.append((method.upper(), match_url, handler_fn))

    def request(
        self,
        method: str,
        url: str,
        *,
        data: Any = None,
        params: dict[str, str] | None = None,
        headers: Any = None,
        timeout: Any = None,
        allow_redirects: bool = True,
        **kwargs: Any,
    ) -> FakeResponse:
        full = URL(url)
        if params:
            full = full.with_query(params)
        self.calls.append((method, str(full), data))
        for route_method, matcher, handler in self.routes:
            if route_method == method.upper() and matcher(full):
                response = handler(method, full, data, self)
                if not response.url:
                    response.url = full
                return response
        raise AssertionError(f"No fake route for {method.upper()} {full}")

    def get(self, url: str, **kwargs: Any) -> FakeResponse:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs: Any) -> FakeResponse:
        return self.request("POST", url, **kwargs)

    async def close(self) -> None:
        self.closed = True

    def detach(self) -> None:
        self.detached = True
        self.closed = True


def set_cookie(session: FakeSession, name: str, value: str, url: str) -> None:
    session.cookie_jar.update_cookies({name: value}, response_url=URL(url))
