"""OAuth authorization code + PKCE. Provider credentials never reach the SPA."""

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from http.client import HTTPException as HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from fastapi import HTTPException

PROVIDERS = {
    "google": (
        "https://accounts.google.com/o/oauth2/v2/auth",
        "https://oauth2.googleapis.com/token",
        "https://openidconnect.googleapis.com/v1/userinfo",
    ),
    "yandex": (
        "https://oauth.yandex.ru/authorize",
        "https://oauth.yandex.ru/token",
        "https://login.yandex.ru/info?format=json",
    ),
}
TTL = 600
COOKIE = "admitly_oauth"


def _config(provider):
    if provider not in PROVIDERS:
        raise HTTPException(404, "Unknown provider")
    origin = os.getenv("OAUTH_ORIGIN", "").rstrip("/")
    url = urlsplit(origin)
    local = url.hostname in ("localhost", "127.0.0.1")
    client = os.getenv(provider.upper() + "_CLIENT_ID")
    secret = os.getenv(provider.upper() + "_CLIENT_SECRET")
    if (
        not client
        or not secret
        or not url.hostname
        or url.path
        or url.query
        or url.fragment
        or url.username
        or not (url.scheme == "https" or (local and url.scheme == "http"))
    ):
        raise HTTPException(503, "Provider not configured")
    return client, secret, origin + "/auth/callback/" + provider


def _state(provider, flow, secret):
    return hmac.new(
        secret.encode(), f"{provider}:{flow}".encode(), hashlib.sha256
    ).hexdigest()


def start(provider, response):
    client, secret, redirect = _config(provider)
    verifier = secrets.token_urlsafe(48)
    flow = f"{int(time.time())}.{verifier}"
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .decode()
        .rstrip("=")
    )
    params = {
        "client_id": client,
        "redirect_uri": redirect,
        "response_type": "code",
        "state": _state(provider, flow, secret),
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "scope": "openid" if provider == "google" else "login:info",
    }
    response.set_cookie(
        COOKIE,
        flow,
        max_age=TTL,
        httponly=True,
        secure=redirect.startswith("https:"),
        samesite="lax",
        path="/auth/social",
    )
    response.headers["Cache-Control"] = "no-store"
    return {"url": PROVIDERS[provider][0] + "?" + urlencode(params)}


def _json(request):
    with urlopen(request, timeout=8) as response:
        return json.load(response)


def verify(payload, flow):
    provider = payload.provider
    client, secret, redirect = _config(provider)
    if not flow or not hmac.compare_digest(
        _state(provider, flow, secret), payload.state
    ):
        raise HTTPException(400, "Invalid state")
    timestamp, verifier = flow.split(".")
    if not 0 <= time.time() - int(timestamp) < TTL:
        raise HTTPException(400, "Expired request")
    _, token_url, user_url = PROVIDERS[provider]
    data = urlencode(
        {
            "grant_type": "authorization_code",
            "code": payload.code,
            "code_verifier": verifier,
            "redirect_uri": redirect,
            "client_id": client,
            "client_secret": secret,
        }
    ).encode()
    try:
        token = _json(Request(token_url, data=data))["access_token"]
        if not isinstance(token, str) or not token:
            raise ValueError()
        scheme = "Bearer " if provider == "google" else "OAuth "
        info = _json(Request(user_url, headers={"Authorization": scheme + token}))
        subject = info["sub" if provider == "google" else "id"]
        if not isinstance(subject, str) or not subject.strip():
            raise ValueError()
        return subject
    except (OSError, HTTPError, KeyError, ValueError, TypeError):
        # Never forward OAuth responses, request parameters or provider exceptions.
        raise HTTPException(401, "Could not verify sign-in") from None
