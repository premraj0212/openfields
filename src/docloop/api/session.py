"""Signing in with the one shared password. Sessions live in memory, so a restart ends them."""

from __future__ import annotations

import ipaddress
import secrets
import time

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

COOKIE = "docloop_session"
LASTS = 7 * 24 * 3600
TRIES, WINDOW = 10, 60  # wrong passwords allowed per address, and in how many seconds
REMEMBERED = 10_000  # addresses

router = APIRouter()


class SignIn(BaseModel):
    password: str = Field(max_length=1000)


class Sessions:
    def __init__(self, password: str | None):
        self.password = password
        self._ends: dict[str, float] = {}
        self._wrong: dict[str, list[float]] = {}

    def start(self, given: str, address: str) -> str | None:
        """A new session, or None when the password is wrong."""
        now = time.monotonic()
        address = _network(address)
        recent = [t for t in self._wrong.pop(address, []) if now - t <= WINDOW]
        if recent:
            self._wrong[address] = recent  # back in at the end, so the oldest are first
        if len(recent) >= TRIES:  # per address, so nobody can lock the others out
            raise HTTPException(429, "Too many wrong passwords. Wait a minute, then try again.")
        if not secrets.compare_digest(given.encode(), (self.password or "").encode()):
            self._wrong[address] = [*recent, now]
            if len(self._wrong) > REMEMBERED:
                del self._wrong[next(iter(self._wrong))]
            return None
        self._ends = {k: end for k, end in self._ends.items() if end > now}
        token = secrets.token_urlsafe(32)
        self._ends[token] = now + LASTS
        return token

    def knows(self, request: Request) -> bool:
        if not self.password:
            return True
        return self._ends.get(request.cookies.get(COOKIE, ""), 0) > time.monotonic()

    def end(self, request: Request) -> None:
        self._ends.pop(request.cookies.get(COOKIE, ""), None)


def _network(address: str) -> str:
    """One IPv6 user has billions of addresses, so count their whole network as one."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return address
    return str(ipaddress.ip_network((ip, 64), strict=False)) if ip.version == 6 else address


def open_to_all(path: str) -> bool:
    """The page that asks for the password. It holds no documents. /v1/ checks its own keys."""
    return path in ("/", "/index.html", "/api/session") or path.startswith(("/assets/", "/v1/"))


@router.get("/api/session")
async def session(request: Request):
    sessions: Sessions = request.app.state.sessions
    return {"required": bool(sessions.password), "signed_in": sessions.knows(request)}


@router.post("/api/session")
async def sign_in(body: SignIn, request: Request, response: Response):
    sessions: Sessions = request.app.state.sessions
    if not sessions.password:
        return {"required": False, "signed_in": True}
    token = sessions.start(body.password, request.client.host if request.client else "")
    if not token:
        raise HTTPException(401, "That password is not right.")
    response.set_cookie(
        COOKIE,
        token,
        max_age=LASTS,
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
    )
    return {"required": True, "signed_in": True}


@router.delete("/api/session", status_code=204)
async def sign_out(request: Request, response: Response):
    request.app.state.sessions.end(request)
    response.delete_cookie(COOKIE)
