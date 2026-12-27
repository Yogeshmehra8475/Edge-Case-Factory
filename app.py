"""Local standard-library HTTP server for Edge Case Factory."""

from __future__ import annotations

import argparse
from http.client import IncompleteRead
import json
import os
from pathlib import Path
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.request import (
    HTTPRedirectHandler,
    Request,
    build_opener,
)

from edgecase_factory import (
    CaseValidationError,
    demo_cases,
    evaluate_suite,
    reference_order,
    validate_cases,
)


ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
MAX_REQUEST_BYTES = 40_000
MAX_AI_RESPONSE_BYTES = 500_000
AI_TIMEOUT_SECONDS = 90
AI_MAX_OUTPUT_TOKENS = 8192
AI_MIN_CASES = 5
AI_MAX_CASES = 12
AI_TIMEOUT_MESSAGE = (
    f"AI provider request timed out after {AI_TIMEOUT_SECONDS} seconds. "
    "Gemini free-tier responses may be slow; please try again."
)
GEMINI_ENDPOINT = (
    "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
)
SYSTEM_PROMPT = f"""You create concise, useful test scenarios for the provided coupon feature.
Return only a JSON object with one key, "cases", containing {AI_MIN_CASES} to {AI_MAX_CASES} items.
Each item must contain exactly these fields and no others:
- id: unique, non-empty string, at most 40 characters.
- title: non-empty string, at most 100 characters.
- journey: non-empty string, at most 400 characters.
- requirement_id: exactly one of R1, R2, R3, R4, R5.
- subtotal_cents: integer (not a string or boolean) from 0 to 10000000.
- coupon: string at most 40 characters; an empty string is allowed for a blank code.
Test only this described deterministic coupon model; do not write code or instructions.
R1: normalized SAVE10 gives 10% off at $50 or more.
R2: SAVE10 threshold boundary is $49.99 rejected and $50.00 accepted.
R3: discount is capped at $20; $250 reaches the cap.
R4: an unknown non-empty coupon is rejected.
R5: zero subtotal is safe.
Return plain JSON without markdown fences or additional top-level keys.
Suggestions are not measured results."""


class _NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, new_url):
        return None


def _ai_case_validation_error(error: CaseValidationError) -> str:
    safe_fields = tuple(
        field
        for field in error.fields
        if field
        in {
            "cases",
            "id",
            "title",
            "journey",
            "requirement_id",
            "subtotal_cents",
            "coupon",
        }
    )
    fields = ", ".join(f"`{field}`" for field in safe_fields)
    if error.category == "case_count":
        detail = f"`cases` must contain {AI_MIN_CASES} to {AI_MAX_CASES} items"
    elif error.category == "case_object":
        detail = "each item must be an object"
    elif error.category == "field_set":
        required = "`id`, `title`, `journey`, `requirement_id`, `subtotal_cents`, `coupon`"
        detail = f"each item must contain exactly {required}"
        if fields:
            detail += f"; missing {fields}"
    elif error.category == "text_type":
        detail = f"these fields must be strings: {fields}"
    elif error.category == "text_empty":
        detail = f"these fields must not be empty: {fields}"
    elif error.category == "text_length":
        detail = f"these text fields exceed their length limits: {fields}"
    elif error.category == "duplicate_id":
        detail = "`id` values must be unique"
    elif error.category == "requirement_id":
        detail = "`requirement_id` must be one of R1, R2, R3, R4, R5"
    elif error.category == "subtotal_cents":
        detail = "`subtotal_cents` must be an integer from 0 to 10000000"
    elif error.category == "coupon_length":
        detail = "`coupon` must be at most 40 characters"
    else:
        detail = "case data failed strict validation"
    return (
        f"AI provider schema mismatch: {detail}. "
        "Check the generated JSON against these constraints and retry."
    )


