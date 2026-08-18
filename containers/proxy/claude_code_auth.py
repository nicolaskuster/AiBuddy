"""Observe Claude Code OAuth token traffic without modifying it."""

from __future__ import annotations

import json
import logging
from urllib.parse import parse_qsl, urlencode

from mitmproxy import http

logger = logging.getLogger(__name__)

TOKEN_HOST = "platform.claude.com"
TOKEN_PATH = "/v1/oauth/token"
REDACTED = "[REDACTED]"
SENSITIVE_FIELDS = {
    "access_token",
    "assertion",
    "authorization_code",
    "client_assertion",
    "client_secret",
    "code",
    "code_verifier",
    "device_code",
    "id_token",
    "refresh_token",
}


def _is_token_request(request: http.Request) -> bool:
    return (
        request.pretty_host == TOKEN_HOST
        and request.path.split("?", 1)[0] == TOKEN_PATH
    )


def _redact_json(value: object) -> object:
    if isinstance(value, dict):
        return {
            key: REDACTED if key.lower() in SENSITIVE_FIELDS else _redact_json(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_redact_json(item) for item in value]
    return value


def _safe_body(message: http.Message) -> str:
    if not message.content:
        return "<empty>"

    content_type = message.headers.get("content-type", "").lower()
    text = message.get_text(strict=False)

    if "json" in content_type:
        try:
            return json.dumps(_redact_json(json.loads(text)), ensure_ascii=True)
        except (TypeError, ValueError):
            return "<unparseable JSON body omitted>"

    if "application/x-www-form-urlencoded" in content_type:
        try:
            fields = parse_qsl(text, keep_blank_values=True, strict_parsing=True)
        except ValueError:
            return "<unparseable form body omitted>"
        return urlencode(
            [
                (key, REDACTED if key.lower() in SENSITIVE_FIELDS else value)
                for key, value in fields
            ]
        )

    return f"<body omitted for content type {content_type or 'unknown'}>"


class ClaudeCodeAuthObserver:
    def request(self, flow: http.HTTPFlow) -> None:
        if not _is_token_request(flow.request):
            return
        logger.info(
            "[ai-buddy] Claude Code auth request: %s",
            _safe_body(flow.request),
        )

    def response(self, flow: http.HTTPFlow) -> None:
        if not _is_token_request(flow.request) or flow.response is None:
            return
        logger.info(
            "[ai-buddy] Claude Code auth response (%s): %s",
            flow.response.status_code,
            _safe_body(flow.response),
        )
