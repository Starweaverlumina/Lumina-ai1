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

    def test_consequential_actions_are_blocked_when_kernel_is_not_operational(
        self,
    ) -> None:
        self.runtime.shutdown()
        with self.assertRaises(RuntimeError):
            self.runtime.guardian_learn(
                user_input="How should we preserve continuity?",
                assistant_response="Use verified local checkpoints.",
                quality=0.95,
            )
        with self.assertRaises(RuntimeError):
            self.runtime.set_session_status("nonexistent-session", "deactivated")
        with self.assertRaises(RuntimeError):
            self.runtime.approve_proposal(
                "nonexistent-proposal", request_hash="deadbeef"
            )
        with self.assertRaises(RuntimeError):
            self.runtime.apply_proposal(
                "nonexistent-proposal", request_hash="deadbeef"
            )
        # Denying a proposal only reduces risk, so it stays available even
        # when the kernel is not operational: it still reaches the approvals
        # layer and fails with KeyError (unknown proposal), not the kernel's
        # RuntimeError, proving it was never gated in the first place.
        with self.assertRaises(KeyError):
            self.runtime.deny_proposal("nonexistent-proposal")


if __name__ == "__main__":
    unittest.main()