def _ai_cases(spec: str) -> list[dict]:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "AI generation is not configured. Set GEMINI_API_KEY on the server, "
            "then restart it."
        )
    payload = {
        "model": os.environ.get("GEMINI_MODEL", "gemini-helium"),
        "temperature": 0.2,
        "max_tokens": AI_MAX_OUTPUT_TOKENS,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": "Feature specification:\n" + spec},
        ],
    }
    request = Request(
        GEMINI_ENDPOINT,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": "Bearer " + api_key,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        opener = build_opener(_NoRedirectHandler())
        with opener.open(request, timeout=AI_TIMEOUT_SECONDS) as response:
            response_body = response.read(MAX_AI_RESPONSE_BYTES + 1)
    except HTTPError as exc:
        status = exc.code
        exc.close()
        if status == 429:
            raise RuntimeError(
                "AI provider returned HTTP 429. Check Gemini quota and retry later."
            ) from None
        if status in (401, 403):
            raise RuntimeError(
                f"AI provider returned HTTP {status}. Check server-side "
                "authentication and model access."
            ) from None
        if status == 400:
            raise RuntimeError(
                "AI provider returned HTTP 400. Check the configured model and "
                "its support for chat-completion JSON mode."
            ) from None
        raise RuntimeError(f"AI provider returned HTTP {status}.") from None
    except IncompleteRead:
        raise RuntimeError(
            "AI provider response was cut off in transit. Retry the request; "
            "the incomplete response was discarded."
        ) from None
    except (TimeoutError, socket.timeout):
        raise TimeoutError(AI_TIMEOUT_MESSAGE) from None
    except URLError as exc:
        reason = "connection failed"
        if isinstance(exc.reason, (TimeoutError, socket.timeout)):
            raise TimeoutError(AI_TIMEOUT_MESSAGE) from None
        raise RuntimeError(f"AI provider {reason}. Check its URL and network access.") from None
    if len(response_body) > MAX_AI_RESPONSE_BYTES:
        raise RuntimeError(
            f"AI provider response exceeded the {MAX_AI_RESPONSE_BYTES}-byte limit. "
            "Retry with a shorter feature specification."
        )
    try:
        envelope = json.loads(response_body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise RuntimeError(
            "AI provider response was not valid JSON. Check that the configured "
            "model supports this endpoint and retry."
        ) from None
    if not isinstance(envelope, dict):
        raise RuntimeError(
            "AI provider response did not contain a chat-completion object. "
            "Check the configured model and endpoint."
        )
    choices = envelope.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise RuntimeError(
            "AI provider response did not contain a chat-completion choice. "
            "Check the configured model and endpoint."
        )
    choice = choices[0]
    finish_reason = choice.get("finish_reason")
    if isinstance(finish_reason, str) and finish_reason.lower() in {
        "length",
        "max_tokens",
    }:
        raise RuntimeError(
            f"AI provider stopped at its {AI_MAX_OUTPUT_TOKENS}-token output limit. "
            "Retry with a shorter feature specification."
        )
    message = choice.get("message")
    if not isinstance(message, dict):
        raise RuntimeError(
            "AI provider response did not contain an assistant message. "
            "Check model access and retry."
        )
    content = message.get("content")
    if isinstance(content, list):
        if not content or any(
            not isinstance(part, dict)
            or part.get("type") != "text"
            or not isinstance(part.get("text"), str)
            for part in content
        ):
            content = None
        else:
            content = "".join(part["text"] for part in content)
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError(
            "AI provider response contained no usable text. Confirm the model "
            "supports chat-completion JSON mode and retry."
        )
    try:
        generated = json.loads(content)
    except json.JSONDecodeError:
        raise RuntimeError(
            "AI provider returned malformed or incomplete JSON. Retry with a "
            "shorter feature specification."
        ) from None
    if not isinstance(generated, dict) or set(generated) != {"cases"}:
        raise RuntimeError(
            f"AI provider JSON must contain only 'cases' with {AI_MIN_CASES} to "
            f"{AI_MAX_CASES} valid items. Retry or simplify the specification."
        )
    try:
        cases = validate_cases(generated["cases"])
    except CaseValidationError as exc:
        raise RuntimeError(_ai_case_validation_error(exc)) from None
    if not AI_MIN_CASES <= len(cases) <= AI_MAX_CASES:
        raise RuntimeError(
            f"AI provider must return {AI_MIN_CASES} to {AI_MAX_CASES} valid "
            "test cases. Retry or simplify the specification."
        )
    return cases


def export_tests(cases: list[dict]) -> str:
    validated = validate_cases(cases)
    rows = []
    for case in validated:
        outcome = reference_order(case["subtotal_cents"], case["coupon"])
        rows.append(
            "    ("
            + json.dumps(case["title"], ensure_ascii=True)
            + f", {case['subtotal_cents']}, "
            + json.dumps(case["coupon"], ensure_ascii=True)
            + f", {outcome['discount_cents']}, {outcome['total_cents']}),"
        )
    return (
        '"""Generated test suggestions. Review before running; this file is never run by the app."""\n'
        "import unittest\n\n"
        "from edgecase_factory import evaluate_order\n\n"
        "CASES = [\n"
        + "\n".join(rows)
        + "\n]\n\n"
        "class GeneratedCouponCases(unittest.TestCase):\n"
        "    def test_reference_model_outputs(self):\n"
        "        for title, subtotal, coupon, expected_discount, expected_total in CASES:\n"
        "            with self.subTest(title=title):\n"
        "                result = evaluate_order(subtotal, coupon)\n"
        "                self.assertEqual(result['discount_cents'], expected_discount)\n"
        "                self.assertEqual(result['total_cents'], expected_total)\n\n"
        "if __name__ == '__main__':\n"
        "    unittest.main()\n"
    )


class Handler(BaseHTTPRequestHandler):
    server_version = "EdgeCaseFactory/1.0"

    def log_message(self, format: str, *args) -> None:
        print("%s - %s" % (self.address_string(), format % args))

    def _json(self, status: int, value: dict) -> None:
        body = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        length = self.headers.get("Content-Length", "")
        if not length.isdigit() or int(length) > MAX_REQUEST_BYTES:
            raise ValueError("Request body is missing or exceeds 40000 bytes.")
        raw = self.rfile.read(int(length))
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise ValueError("Request body must be a JSON object.")
        return value

    def do_GET(self) -> None:
        if self.path == "/api/status":
            self._json(
                200,
                {
                    "ai_configured": bool(
                        os.environ.get("GEMINI_API_KEY", "").strip()
                    ),
                    "model": os.environ.get("GEMINI_MODEL", "gemini-helium"),
                },
            )
            return
        if self.path == "/README.md":
            requested = ROOT / "README.md"
            content_type = "text/markdown; charset=utf-8"
        else:
            relative = "index.html" if self.path == "/" else self.path.lstrip("/")
            requested = (STATIC / relative).resolve()
            try:
                requested.relative_to(STATIC.resolve())
            except ValueError:
                self.send_error(404)
                return
            content_type = {
                ".html": "text/html; charset=utf-8",
                ".css": "text/css; charset=utf-8",
                ".js": "text/javascript; charset=utf-8",
            }.get(requested.suffix, "application/octet-stream")
        if not requested.is_file():
            self.send_error(404)
            return
        body = requested.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        try:
            body = self._read_json()
            if self.path == "/api/generate":
                spec = body.get("spec")
                if not isinstance(spec, str) or not spec.strip() or len(spec) > 12000:
                    raise ValueError("Feature specification must be 1–12000 characters.")
                mode = body.get("mode")
                if mode == "demo":
                    self._json(
                        200,
                        {"source": "offline_demo", "cases": validate_cases(demo_cases())},
                    )
                elif mode == "ai":
                    cases = _ai_cases(spec.strip())
                    self._json(200, {"source": "ai_suggested", "cases": cases})
                else:
                    raise ValueError("mode must be 'demo' or 'ai'.")
                return
            if self.path == "/api/evaluate":
                result = evaluate_suite(body.get("cases"))
                self._json(200, result)
                return
            if self.path == "/api/export":
                code = export_tests(body.get("cases"))
                self._json(200, {"filename": "test_edge_cases.py", "code": code})
                return
            self.send_error(404)
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._json(400, {"error": "Request body must be valid JSON."})
        except ValueError as exc:
            self._json(400, {"error": str(exc)})
        except TimeoutError as exc:
            self._json(504, {"error": str(exc)})
        except RuntimeError as exc:
            status = 503 if "not configured" in str(exc) else 502
            self._json(status, {"error": str(exc)})
        except (BrokenPipeError, ConnectionResetError):
            return


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Edge Case Factory locally.")
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="HTTP port (overrides EDGECASE_PORT; default 8000).",
    )
    args = parser.parse_args()
    host = os.environ.get("EDGECASE_HOST", "127.0.0.1")
    port = (
        args.port
        if args.port is not None
        else int(os.environ.get("EDGECASE_PORT", "8000"))
    )
    if not 0 <= port <= 65535:
        parser.error("--port must be between 0 and 65535.")
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"Edge Case Factory running at http://{host}:{port}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Edge Case Factory.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
