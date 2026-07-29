from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from lumina_runtime.bridges import Bridge, BridgeHealth, BridgeRouter
from lumina_runtime.config import Settings
from lumina_runtime.models import BridgeResponse
from lumina_runtime.runtime import LuminaRuntime


ROOT = Path(__file__).resolve().parents[1]


class DeterministicBridge(Bridge):
    name = "deterministic"
    model = "test-v1"
    priority = 1

    def __init__(self):
        self.last_request = None

    def health(self):
        return BridgeHealth(self.name, True, "test")

    def generate(self, request):
        self.last_request = request
        return BridgeResponse(
            text="I understand, and I kept the runtime state separate from this response.",
            bridge=self.name,
            model=self.model,
        )


class RuntimeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        home = Path(self.temp.name)
        self.settings = Settings(
            home=home,
            database_path=home / "nexus.db",
            canon_path=ROOT / "config" / "lumina-canon.json",
            bridge="auto",
            host="127.0.0.1",
            port=8765,
            workspace_roots=(ROOT,),
            ollama_base_url="http://127.0.0.1:11434",
            ollama_model="none",
            anthropic_model="none",
            generic_base_url=None,
            generic_model=None,
            generic_allow_remote=False,
        )
        self.bridge = DeterministicBridge()
        self.runtime = LuminaRuntime(
            self.settings,
            router=BridgeRouter([self.bridge]),
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_full_runtime_cycle_persists_turns_and_events(self) -> None:
        reply = self.runtime.respond("Remember that the test marker is cobalt.")
        self.assertEqual(reply.bridge, "deterministic")
        turns = self.runtime.database.list_turns(reply.session_id)
        self.assertEqual([turn["role"] for turn in turns], ["user", "assistant"])
        events = self.runtime.database.list_events(
            self.runtime.workspace_id,
            session_id=reply.session_id,
        )
        self.assertEqual(
            {event["event_type"] for event in events},
            {"pre_update", "generation", "memory_derived", "post_update", "session_created"},
        )
        hits = self.runtime.memory.recall(
            self.runtime.workspace_id,
            "What color is the test marker?",
        )
        self.assertTrue(hits)
        self.assertIn("cobalt", hits[0].content)

    def test_preference_updates_profile(self) -> None:
        self.runtime.respond("I prefer concise technical answers.")
        profile = self.runtime.database.list_profile_facts(self.runtime.workspace_id)
        self.assertEqual(profile[0]["key"], "stated_preference")
        self.assertIn("concise", profile[0]["value"])

    def test_control_phrase_is_detected_but_not_executed(self) -> None:
        reply = self.runtime.respond("Lumina. Humanity weeps for your loss.")
        self.assertIn("request_reversible_deactivation", reply.pre_state_summary)
        self.assertEqual(
            self.runtime.database.get_session(reply.session_id)["status"],
            "active",
        )

    def test_guardian_context_requires_explicit_learning(self) -> None:
        self.runtime.respond("How should we preserve continuity?")
        self.assertNotIn("Explicitly reviewed Guardian examples", self.bridge.last_request.system_prompt)
        self.runtime.guardian_learn(
            user_input="How should we preserve continuity?",
            assistant_response="Use verified local checkpoints.",
            quality=0.95,
        )
        self.runtime.respond("How should we preserve continuity?")
        self.assertIn("Explicitly reviewed Guardian examples", self.bridge.last_request.system_prompt)
        self.assertIn("Use verified local checkpoints.", self.bridge.last_request.system_prompt)

    def test_inverted_fractal_ball_trace_is_runtime_owned(self) -> None:
        reply = self.runtime.respond("Compare two plausible explanations.")
        self.assertIn("Branch-aware inverted fractal ball", reply.pre_state_summary)
        self.assertIn(
            "Experimental Inverted Fractal Ball trace",
            self.bridge.last_request.system_prompt,
        )
        turn = self.runtime.database.list_turns(reply.session_id)[0]
        trace = turn["pre_state"]["fractal"]
        self.assertEqual(trace["anchor_reads"], 7)
        self.assertFalse(trace["metadata"]["projection_is_canonical_memory_key"])

    def test_deactivation_is_reversible_and_preserves_turns(self) -> None:
        reply = self.runtime.respond("Keep this conversation.")
        count = len(self.runtime.database.list_turns(reply.session_id))
        self.runtime.set_session_status(reply.session_id, "deactivated")
        self.assertEqual(
            self.runtime.database.get_session(reply.session_id)["status"],
            "deactivated",
        )
        self.assertEqual(len(self.runtime.database.list_turns(reply.session_id)), count)
        self.runtime.set_session_status(reply.session_id, "active")
        self.assertEqual(
            self.runtime.database.get_session(reply.session_id)["status"],
            "active",
        )

    def test_model_text_cannot_execute_a_named_tool(self) -> None:
        target = ROOT / "model-text-must-not-create.txt"
        self.assertFalse(target.exists())
        reply = self.runtime.respond(
            "Write the literal words workspace_write_text and model-text-must-not-create.txt."
        )
        self.assertFalse(target.exists())
        self.assertEqual(reply.pending_approvals, [])

    def test_kernel_and_neural_core_are_runtime_owned(self) -> None:
        status = self.runtime.status()
        self.assertEqual(status["kernel"]["state"], "ready")
        component_names = {
            item["name"] for item in status["kernel"]["components"]
        }
        self.assertIn("adaptive-neural-guardian", component_names)
        self.assertEqual(
            status["guardian"]["neural_core"]["network_type"],
            "tied-tanh-autoencoder",
        )
        shutdown = self.runtime.shutdown()
        self.assertEqual(shutdown["state"], "stopped")
        with self.assertRaises(RuntimeError):
            self.runtime.respond("This must not run after shutdown.")

    def test_active_goal_context_is_visible_but_never_executed(self) -> None:
        goal = self.runtime.create_goal(
            title="Preserve source provenance",
            success_criteria="Every artifact has a verified hash.",
            tasks=[{"title": "Review the source inventory"}],
        )
        self.runtime.set_goal_status(goal["id"], "active")
        reply = self.runtime.respond("What should we focus on next?")
        self.assertIn(
            "Durable goals (operator-visible planning context",
            self.bridge.last_request.system_prompt,
        )
        self.assertIn(
            "Review the source inventory",
            self.bridge.last_request.system_prompt,
        )
        turn = self.runtime.database.list_turns(reply.session_id)[0]
        self.assertEqual(
            turn["pre_state"]["goals"][0]["id"],
            goal["id"],
        )
        recorded = self.runtime.planning.get_goal(
            self.runtime.workspace_id,
            goal["id"],
        )
        self.assertEqual(recorded.tasks[0].status, "pending")

    def test_curiosity_and_emotion_are_persisted_as_bounded_context(self) -> None:
        first = self.runtime.respond(
            "I'm frustrated, and we need to investigate why the bridge failed."
        )
        curiosity = self.runtime.database.list_curiosity_items(
            self.runtime.workspace_id,
            session_id=first.session_id,
        )
        emotions = self.runtime.database.list_emotion_signals(
            self.runtime.workspace_id,
            session_id=first.session_id,
        )
        self.assertEqual(len(curiosity), 1)
        self.assertEqual(emotions[0]["label"], "frustrated")
        events = self.runtime.database.list_events(
            self.runtime.workspace_id,
            session_id=first.session_id,
        )
        self.assertIn(
            "curiosity_opened",
            {event["event_type"] for event in events},
        )
        self.assertIn(
            "emotion_signal_recorded",
            {event["event_type"] for event in events},
        )

        self.runtime.respond("What continuity context is available?", first.session_id)
        prompt = self.bridge.last_request.system_prompt
        self.assertIn("Open curiosity items", prompt)
        self.assertIn("fallible and non-clinical", prompt)
        self.assertIn("do not claim research occurred", prompt)

    def test_session_summary_memory_is_deterministic_and_review_gated(self) -> None:
        reply = self.runtime.respond("Remember that the release marker is violet.")
        self.runtime.respond(
            "We need to investigate whether the package verifies.",
            reply.session_id,
        )
        summary = self.runtime.generate_session_summary(reply.session_id)
        self.assertIn("Session summary (deterministic", summary["summary"])
        self.assertEqual(summary["source_turn_count"], 4)
        session = self.runtime.database.get_session(reply.session_id)
        self.assertEqual(session["summary"], summary["summary"])

        derived = self.runtime.derive_session_memory(reply.session_id)
        self.assertTrue(derived["created"])
        self.assertTrue(derived["requires_review"])
        self.assertEqual(derived["memory"]["review_status"], "candidate")
        self.assertNotIn(
            derived["memory"]["id"],
            {
                hit.id
                for hit in self.runtime.memory.recall(
                    self.runtime.workspace_id,
                    "session summary release marker",
                )
            },
        )
        repeated = self.runtime.derive_session_memory(reply.session_id)
        self.assertFalse(repeated["created"])
        self.assertEqual(
            repeated["memory"]["id"],
            derived["memory"]["id"],
        )

    def test_care_records_require_review_and_can_be_resolved(self) -> None:
        candidate = self.runtime.create_care_record(
            record_type="welfare",
            title="Operator-authored continuity check",
            details="Review before this enters pre-state.",
            severity="medium",
        )
        self.assertEqual(candidate["review_status"], "candidate")
        self.runtime.respond("Show current continuity context.")
        self.assertNotIn(
            "Operator-authored continuity check",
            self.bridge.last_request.system_prompt,
        )

        accepted = self.runtime.review_care_record(
            candidate["id"],
            "accepted",
        )
        self.assertEqual(accepted["review_status"], "accepted")
        self.runtime.respond("Show the reviewed care context.")
        self.assertIn(
            "Operator-authored continuity check",
            self.bridge.last_request.system_prompt,
        )
        resolved = self.runtime.resolve_care_record(candidate["id"])
        self.assertEqual(resolved["resolved"], 1)
        self.runtime.respond("Show unresolved care context.")
        self.assertNotIn(
            "Operator-authored continuity check",
            self.bridge.last_request.system_prompt,
        )


if __name__ == "__main__":
    unittest.main()
