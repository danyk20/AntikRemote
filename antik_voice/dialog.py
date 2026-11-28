"""Decide what to do with a transcribed utterance.

Rules:
- A command the rule parser understands runs immediately.
- Anything else goes to the language model, but only when the utterance is short enough to be a command.
- A model proposal is never run directly. The assistant says it aloud and waits for a clear yes.
  Anything other than yes (no, silence, or a different command) cancels the proposal.
"""

from dataclasses import dataclass
from typing import Protocol

from antik_voice import llm
from antik_voice.intents import MAX_COMMAND_WORDS, Intent, parse
from catalog import normalize

YES_WORDS = {"ano", "jo", "yes", "ok", "okay", "presne", "spravne", "sure", "yeah"}
NO_WORDS = {"nie", "no", "zrus", "zrusit", "cancel", "nope"}


class Model(Protocol):
    def generate(self, prompt: str) -> str: ...


@dataclass(frozen=True)
class Outcome:
    kind: str  # "execute", "ask", "cancelled", "unknown"
    intent: Intent | None = None
    speech: str = ""


def describe(intent: Intent) -> str:
    """Slovak confirmation question for a model-proposed intent."""
    args = intent.args
    match intent.name:
        case "set_volume":
            return f"Nastaviť hlasitosť na {args['volume']}?"
        case "change_volume":
            delta = args["delta"]
            return f"Zvýšiť hlasitosť o {delta}?" if delta > 0 else f"Znížiť hlasitosť o {-delta}?"
        case "set_muted":
            return "Stlmiť zvuk?" if args["muted"] else "Zapnúť zvuk?"
        case "set_fullscreen":
            return "Zapnúť celú obrazovku?" if args["enabled"] else "Vypnúť celú obrazovku?"
        case "set_timer":
            return f"Vypnúť o {int(args['minutes'])} minút?"
        case "cancel_timer":
            return "Zrušiť časovač?"
        case "stop":
            return "Zastaviť prehrávanie?"
        case "status":
            return "Povedať, čo práve beží?"
        case "play":
            return f"Prepnúť na {args['channel']}?"
    return "Vykonať tento príkaz?"


class Dialog:
    def __init__(self, model: Model | None = None):
        self.model = model
        self.pending: Intent | None = None

    def handle(self, text: str) -> Outcome:
        if self.pending is not None:
            words = set(normalize(text).split())
            proposal, self.pending = self.pending, None
            if words & YES_WORDS:
                return Outcome("execute", proposal, "Dobre.")
            if words & NO_WORDS:
                return Outcome("cancelled", None, "Dobre, nič nerobím.")
            # Neither yes nor no: drop the proposal and treat this as a new utterance.

        intent = parse(text)
        if intent.name != "unknown":
            return Outcome("execute", intent)

        if self.model is None or len(normalize(text).split()) > MAX_COMMAND_WORDS:
            return Outcome("unknown", None, "Nerozumiem.")

        proposal = llm.parse_with_model(text, self.model)
        if proposal is None:
            return Outcome("unknown", None, "Nerozumiem.")

        self.pending = proposal
        question = describe(proposal)
        return Outcome("ask", proposal, question)
