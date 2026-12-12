"""Thin httpx wrapper over the Gmail REST API.

Deliberately not google-api-python-client: fewer deps, and every method maps
to one REST call so tests can fake the client object entirely.
"""

import base64
import json
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

BASE_URL = "https://gmail.googleapis.com/gmail/v1/users/me"


class GmailAPIError(RuntimeError):
    def __init__(self, status_code: int, detail: str):
        super().__init__(f"Gmail API {status_code}: {detail[:200]}")
        self.status_code = status_code


class HistoryExpiredError(GmailAPIError):
    """history.list returned 404 — the stored cursor is too old."""


@dataclass
class ParsedMessage:
    id: str
    thread_id: str
    sender: str
    subject: str
    snippet: str
    body_text: str
    sent_at: datetime
    direction: str  # "inbound" | "outbound"
    is_bulk: bool = False  # mailing-list / marketing markers in headers


def _headers(payload: dict[str, Any]) -> dict[str, str]:
    return {
        h["name"].lower(): h["value"]
        for h in payload.get("headers", [])
        if "name" in h and "value" in h
    }


def _decode_body(data: str) -> str:
    padded = data + "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(padded).decode("utf-8", errors="replace")


def _extract_text(part: dict[str, Any]) -> str:
    mime = part.get("mimeType", "")
    body = part.get("body", {})
    if mime == "text/plain" and body.get("data"):
        return _decode_body(body["data"])
    if mime == "text/html" and body.get("data"):
        return _strip_html(_decode_body(body["data"]))
    for sub in part.get("parts", []):
        text = _extract_text(sub)
        if text:
            return text
    return ""


_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_RE = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.DOTALL | re.IGNORECASE)


def _strip_html(html: str) -> str:
    return _TAG_RE.sub(" ", _SCRIPT_RE.sub(" ", html))


def _sent_at(msg: dict[str, Any]) -> datetime:
    internal_ms = int(msg.get("internalDate", 0))
    return datetime.fromtimestamp(internal_ms / 1000, tz=timezone.utc)


_BULK_PRECEDENCE = {"bulk", "list", "junk"}


def _is_bulk(headers: dict[str, str]) -> bool:
    """Mailing-list/marketing markers: List-Unsubscribe or bulk precedence.

    Auto-Submitted (RFC 3834) is intentionally excluded because transactional
    application confirmations from HR/university systems routinely set
    ``Auto-Submitted: auto-generated``.
    """
    if "list-unsubscribe" in headers:
        return True
    return headers.get("precedence", "").lower() in _BULK_PRECEDENCE


def parse_message(msg: dict[str, Any], own_email: str | None) -> ParsedMessage:
    payload = msg.get("payload", {})
    headers = _headers(payload)
    sender = headers.get("from", "")
    direction = "outbound" if own_email and own_email.lower() in sender.lower() else "inbound"
    return ParsedMessage(
        id=msg["id"],
        thread_id=msg.get("threadId", ""),
        sender=sender,
        subject=headers.get("subject", ""),
        snippet=msg.get("snippet", ""),
        body_text=_extract_text(payload),
        sent_at=_sent_at(msg),
        direction=direction,
        is_bulk=_is_bulk(headers),
    )


class GmailClient:
    def __init__(self, access_token: str):
        self._client = httpx.Client(
            base_url=BASE_URL,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=30,
        )

    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        # Gmail quota is per-user-per-minute; back off and retry instead of
        # failing the whole sync. Up to ~4 min of retries before giving up.
        for attempt in range(5):
            response = self._client.get(path, params=params)
            if response.status_code == 200:
                return response.json()
            if response.status_code == 404 and path.startswith("/history"):
                raise HistoryExpiredError(404, response.text)
            if self._is_quota_error(response) and attempt < 4:
                time.sleep(15 * (attempt + 1))
                continue
            raise GmailAPIError(response.status_code, response.text)
        raise GmailAPIError(500, "unreachable")

    @staticmethod
    def _is_quota_error(response: httpx.Response) -> bool:
        if response.status_code == 429:
            return True
        if response.status_code != 403:
            return False
        try:
            body = response.json()
        except ValueError:
            return False
        return "quota" in json.dumps(body).lower() or "ratelimit" in json.dumps(
            body
        ).lower()

    def get_profile(self) -> dict[str, Any]:
        return self._get("/profile")

    def list_history_added(self, start_history_id: str) -> list[str]:
        """Message IDs added since the cursor. Pages through history records."""
        ids: list[str] = []
        page_token: str | None = None
        while True:
            params: dict[str, Any] = {
                "startHistoryId": start_history_id,
                "historyTypes": "messageAdded",
            }
            if page_token:
                params["pageToken"] = page_token
            data = self._get("/history", params)
            for record in data.get("history", []):
                for added in record.get("messagesAdded", []):
                    msg_id = added.get("message", {}).get("id")
                    if msg_id:
                        ids.append(msg_id)
            page_token = data.get("nextPageToken")
            if not page_token:
                return ids

    def list_thread_ids(self, query: str, max_results: int = 100) -> list[str]:
        """Thread IDs matching a query — one call per 100 threads vs. two calls
        per message with messages.list + get_message."""
        ids: list[str] = []
        page_token: str | None = None
        while True:
            params: dict[str, Any] = {"q": query, "maxResults": max_results}
            if page_token:
                params["pageToken"] = page_token
            data = self._get("/threads", params)
            ids.extend(t["id"] for t in data.get("threads", []) if "id" in t)
            page_token = data.get("nextPageToken")
            if not page_token:
                return ids

    def list_message_ids(self, query: str, max_results: int = 100) -> list[str]:
        ids: list[str] = []
        page_token: str | None = None
        while True:
            params: dict[str, Any] = {"q": query, "maxResults": max_results}
            if page_token:
                params["pageToken"] = page_token
            data = self._get("/messages", params)
            ids.extend(m["id"] for m in data.get("messages", []) if "id" in m)
            page_token = data.get("nextPageToken")
            if not page_token:
                return ids

    def get_thread(self, thread_id: str) -> dict[str, Any]:
        return self._get(f"/threads/{thread_id}", params={"format": "full"})

    def get_message(self, message_id: str) -> dict[str, Any]:
        return self._get(f"/messages/{message_id}", params={"format": "metadata"})

    def close(self) -> None:
        self._client.close()


def extract_email_address(header_value: str) -> str:
    """'Name <a@b.com>' or 'a@b.com' → 'a@b.com' (lowercased)."""
    match = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", header_value)
    return match.group(0).lower() if match else ""
