import io
import json
import socket
import sys
import threading
import unittest
from http.client import IncompleteRead
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from unittest.mock import MagicMock, Mock, patch

from app import (
    AI_MAX_OUTPUT_TOKENS,
    GEMINI_ENDPOINT,
    MAX_AI_RESPONSE_BYTES,
    Handler,
    _NoRedirectHandler,
    main,
)
from edgecase_factory import demo_cases


class HttpAppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def post(self, path, value):
        request = Request(
            self.base_url + path,
            data=json.dumps(value).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            response = urlopen(request, timeout=3)
        except HTTPError as error:
            response = error
        with response:
            return response.code, json.loads(response.read())

    def post_mocked_gemini_content(self, content):
        response_body = json.dumps(
            {"choices": [{"message": {"content": content}}]}
        ).encode("utf-8")
        opener = Mock()
        opener.open.return_value = io.BytesIO(response_body)
        with patch("app.os.environ", {"GEMINI_API_KEY": "mock-key"}), patch(
            "app.build_opener", return_value=opener
        ):
            return self.post(
                "/api/generate",
                {"mode": "ai", "spec": "Coupon specification"},
            )

    def test_homepage_and_status_are_served_without_exposing_credentials(self):
        with urlopen(self.base_url + "/", timeout=3) as response:
            page = response.read().decode("utf-8")
        self.assertIn("Edge Case Factory", page)
        with patch("app.os.environ", {"GEMINI_API_KEY": "test-key-not-returned"}):
            status, body = self.post("/api/generate", {"mode": "bad", "spec": "x"})
            self.assertEqual(status, 400)
            with urlopen(self.base_url + "/api/status", timeout=3) as response:
                status_body = json.loads(response.read())
        self.assertTrue(status_body["ai_configured"])
        self.assertEqual(status_body["model"], "gemini-helium")
        self.assertNotIn("test-key-not-returned", json.dumps(status_body))

    def test_offline_generation_evaluation_and_export_endpoints(self):
        status, generated = self.post(
            "/api/generate", {"mode": "demo", "spec": "The example coupon rules."}
        )
        self.assertEqual(status, 200)
        self.assertEqual(generated["source"], "offline_demo")
        self.assertEqual(len(generated["cases"]), 8)

        status, evaluated = self.post("/api/evaluate", {"cases": generated["cases"]})
        self.assertEqual(status, 200)
        self.assertEqual(evaluated["coverage_percent"], 100)
        self.assertEqual(evaluated["mutant_score_percent"], 100)

        status, exported = self.post("/api/export", {"cases": generated["cases"]})
        self.assertEqual(status, 200)
        self.assertTrue(exported["code"].startswith('"""Generated test suggestions.'))

    def test_ai_request_without_server_key_returns_explicit_error(self):
        with patch("app.os.environ", {}):
            status, result = self.post(
                "/api/generate", {"mode": "ai", "spec": "Coupon spec"}
            )
        self.assertEqual(status, 503)
        self.assertIn("not configured", result["error"])

    def test_gemini_uses_fixed_endpoint_configured_model_and_server_auth(self):
        key = "test-gemini-key-do-not-leak"
        content = json.dumps({"cases": demo_cases()})
        response_body = json.dumps(
            {"choices": [{"message": {"content": content}}]}
        ).encode("utf-8")
        opener = Mock()
        opener.open.return_value = io.BytesIO(response_body)
        with patch(
            "app.os.environ",
            {"GEMINI_API_KEY": key, "GEMINI_MODEL": "gemini-test-model"},
        ), patch("app.build_opener", return_value=opener):
            status, result = self.post(
                "/api/generate", {"mode": "ai", "spec": "Coupon specification"}
            )

        self.assertEqual(status, 200)
        self.assertEqual(result["source"], "ai_suggested")
        self.assertEqual(len(result["cases"]), len(demo_cases()))
        request = opener.open.call_args.args[0]
        self.assertEqual(request.full_url, GEMINI_ENDPOINT)
        self.assertEqual(
            request.get_header("Authorization"), f"Bearer {key}"
        )
        payload = json.loads(request.data)
        self.assertEqual(payload["model"], "gemini-test-model")
        self.assertEqual(payload["max_tokens"], AI_MAX_OUTPUT_TOKENS)
        self.assertEqual(payload["response_format"], {"type": "json_object"})
        self.assertEqual(opener.open.call_args.kwargs["timeout"], 90)
        prompt = payload["messages"][0]["content"]
        self.assertIn("unique, non-empty string, at most 40 characters", prompt)
        self.assertIn("coupon: string at most 40 characters", prompt)
        self.assertIn("empty string is allowed for a blank code", prompt)
        self.assertNotIn(key, json.dumps(result))

    def test_gemini_provider_error_does_not_echo_authorization_secret(self):
        key = "sensitive-mock-key"
        opener = Mock()
        opener.open.side_effect = HTTPError(
            GEMINI_ENDPOINT,
            401,
            f"provider detail {key}",
            {},
            io.BytesIO(b"private provider response"),
        )
        with patch("app.os.environ", {"GEMINI_API_KEY": key}), patch(
            "app.build_opener", return_value=opener
        ):
            status, result = self.post(
                "/api/generate", {"mode": "ai", "spec": "Coupon specification"}
            )
        self.assertEqual(status, 502)
        self.assertEqual(
            result["error"],
            "AI provider returned HTTP 401. Check server-side authentication and model access.",
        )
        self.assertNotIn(key, json.dumps(result))

    def test_gemini_timeout_is_reported_without_fallback(self):
        for timeout_error in (socket.timeout(), URLError(socket.timeout())):
            with self.subTest(timeout_error=type(timeout_error).__name__):
                opener = Mock()
                opener.open.side_effect = timeout_error
                with patch("app.os.environ", {"GEMINI_API_KEY": "mock-key"}), patch(
                    "app.build_opener", return_value=opener
                ):
                    status, result = self.post(
                        "/api/generate",
                        {"mode": "ai", "spec": "Coupon specification"},
                    )
                self.assertEqual(status, 504)
                self.assertEqual(
                    result["error"],
                    "AI provider request timed out after 90 seconds. "
                    "Gemini free-tier responses may be slow; please try again.",
                )

    def test_gemini_rejects_malformed_provider_json_with_actionable_error(self):
        opener = Mock()
        opener.open.return_value = io.BytesIO(b'{"choices":')
        with patch("app.os.environ", {"GEMINI_API_KEY": "mock-key"}), patch(
            "app.build_opener", return_value=opener
        ):
            status, result = self.post(
                "/api/generate", {"mode": "ai", "spec": "Coupon specification"}
            )
        self.assertEqual(status, 502)
        self.assertIn("response was not valid JSON", result["error"])
        self.assertIn("configured model", result["error"])
        self.assertNotIn("choices", result["error"])

    def test_gemini_rejects_malformed_assistant_json_with_retry_guidance(self):
        response_body = json.dumps(
            {"choices": [{"message": {"content": '{"cases": ['}}]}
        ).encode("utf-8")
        opener = Mock()
        opener.open.return_value = io.BytesIO(response_body)
        with patch("app.os.environ", {"GEMINI_API_KEY": "mock-key"}), patch(
            "app.build_opener", return_value=opener
        ):
            status, result = self.post(
                "/api/generate", {"mode": "ai", "spec": "Coupon specification"}
            )
        self.assertEqual(status, 502)
        self.assertIn("malformed or incomplete JSON", result["error"])
        self.assertIn("shorter feature specification", result["error"])
        self.assertNotIn('{"cases"', result["error"])

    def test_gemini_reports_model_output_truncation_without_echoing_content(self):
        response_body = json.dumps(
            {
                "choices": [
                    {
                        "finish_reason": "length",
                        "message": {"content": '{"cases": ['},
                    }
                ]
            }
        ).encode("utf-8")
        opener = Mock()
        opener.open.return_value = io.BytesIO(response_body)
        with patch("app.os.environ", {"GEMINI_API_KEY": "mock-key"}), patch(
            "app.build_opener", return_value=opener
        ):
            status, result = self.post(
                "/api/generate", {"mode": "ai", "spec": "Coupon specification"}
            )
        self.assertEqual(status, 502)
        self.assertIn(f"{AI_MAX_OUTPUT_TOKENS}-token output limit", result["error"])
        self.assertIn("shorter feature specification", result["error"])
        self.assertNotIn('{"cases"', result["error"])

    def test_gemini_reports_truncated_http_response_without_echoing_partial_body(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.side_effect = IncompleteRead(b'{"choices":')
        opener = Mock()
        opener.open.return_value = response
        with patch("app.os.environ", {"GEMINI_API_KEY": "mock-key"}), patch(
            "app.build_opener", return_value=opener
        ):
            status, result = self.post(
                "/api/generate", {"mode": "ai", "spec": "Coupon specification"}
            )
        self.assertEqual(status, 502)
        self.assertIn("cut off in transit", result["error"])
        self.assertNotIn("choices", result["error"])

    def test_gemini_accepts_split_text_content_parts(self):
        content = json.dumps({"cases": demo_cases()})
        midpoint = len(content) // 2
        response_body = json.dumps(
            {
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "content": [
                                {"type": "text", "text": content[:midpoint]},
                                {"type": "text", "text": content[midpoint:]},
                            ]
                        },
                    }
                ]
            }
        ).encode("utf-8")
        opener = Mock()
        opener.open.return_value = io.BytesIO(response_body)
        with patch("app.os.environ", {"GEMINI_API_KEY": "mock-key"}), patch(
            "app.build_opener", return_value=opener
        ):
            status, result = self.post(
                "/api/generate", {"mode": "ai", "spec": "Coupon specification"}
            )
        self.assertEqual(status, 200)
        self.assertEqual(result["source"], "ai_suggested")
        self.assertEqual(len(result["cases"]), len(demo_cases()))

    def test_gemini_enforces_provider_response_byte_limit(self):
        opener = Mock()
        opener.open.return_value = io.BytesIO(b"x" * (MAX_AI_RESPONSE_BYTES + 1))
        with patch("app.os.environ", {"GEMINI_API_KEY": "mock-key"}), patch(
            "app.build_opener", return_value=opener
        ):
            status, result = self.post(
                "/api/generate", {"mode": "ai", "spec": "Coupon specification"}
            )
        self.assertEqual(status, 502)
        self.assertIn(f"{MAX_AI_RESPONSE_BYTES}-byte limit", result["error"])

    def test_gemini_rejects_schema_mismatch_without_fallback(self):
        response_body = json.dumps(
            {"choices": [{"message": {"content": '{"cases": [], "extra": true}'}}]}
        ).encode("utf-8")
        opener = Mock()
        opener.open.return_value = io.BytesIO(response_body)
        with patch("app.os.environ", {"GEMINI_API_KEY": "mock-key"}), patch(
            "app.build_opener", return_value=opener
        ):
            status, result = self.post(
                "/api/generate", {"mode": "ai", "spec": "Coupon specification"}
            )
        self.assertEqual(status, 502)
        self.assertIn("must contain only 'cases'", result["error"])

    def test_gemini_accepts_blank_coupon_for_the_documented_blank_code_case(self):
        cases = demo_cases()
        cases[0]["coupon"] = ""
        status, result = self.post_mocked_gemini_content(
            json.dumps({"cases": cases})
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["cases"][0]["coupon"], "")

    def test_gemini_schema_diagnostics_name_fields_without_echoing_values(self):
        sentinel = "PRIVATE-TEST-VALUE-NOT-TO-ECHO"
        cases = demo_cases()
        cases[0]["subtotal_cents"] = sentinel
        status, result = self.post_mocked_gemini_content(
            json.dumps({"cases": cases})
        )
        self.assertEqual(status, 502)
        self.assertIn("`subtotal_cents`", result["error"])
        self.assertIn("must be an integer", result["error"])
        self.assertNotIn(sentinel, result["error"])
        self.assertLessEqual(len(result["error"]), 300)

        cases = demo_cases()
        cases[0].pop("coupon")
        cases[0]["private_extra"] = sentinel
        status, result = self.post_mocked_gemini_content(
            json.dumps({"cases": cases})
        )
        self.assertEqual(status, 502)
        self.assertIn("missing `coupon`", result["error"])
        self.assertIn("exactly", result["error"])
        self.assertNotIn("private_extra", result["error"])
        self.assertNotIn(sentinel, result["error"])
        self.assertLessEqual(len(result["error"]), 300)

    def test_gemini_requires_five_to_twelve_cases(self):
        response_body = json.dumps(
            {"choices": [{"message": {"content": json.dumps({"cases": demo_cases()[:4]})}}]}
        ).encode("utf-8")
        opener = Mock()
        opener.open.return_value = io.BytesIO(response_body)
        with patch("app.os.environ", {"GEMINI_API_KEY": "mock-key"}), patch(
            "app.build_opener", return_value=opener
        ):
            status, result = self.post(
                "/api/generate", {"mode": "ai", "spec": "Coupon specification"}
            )
        self.assertEqual(status, 502)
        self.assertIn("5 to 12 valid test cases", result["error"])

    def test_offline_demo_never_contacts_gemini(self):
        with patch("app.build_opener") as build_opener:
            status, result = self.post(
                "/api/generate", {"mode": "demo", "spec": "Coupon specification"}
            )
        self.assertEqual(status, 200)
        self.assertEqual(result["source"], "offline_demo")
        build_opener.assert_not_called()

    def test_provider_redirects_are_disabled(self):
        handler = _NoRedirectHandler()
        self.assertIsNone(
            handler.redirect_request(
                Request(GEMINI_ENDPOINT),
                io.BytesIO(),
                302,
                "Found",
                {},
                "https://attacker.example/collect",
            )
        )

    def test_main_accepts_explicit_port_override(self):
        server = Mock()
        with patch("sys.argv", ["app.py", "--port", "8001"]), \
                patch("app.os.environ", {}), \
                patch("app.ThreadingHTTPServer", return_value=server) as server_factory, \
                patch("builtins.print"):
            main()
        server_factory.assert_called_once_with(("127.0.0.1", 8001), Handler)
        server.serve_forever.assert_called_once_with()
        server.server_close.assert_called_once_with()

    def test_malformed_cases_are_rejected(self):
        status, result = self.post("/api/evaluate", {"cases": [{"code": "run me"}]})
        self.assertEqual(status, 400)
        self.assertIn("required fields", result["error"])


if __name__ == "__main__":
    unittest.main()
