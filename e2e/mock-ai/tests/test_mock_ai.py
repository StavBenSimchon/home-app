import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mock_ai import ANALYSIS, COACH_REPLY, REFINEMENT_REPLY, MockAIHandler  # noqa: E402


class MockAIHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), MockAIHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def completion(self, system, user):
        request = urllib.request.Request(
            self.base_url + "/chat/completions",
            data=json.dumps(
                {
                    "model": "e2e-model",
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            self.assertEqual(response.status, 200)
            envelope = json.load(response)
        content = envelope["choices"][0]["message"]["content"]
        self.assertIsInstance(content, str)
        return content

    def test_questions_contains_at_least_one_question(self):
        content = self.completion(
            "Given a user's goal, generate up to 8 short clarifying questions", "Goal"
        )
        questions = json.loads(content)["questions"]
        self.assertGreaterEqual(len(questions), 1)
        self.assertTrue(all(isinstance(question, str) for question in questions))

    def test_initial_and_finalized_plans_have_flexible_current_week_entry(self):
        for finalized, marker in (
            (False, "create a structured training plan"),
            (True, "refining an existing plan"),
        ):
            with self.subTest(finalized=finalized):
                user = "FINALIZE NOW" if finalized else "Goal: synthetic"
                payload = json.loads(self.completion(marker, user))
                self.assertIn("goal", payload)
                self.assertIn("plan", payload)
                entry = payload["plan"][0]
                self.assertEqual(entry["week_number"], 1)
                self.assertIsNone(entry["day_of_week"])
                self.assertEqual(payload["goal"]["duration_weeks"], 1)

    def test_coach_and_nonfinalizing_refinement_return_plain_messages(self):
        coach = self.completion("You are the user's personal AI fitness coach", "Hello")
        refinement = self.completion("You are refining an existing plan", "Make it shorter")
        self.assertEqual(coach, COACH_REPLY)
        self.assertEqual(refinement, REFINEMENT_REPLY)

    def test_training_analysis_has_assessment(self):
        content = self.completion(
            "You are an AI fitness coach analysing a user's actual training and body data",
            "{}",
        )
        payload = json.loads(content)
        self.assertEqual(payload, ANALYSIS)
        self.assertTrue(payload["assessment"])

    def test_large_prompt_is_accepted(self):
        content = self.completion(
            "Given a user's goal, generate up to 8 short clarifying questions "
            + ("x" * 1_100_000),
            "Goal",
        )
        self.assertGreaterEqual(len(json.loads(content)["questions"]), 1)

    def test_health_and_unknown_prompt(self):
        with urllib.request.urlopen(self.base_url + "/healthz", timeout=5) as response:
            self.assertEqual(json.load(response), {"status": "ok"})
        with self.assertRaises(urllib.error.HTTPError) as raised:
            self.completion("an unknown prompt", "hello")
        self.assertEqual(raised.exception.code, 400)


if __name__ == "__main__":
    unittest.main()
