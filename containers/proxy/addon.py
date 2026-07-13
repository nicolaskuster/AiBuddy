"""AI Buddy egress proxy addon — Claude token broker.

The agent never holds a real Anthropic token:

  • The agent ships with a STATIC placeholder credential baked into its image
    (containers/Agent/claude-credentials.json). Claude Code trusts an already
    present credential file without validating the token content, so the agent
    believes it is logged in while holding only a STUB.

  • platform.claude.com/v1/oauth/token is never allowed to hand a real token to
    the agent:
      - refresh_token grants  → short-circuited with a synthetic STUB response,
        so Claude Code's periodic refresh "succeeds" and it stays logged in
        (forwarding the fake refresh token would 400 and log the agent out).
      - authorization_code grants (a deliberate one-time `claude /login` used to
        seed the proxy) → forwarded so we can capture the real tokens, then the
        response is rewritten to the STUB so the agent still never receives the
        real one.

  • On api.anthropic.com the STUB `Authorization` is replaced with the real
    access token from the proxy-only store, and `anthropic-beta` is ensured.

The real tokens live only in the proxy store (STORE_PATH), never in the agent.
Because the agent never refreshes, keeping the real access token alive past its
~8h lifetime is the proxy's job (Step 3, not yet implemented) — the proxy is the
sole owner of the token so it may rotate the refresh token freely.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from pathlib import Path

from mitmproxy import http

logger = logging.getLogger(__name__)

TOKEN_HOST = "platform.claude.com"
TOKEN_PATH = "/v1/oauth/token"
API_HOST = "api.anthropic.com"

# mitmproxy generates its own CA on first start into its confdir (a named
# volume, proxy-only — private key included). We export just the public cert
# into a separate named volume (mounted read-only into the agent) so the
# private key never has to be shared.
CONFDIR = Path(os.environ.get("AI_BUDDY_MITM_CONFDIR", "/home/mitmproxy/.mitmproxy"))
MITM_CA_CERT = CONFDIR / "mitmproxy-ca-cert.pem"

# The real Anthropic access/refresh tokens live in their own named volume,
# separate from the CA confdir above (proxy-only, never mounted into the agent).
STORE_PATH = Path(
    os.environ.get(
        "AI_BUDDY_TOKEN_STORE",
        "/home/mitmproxy/.mitmproxy-token/ai-buddy-token.json",
    )
)
PUBLIC_CA_DIR = Path(
    os.environ.get("AI_BUDDY_PUBLIC_CA_DIR", "/home/mitmproxy/.mitmproxy-public")
)
PUBLIC_CA_DEST = PUBLIC_CA_DIR / "ai-buddy-ca.crt"

BETA_HEADER = os.environ.get("ANTHROPIC_BETA_HEADER", "oauth-2025-04-20")

# Must match the baked agent credential (containers/Agent/claude-credentials.json)
# so a stubbed refresh response looks exactly like the boot credential.
_STUB_ACCESS_TOKEN = "sk-ant-oat01-STUB000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000-AA"
_STUB_REFRESH_TOKEN = "sk-ant-ort01-STUB000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000-AA"
_STUB_SCOPES = (
    "user:file_upload user:inference user:mcp_servers "
    "user:profile user:sessions:claude_code"
)
_STUB_EXPIRES_IN = 31_536_000  # 1 year; each refresh is stubbed anyway


def _stub_token_response() -> http.Response:
    """A synthetic OAuth2 token response so Claude Code's refresh 'succeeds'
    without a real token ever reaching the agent."""
    body = {
        "token_type": "Bearer",
        "access_token": _STUB_ACCESS_TOKEN,
        "refresh_token": _STUB_REFRESH_TOKEN,
        "expires_in": _STUB_EXPIRES_IN,
        "scope": _STUB_SCOPES,
    }
    return http.Response.make(
        200, json.dumps(body).encode(), {"Content-Type": "application/json"}
    )


def _read_ca_cert() -> bytes | None:
    """Read mitmproxy's generated CA cert, or None if it isn't written yet."""
    try:
        return MITM_CA_CERT.read_bytes()
    except OSError:
        pass
    # Older confdirs (pre-dating this addon) only have the combined key+cert
    # PEM. Extract just the certificate block from it rather than requiring
    # a wipe (which would also discard STORE_PATH).
    try:
        combined = CONFDIR.joinpath("mitmproxy-ca.pem").read_text()
        start = combined.index("-----BEGIN CERTIFICATE-----")
        end = combined.index("-----END CERTIFICATE-----", start) + len(
            "-----END CERTIFICATE-----"
        )
        return (combined[start:end] + "\n").encode()
    except (OSError, ValueError):
        return None


def _grant_type(request: http.Request) -> str | None:
    try:
        form = request.urlencoded_form
        if form and "grant_type" in form:
            return form["grant_type"]
    except Exception:
        pass
    try:
        data = json.loads(request.get_text() or "{}")
        if isinstance(data, dict):
            return data.get("grant_type")
    except (ValueError, TypeError):
        pass
    return None


class ClaudeTokenBroker:
    def __init__(self) -> None:
        self.access_token: str | None = None
        self.refresh_token: str | None = None
        self._logged_injection = False

    # -- lifecycle ---------------------------------------------------------

    def load(self, loader) -> None:
        try:
            data = json.loads(STORE_PATH.read_text())
        except FileNotFoundError:
            logger.info("[ai-buddy] no stored token yet — seed once with 'claude /login'")
            return
        except (ValueError, OSError) as exc:
            logger.warning("[ai-buddy] could not read token store: %s", exc)
            return
        self.access_token = data.get("access_token")
        self.refresh_token = data.get("refresh_token")
        logger.info(
            "[ai-buddy] loaded stored token (access=%s refresh=%s)",
            bool(self.access_token),
            bool(self.refresh_token),
        )

    async def running(self) -> None:
        """Fires once the proxy has fully started, i.e. after mitmproxy's
        CertStore has generated the CA in CONFDIR. Export the public half so
        the agent can trust it without ever mounting the private key.

        On a brand-new confdir, CertStore can still be writing the CA to disk
        at the exact moment this fires, so a first read can race it. mitmdump
        treats any addon logger.error() during startup as fatal and exits —
        so this retries briefly on a plain WARNING rather than crashing the
        whole proxy over a startup timing gap that resolves itself. Uses
        asyncio.sleep, not time.sleep, since this runs on mitmproxy's event
        loop and a blocking sleep would stall the whole proxy.
        """
        cert = None
        for _ in range(10):
            cert = _read_ca_cert()
            if cert is not None:
                break
            await asyncio.sleep(0.3)
        if cert is None:
            logger.warning("[ai-buddy] could not read generated CA cert after retrying")
            return
        if PUBLIC_CA_DEST.exists() and PUBLIC_CA_DEST.read_bytes() == cert:
            return
        try:
            PUBLIC_CA_DEST.parent.mkdir(parents=True, exist_ok=True)
            tmp = PUBLIC_CA_DEST.with_suffix(".tmp")
            tmp.write_bytes(cert)
            tmp.replace(PUBLIC_CA_DEST)
        except OSError as exc:
            logger.warning("[ai-buddy] could not export public CA cert: %s", exc)
            return
        logger.info("[ai-buddy] exported public CA cert to %s", PUBLIC_CA_DEST)

    def _persist(self) -> None:
        payload = {
            "access_token": self.access_token,
            "refresh_token": self.refresh_token,
            "updated_at": int(time.time()),
        }
        try:
            STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
            tmp = STORE_PATH.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload))
            tmp.chmod(0o600)
            tmp.replace(STORE_PATH)
        except OSError as exc:
            logger.error("[ai-buddy] could not persist token store: %s", exc)

    # -- requests ----------------------------------------------------------

    def request(self, flow: http.HTTPFlow) -> None:
        host = flow.request.pretty_host

        if host == TOKEN_HOST:
            if flow.request.path.split("?", 1)[0] != TOKEN_PATH:
                return  # other platform.claude.com paths pass through
            grant = _grant_type(flow.request)
            if grant == "authorization_code":
                # A deliberate seeding login: forward it so the response hook can
                # capture the real tokens; the response is stubbed there too.
                logger.info("[ai-buddy] seeding login (authorization_code) — capturing real tokens")
                return
            # refresh_token (or anything else): never forward, hand back a STUB
            # so Claude Code stays logged in without touching the real token.
            logger.info("[ai-buddy] stubbed /v1/oauth/token grant=%s (refresh not forwarded)", grant)
            flow.metadata["ai_buddy_stub"] = True
            flow.response = _stub_token_response()
            return

        if host == API_HOST:
            if "authorization" not in flow.request.headers:
                return  # unauthenticated endpoint (e.g. /api/hello)
            if not self.access_token:
                logger.warning(
                    "[ai-buddy] %s needs auth but no token stored — seed with 'claude /login'",
                    flow.request.path,
                )
                return
            for h in ("Authorization", "authorization", "X-Api-Key", "x-api-key"):
                flow.request.headers.pop(h, None)
            flow.request.headers["Authorization"] = f"Bearer {self.access_token}"
            existing = flow.request.headers.get("anthropic-beta", "")
            betas = [b.strip() for b in existing.split(",") if b.strip()]
            if BETA_HEADER not in betas:
                betas.insert(0, BETA_HEADER)
            flow.request.headers["anthropic-beta"] = ",".join(betas)
            if not self._logged_injection:
                self._logged_injection = True
                logger.info("[ai-buddy] injecting the proxy's real access token on api.anthropic.com")

    # -- responses: capture the real tokens from the seeding login ---------

    def response(self, flow: http.HTTPFlow) -> None:
        if flow.metadata.get("ai_buddy_stub"):
            return  # our own synthetic stub — nothing to capture
        if flow.request.pretty_host != TOKEN_HOST:
            return
        if flow.request.path.split("?", 1)[0] != TOKEN_PATH:
            return
        if flow.response is None or not flow.response.content:
            return
        try:
            data = json.loads(flow.response.get_text() or "{}")
        except ValueError:
            return
        if not isinstance(data, dict):
            return

        access = data.get("access_token")
        if not access:
            return  # error response (e.g. a stub refresh that slipped through)

        self.access_token = access
        if data.get("refresh_token"):
            self.refresh_token = data["refresh_token"]
        self._persist()
        logger.info(
            "[ai-buddy] captured real token(s) into the proxy store (access len=%s, expires_in=%s)",
            len(access),
            data.get("expires_in"),
        )

        # Never let the real token reach the agent, even during seeding.
        flow.response = _stub_token_response()


addons = [ClaudeTokenBroker()]
