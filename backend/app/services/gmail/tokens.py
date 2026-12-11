"""Gmail OAuth token lifecycle.

Tokens persist to a JSON file under the data dir (gitignored, bind-mounted in
Docker). Single-user app — file storage beats a DB table here. The file holds
the refresh token, access token cache, account email, and any pending OAuth
state; it is plaintext, acceptable on a self-hosted single-user box.
"""

import json
import os
import secrets
import time
from pathlib import Path
from urllib.parse import urlencode

import httpx

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
PROFILE_URL = "https://gmail.googleapis.com/gmail/v1/users/me/profile"

_EXPIRY_SKEW_SECONDS = 60


class OAuthError(RuntimeError):
    pass


def _data_dir() -> Path:
    env_dir = os.environ.get("DATA_DIR")
    if env_dir:
        return Path(env_dir)
    for candidate in (
        Path("/data"),
        Path(__file__).resolve().parents[4] / "data",
        Path.cwd() / "data",
    ):
        if candidate.is_dir():
            return candidate
    return Path.cwd() / "data"


def token_path() -> Path:
    return Path(os.environ.get("GMAIL_TOKEN_FILE", _data_dir() / "gmail_token.json"))


def _state_path() -> Path:
    return token_path().with_suffix(".oauth.json")


def client_id() -> str:
    return os.environ.get("GMAIL_CLIENT_ID", "")


def client_secret() -> str:
    return os.environ.get("GMAIL_CLIENT_SECRET", "")


def is_configured() -> bool:
    return bool(client_id() and client_secret())


def redirect_uri(base_url: str) -> str:
    explicit = os.environ.get("GMAIL_REDIRECT_URI")
    if explicit:
        return explicit
    public = os.environ.get("PUBLIC_URL", "").rstrip("/")
    base = public or base_url.rstrip("/")
    return f"{base}/api/gmail/callback"


def load_token() -> dict | None:
    path = token_path()
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except (json.JSONDecodeError, OSError):
        return None


def save_token(data: dict) -> None:
    path = token_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2))
    try:
        path.chmod(0o600)
    except OSError:
        pass


def is_connected() -> bool:
    token = load_token()
    return bool(token and token.get("refresh_token"))


def create_auth_state(redirect: str) -> str:
    state = secrets.token_urlsafe(24)
    _state_path().write_text(json.dumps({"state": state, "redirect_uri": redirect}))
    return state


def consume_auth_state(state: str) -> str | None:
    """Return the redirect_uri if `state` matches the pending one, else None."""
    path = _state_path()
    if not path.exists():
        return None
    try:
        pending = json.loads(path.read_text())
    except (json.JSONDecodeError, OSError):
        return None
    path.unlink(missing_ok=True)
    if pending.get("state") != state:
        return None
    return pending.get("redirect_uri")


def build_auth_url(redirect: str, state: str) -> str:
    params = {
        "client_id": client_id(),
        "redirect_uri": redirect,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    }
    return f"{AUTH_URL}?{urlencode(params)}"


def exchange_code(code: str, redirect: str) -> dict:
    response = httpx.post(
        TOKEN_URL,
        data={
            "code": code,
            "client_id": client_id(),
            "client_secret": client_secret(),
            "redirect_uri": redirect,
            "grant_type": "authorization_code",
        },
        timeout=30,
    )
    if response.status_code != 200:
        raise OAuthError(f"token exchange failed: {response.status_code} {response.text[:200]}")
    return response.json()


def _fetch_account_email(access_token: str) -> str | None:
    try:
        response = httpx.get(
            PROFILE_URL, headers={"Authorization": f"Bearer {access_token}"}, timeout=30
        )
        if response.status_code == 200:
            return response.json().get("emailAddress")
    except httpx.HTTPError:
        pass
    return None


def complete_authorization(code: str, redirect: str) -> dict:
    """Exchange code, enrich with account email, persist, return stored token."""
    token = exchange_code(code, redirect)
    token["obtained_at"] = time.time()
    email = _fetch_account_email(token.get("access_token", ""))
    if email:
        token["email"] = email
    save_token(token)
    return token


def get_access_token() -> str:
    token = load_token()
    if token is None:
        raise OAuthError("Gmail is not connected")
    if token.get("access_token") and time.time() < token.get("expires_at", 0) - _EXPIRY_SKEW_SECONDS:
        return token["access_token"]
    if not token.get("refresh_token"):
        raise OAuthError("Gmail token has no refresh_token — reconnect required")
    response = httpx.post(
        TOKEN_URL,
        data={
            "refresh_token": token["refresh_token"],
            "client_id": client_id(),
            "client_secret": client_secret(),
            "grant_type": "refresh_token",
        },
        timeout=30,
    )
    if response.status_code != 200:
        raise OAuthError(f"token refresh failed: {response.status_code}")
    fresh = response.json()
    token["access_token"] = fresh["access_token"]
    token["expires_at"] = time.time() + fresh.get("expires_in", 3600)
    token["obtained_at"] = time.time()
    save_token(token)
    return token["access_token"]


def account_email() -> str | None:
    token = load_token()
    return token.get("email") if token else None
