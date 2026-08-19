import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.modules.setdefault("mitmproxy", types.SimpleNamespace(http=types.SimpleNamespace()))
sys.path.insert(0, str(Path(__file__).parents[1]))

import github_copilot_auth


class Message:
    def __init__(self, body=None, headers=None):
        self.headers = headers or {}
        self.text = "" if body is None else json.dumps(body)

    @property
    def content(self):
        return self.text.encode()

    def get_text(self):
        return self.text


class Request(Message):
    def __init__(self, host, path, headers=None):
        super().__init__(headers=headers)
        self.pretty_host = host
        self.path = path


class Flow:
    def __init__(self, request, response=None):
        self.request = request
        self.response = response


class GitHubCopilotAuthInterceptorTest(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.token_store = Path(self.temporary_directory.name) / "token.json"
        self.store_patch = patch.object(
            github_copilot_auth,
            "TOKEN_STORE",
            self.token_store,
        )
        self.store_patch.start()

    def tearDown(self):
        self.store_patch.stop()
        self.temporary_directory.cleanup()

    def test_captures_and_stubs_successful_login(self):
        interceptor = github_copilot_auth.GitHubCopilotAuthInterceptor()
        flow = Flow(
            Request("github.com", "/login/oauth/access_token"),
            Message({"access_token": "real-token", "token_type": "bearer"}),
        )

        interceptor.response(flow)

        self.assertEqual(
            json.loads(flow.response.text)["access_token"],
            github_copilot_auth.STUB_ACCESS_TOKEN,
        )
        self.assertEqual(
            json.loads(self.token_store.read_text()),
            {"access_token": "real-token"},
        )
        self.assertEqual(self.token_store.stat().st_mode & 0o777, 0o600)

    def test_ignores_device_flow_polling_error(self):
        interceptor = github_copilot_auth.GitHubCopilotAuthInterceptor()
        flow = Flow(
            Request("github.com", "/login/oauth/access_token"),
            Message({"error": "authorization_pending"}),
        )

        interceptor.response(flow)

        self.assertEqual(
            json.loads(flow.response.text),
            {"error": "authorization_pending"},
        )
        self.assertFalse(self.token_store.exists())

    def test_replaces_stub_for_copilot_api(self):
        self.token_store.write_text(json.dumps({"access_token": "real-token"}))
        interceptor = github_copilot_auth.GitHubCopilotAuthInterceptor()
        interceptor.load(None)
        request = Request(
            "api.githubcopilot.com",
            "/chat/completions",
            {"authorization": f"Bearer {github_copilot_auth.STUB_ACCESS_TOKEN}"},
        )

        interceptor.request(Flow(request))

        self.assertEqual(request.headers["authorization"], "Bearer real-token")

    def test_does_not_replace_stub_for_other_hosts(self):
        self.token_store.write_text(json.dumps({"access_token": "real-token"}))
        interceptor = github_copilot_auth.GitHubCopilotAuthInterceptor()
        interceptor.load(None)
        authorization = f"Bearer {github_copilot_auth.STUB_ACCESS_TOKEN}"
        request = Request("api.github.com", "/user", {"authorization": authorization})

        interceptor.request(Flow(request))

        self.assertEqual(request.headers["authorization"], authorization)


if __name__ == "__main__":
    unittest.main()
