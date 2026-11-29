"""Decide what to do with a transcribed utterance.

Rules:
- A command the rule parser understands runs immediately.
- Anything else goes to the language model, but only when the utterance is short enough to be a command.
- A model proposal at or above CONFIDENT runs directly. A less certain proposal is asked about first:
  the assistant says it aloud and waits for a clear yes. Anything other than yes (no, silence, or a
  different command) cancels it.
"""

from dataclasses import dataclass
from typing import Protocol

from antik_remote.catalog import load_channels, normalize
from antik_remote.voice import llm
from antik_remote.voice.intents import MAX_COMMAND_WORDS, Intent, channel_confidence, parse, resolve_channel

CHANNEL_CONFIDENT = 0.8  # Slovak endings (jednotku, dvojku) score about 0.83-0.88, so 0.8 keeps them; a misheard name like Prekmi (0.77) is asked
CONFIDENT = 0.8  # a model proposal at or above this confidence runs without asking; below it, the app asks first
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
    """Slovak question for a model-proposed intent. Every question starts with "Chceš, aby som ..."."""
    args = intent.args
    match intent.name:
        case "set_volume":
            task = f"nastavil hlasitosť na {args['volume']}"
        case "change_volume":
            delta = args["delta"]
            task = f"zvýšil hlasitosť o {delta}" if delta > 0 else f"znížil hlasitosť o {-delta}"
        case "set_muted":
            task = "stíšil zvuk" if args["muted"] else "zapol zvuk"
        case "set_fullscreen":
            task = "zapol celú obrazovku" if args["enabled"] else "vypol celú obrazovku"
        case "set_timer":
            task = f"vypol o {int(args['minutes'])} minút"
        case "cancel_timer":
            task = "zrušil časovač"
        case "stop":
            task = "zastavil prehrávanie"
        case "status":
            task = "povedal, čo práve beží"
        case "play":
            task = f"prepol na {args['channel'].replace(' ', '')}"  # "joj ku" is asked as "jojku"
        case _:
            task = "vykonal tento príkaz"
    return f"Chceš, aby som {task}?"


class Dialog:
    def __init__(self, model: Model | None = None, channels: dict | None = None):
        self.model = model
        self.pending: Intent | None = None
        self.channels = channels if channels is not None else load_channels()

    def channel_exists(self, query: str) -> bool:
        return resolve_channel(query, self.channels).status != "none"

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
        if intent.name == "play" and channel_confidence(intent.args["channel"], self.channels) < CHANNEL_CONFIDENT:
            # A loose channel match is asked about first, so a misheard name never switches the TV silently.
            resolution = resolve_channel(intent.args["channel"], self.channels)
            if resolution.status == "one":
                self.pending = intent
                return Outcome("ask", intent, describe(intent))
        if intent.name != "unknown":
            return Outcome("execute", intent)

        if self.model is None or len(normalize(text).split()) > MAX_COMMAND_WORDS:
            return Outcome("unknown", None, "Nerozumiem.")

        proposal, confidence = llm.parse_with_confidence(text, self.model)
        if proposal is None:
            return Outcome("unknown", None, "Nerozumiem.")
        if proposal.name == "play" and not self.channel_exists(proposal.args["channel"]):
            return Outcome("unknown", None, "Nerozumiem.")  # never ask about a channel that is not in the catalog

        if confidence >= CONFIDENT:
            return Outcome("execute", proposal)

        self.pending = proposal
        question = describe(proposal)
        return Outcome("ask", proposal, question)
