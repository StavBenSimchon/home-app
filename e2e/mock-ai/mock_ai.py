#!/usr/bin/env python3
"""Deterministic OpenAI-compatible AI mock for home-app release-candidate E2E.

Standard library only. The response content is a string, as required by
backend/app/services/ai_service.py; structured payloads are JSON-encoded inside
that string.
"""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

# Real onboarding prompts can exceed 1 MB once JSON escaping is included.
MAX_REQUEST_BYTES = 5_000_000

QUESTIONS = {
    "questions": [
        "How many days per week can you train?",
    ]
}

COACH_REPLY = "E2E coach reply: keep the current plan."
REFINEMENT_REPLY = "E2E refinement reply: no changes yet."


def plan_payload(finalized: bool = False) -> dict[str, Any]:
    """Return a one-week plan with an entry visible in the current week."""
    suffix = "Finalized" if finalized else "Flexible"
    return {
        "goal": {
            "title": f"E2E {suffix} Goal",
            "description": "Synthetic release-candidate fitness goal",
            "metric_name": None,
            "current_value": None,
            "target_value": None,
            "unit": None,
            # The backend normalizes null to the Sunday of the current week.
            "start_date": None,
            "target_date": None,
            "duration_weeks": 1,
        },
        "replace_mode": "future_only",
        "plan": [
            {
                "week_number": 1,
                # Flexible entries are included in Today regardless of weekday.
                "day_of_week": None,
                "activity": f"E2E {suffix} Strength",
                "duration_minutes": 30,
                "notes": "Deterministic E2E plan",
                "frequency_hint": None,
                "exercises": [
                    {
                        "name": "E2E Bench Press",
                        "sets": 3,
                        "reps": 8,
                        "reps_max": 10,
                        "weight": 40,
                        "rir_target": 2,
                        "duration_seconds": None,
                        "notes": None,
                    }
                ],
            }
        ],
    }


ANALYSIS = {
    "severity": "good",
    "headline": "E2E AI training analysis",
    "assessment": "Deterministic AI assessment for the release-candidate smoke test.",
    "observations": ["One synthetic set was logged."],
    "recommendations": ["Keep the synthetic plan unchanged."],
    "exercise_notes": [],
}


def _json_content(payload: dict[str, Any]) -> str:
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)


def response_content(messages: Any) -> str:
    """Select a deterministic response using the backend's actual system prompts."""
    if not isinstance(messages, list) or not messages:
        raise ValueError("messages must be a non-empty array")

    system = ""
    user_messages: list[str] = []
    for message in messages:
        if not isinstance(message, dict) or not isinstance(message.get("content"), str):
            raise ValueError("each message must have string content")
        if message.get("role") == "system":
            system += message["content"]
        elif message.get("role") == "user":
            user_messages.append(message["content"])

    user_text = "\n".join(user_messages)
    if "generate up to 8 short clarifying questions" in system:
        return _json_content(QUESTIONS)
    if "create a structured training plan" in system:
        return _json_content(plan_payload())
    if "analysing a user's actual training and body data" in system:
        return _json_content(ANALYSIS)
    if "refining an existing plan" in system:
        if (
            "FINALIZE NOW" in user_text
            or "Finalize: return the COMPLETE updated plan JSON only." in user_text
        ):
            return _json_content(plan_payload(finalized=True))
        return REFINEMENT_REPLY
    if "personal AI fitness coach" in system:
        return COACH_REPLY
    raise ValueError("unrecognized AI system prompt")


class MockAIHandler(BaseHTTPRequestHandler):
    server_version = "HomeAppE2EAIMock/1.0"
    sys_version = ""

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        encoded = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        if self.path == "/healthz":
            self._send_json(200, {"status": "ok"})
        else:
            self._send_json(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        if self.path.partition("?")[0].rstrip("/") != "/chat/completions":
            self._send_json(404, {"error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_REQUEST_BYTES:
                raise ValueError("invalid or excessive Content-Length")
            request = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(request, dict):
                raise ValueError("request body must be an object")
            content = response_content(request.get("messages"))
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            self._send_json(400, {"error": str(exc)})
            return

        self._send_json(
            200,
            {
                "id": "chatcmpl-home-app-e2e",
                "object": "chat.completion",
                "created": 0,
                "model": str(request.get("model") or "e2e-model"),
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": content},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    def log_message(self, format: str, *args: Any) -> None:
        # Keep request logs useful without logging authorization headers or bodies.
        super().log_message(format, *args)


def main() -> None:
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8080"))
    server = ThreadingHTTPServer((host, port), MockAIHandler)
    server.daemon_threads = True
    print(f"Deterministic AI mock listening on {host}:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
