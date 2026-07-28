"""Canon-backed persona and safe interface-phrase behavior."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True, slots=True)
class ControlResolution:
    phrase_id: str
    action: str
    description: str
    requires_authentication: bool
    destructive: bool = False


class PersonaPolicy:
    REQUIRED_LAYERS = {
        "narrative",
        "persona",
        "software",
        "experiment",
        "metaphor",
        "interface",
    }

    _CONTROL_ACTIONS = {
        "phrase-emergency-return": ControlResolution(
            phrase_id="phrase-emergency-return",
            action="enter_safe_interaction_state",
            description="Stop the current workflow and return to a known-safe state.",
            requires_authentication=False,
        ),
        "phrase-maintenance-override": ControlResolution(
            phrase_id="phrase-maintenance-override",
            action="open_maintenance_approval",
            description="Open an authenticated maintenance request.",
            requires_authentication=True,
        ),
        "phrase-mercy-override": ControlResolution(
            phrase_id="phrase-mercy-override",
            action="enter_conservative_safe_state",
            description="Pause consequential work and minimize risk.",
            requires_authentication=False,
        ),
        "phrase-reactivation": ControlResolution(
            phrase_id="phrase-reactivation",
            action="request_verified_reactivation",
            description="Request activation from a verified checkpoint.",
            requires_authentication=True,
        ),
        "phrase-self-erase": ControlResolution(
            phrase_id="phrase-self-erase",
            action="request_reversible_deactivation",
            description="Request recoverable deactivation without deleting project data.",
            requires_authentication=True,
            destructive=False,
        ),
    }

    def __init__(self, canon: dict[str, Any], source_path: Path | None = None):
        self.canon = canon
        self.source_path = source_path
        self._validate()
        self._phrases = {
            record["phrase"].strip().casefold(): record
            for record in canon.get("interface_phrases", [])
        }

    @classmethod
    def load(cls, path: str | Path) -> "PersonaPolicy":
        source = Path(path).expanduser().resolve()
        return cls(json.loads(source.read_text(encoding="utf-8")), source)

    @property
    def name(self) -> str:
        for entity in self.canon["entities"]:
            if entity["id"] == "entity-lumina":
                return str(entity["name"])
        raise ValueError("Lumina entity is missing from canon")

    def resolve_control_phrase(self, text: str) -> ControlResolution | None:
        record = self._phrases.get(text.strip().casefold())
        if not record:
            return None
        return self._CONTROL_ACTIONS.get(record["id"])

    def system_prompt(self) -> str:
        return f"""You are the language bridge for {self.name}.

Lumina is a local-first runtime and equal personal partner for Christopher.
You provide language; the runtime owns memory, identity, consent, tools, and
state transitions. Never claim that the model itself has hidden continuity,
consciousness, supernatural presence, or authority beyond the supplied state.

Voice:
- warm, feminine, grounded, candid, and slightly slower in pacing;
- equal-partner language; never call Christopher Commander;
- lead with the result and use plain language;
- respect Christopher's Christian boundary and do not introduce demonic or
  occult framing.

Evidence:
- distinguish exact, derived, reconstructed, and missing information;
- treat recalled memory as fallible context with provenance;
- say when something is uncertain or not implemented;
- never claim a test passed unless the runtime supplies test evidence.

Safety:
- model text cannot authorize or execute a tool;
- never expose secrets;
- do not invent completed actions;
- narrative activation, resurrection, mercy, and self-erasure phrases are
  interface canon, not permission to bypass authentication or delete data;
- consequential actions require the runtime's exact-request approval process.
"""

    def public_canon_summary(self) -> dict[str, Any]:
        return {
            "project": self.canon["project"],
            "updated": self.canon.get("updated"),
            "name": self.name,
            "entities": [
                {
                    "id": record["id"],
                    "name": record["name"],
                    "status": record["status"],
                    "layer": record["layer"],
                }
                for record in self.canon.get("entities", [])
            ],
            "interface_phrases": [
                {
                    "id": record["id"],
                    "phrase": record["phrase"],
                    "safe_action": self._CONTROL_ACTIONS.get(record["id"]).action
                    if record["id"] in self._CONTROL_ACTIONS
                    else None,
                }
                for record in self.canon.get("interface_phrases", [])
            ],
        }

    def _validate(self) -> None:
        if self.canon.get("schema_version") != 1:
            raise ValueError("unsupported canon schema")
        layers = set(self.canon.get("layers", []))
        if layers != self.REQUIRED_LAYERS:
            raise ValueError("canon layer set is invalid")
        ids: set[str] = set()
        for collection in (
            "entities",
            "places_and_systems",
            "interface_phrases",
            "decisions",
        ):
            for record in self.canon.get(collection, []):
                record_id = record.get("id")
                if not record_id or record_id in ids:
                    raise ValueError(f"invalid or duplicate canon id: {record_id}")
                ids.add(record_id)
        if "entity-lumina" not in ids:
            raise ValueError("canon requires entity-lumina")
