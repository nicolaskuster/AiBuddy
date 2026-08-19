"""Keep real GitHub Copilot OAuth tokens inside the proxy process."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from mitmproxy import http

logger = logging.getLogger(__name__)

TOKEN_HOST = "github.com"
TOKEN_PATH = "/login/oauth/access_token"
API_HOST = "api.githubcopilot.com"
TOKEN_STORE = Path("/home/mitmproxy/.mitmproxy-token/github-copilot-token.json")

STUB_ACCESS_TOKEN = "ghu_STUB000000000000000000000000000000000000"


class GitHubCopilotAuthInterceptor:
    def __init__(self) -> None:
        self._access_token: str | None = None

    def load(self, loader) -> None:
        try:
            tokens = json.loads(TOKEN_STORE.read_text())
        except FileNotFoundError:
            return
        except (OSError, TypeError, ValueError) as exc:
            logger.warning("[ai-buddy] could not read GitHub Copilot token store: %s", exc)
            return

        if not isinstance(tokens, dict):
            logger.warning("[ai-buddy] GitHub Copilot token store has an invalid format")
            return

        access_token = tokens.get("access_token")
        if isinstance(access_token, str) and access_token:
            self._access_token = access_token

    def request(self, flow: http.HTTPFlow) -> None:
        if flow.request.pretty_host != API_HOST:
            return

        if (
            self._access_token
            and flow.request.headers.get("authorization")
            == f"Bearer {STUB_ACCESS_TOKEN}"
        ):
            flow.request.headers["authorization"] = f"Bearer {self._access_token}"

    def response(self, flow: http.HTTPFlow) -> None:
        if (
            not self._is_token_request(flow.request)
            or flow.response is None
            or not flow.response.content
        ):
            return

        try:
            body = json.loads(flow.response.get_text())
        except (TypeError, ValueError):
            return

        if not isinstance(body, dict):
            return

        access_token = body.get("access_token")
        if not isinstance(access_token, str) or not access_token:
            return

        self._access_token = access_token
        body["access_token"] = STUB_ACCESS_TOKEN
        self._persist_token()
        flow.response.text = json.dumps(body)

    @staticmethod
    def _is_token_request(request: http.Request) -> bool:
        return (
            request.pretty_host == TOKEN_HOST
            and request.path.split("?", 1)[0] == TOKEN_PATH
        )

    def _persist_token(self) -> None:
        temporary_store = TOKEN_STORE.with_suffix(".tmp")

        try:
            TOKEN_STORE.parent.mkdir(parents=True, exist_ok=True)
            descriptor = os.open(
                temporary_store,
                os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
                0o600,
            )
            os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "w") as file:
                json.dump({"access_token": self._access_token}, file)
            temporary_store.replace(TOKEN_STORE)
        except OSError as exc:
            logger.warning("[ai-buddy] could not persist GitHub Copilot token: %s", exc)
