"""Rule-based intent parser for Slovak and English voice commands.

Words are normalised (case, accents, punctuation), then matched against a fixed vocabulary.
Short words must match exactly. Longer words may differ slightly, so speech-recognition mistakes such as
"prekni" for "prepni" still map to the right command. Anything unclear becomes "unknown".
"""

import difflib
from dataclasses import dataclass, field

from antik_remote.catalog import Channel, normalize

FUZZY_MIN_LENGTH = 4
FUZZY_CUTOFF = 0.72  # for words of five letters or more
SHORT_FUZZY_CUTOFF = 0.75  # for four-letter words, so "loud" does not become "louder"
MAX_COMMAND_WORDS = 6  # longer speech is dialogue, not a command
MAX_UNFAMILIAR_WORDS = 1  # words outside the vocabulary allowed in a command
DEFAULT_VOLUME_STEP = 10

# Vocabulary groups. Words are already normalised (no accents, lower case).
GROUPS: dict[str, set[str]] = {
    "play": {"prepni", "prepnut", "prepnij", "pretny", "pretni", "prepny", "pusti", "switch", "play"},
    "up": {"zvys", "zvysit", "hlasnejsie", "up", "louder", "zosil"},
    "down": {"zniz", "znizit", "uber", "ubrat", "tichsie", "down", "quieter", "lower"},
    "volume": {"hlasitost", "volume"},
    # "stom" is a common recognition mistake for "stlm"; it is listed exactly because fuzzy matching ties with "stop".
    "mute": {"stlm", "stlmit", "stom", "mute"},
    "sound": {"zvuk", "sound"},
    "unmute": {"unmute"},
    # "pridaj" (add) and "predaj" (a usual recognition mistake for it) mean unmute when said with "zvuk".
    # "zobraz" (show) is what the recognizer wrote for "zapni celú obrazovku" in the trial.
    "on": {"zapni", "zapnut", "zobraz", "on", "unmute"},
    # "pridaj zvuk" (add sound): unmute if the sound is off, otherwise raise the volume.
    "add": {"pridaj", "predaj", "prejdaj"},
    "off": {"vypni", "vypnut", "off", "koniec", "ukonci", "ukoncit", "exit"},
    "fullscreen": {"fullscreen", "full", "celu", "cela", "plnu", "plna", "plny"},
    # "obrazovka" alone means the screen itself: "vypni obrazovku" turns the display off.
    "display": {"obrazovk", "screen", "displej", "display", "monitor", "televizor", "televizora"},
    "timer": {"casovac", "minut", "minuty", "minute", "minutes", "min", "sleep", "spanok"},
    "cancel": {"zrus", "zrusit", "cancel"},
    "status": {"bezi", "status", "playing"},
    "schedule": {"program", "programu", "programy", "ide", "bude", "vysielanie"},
    "language": {"jazyk", "jazyka", "jazykov"},
    "stop": {"zastav", "zastavit", "stop"},
    "set": {"nastav", "nastavit", "set"},
}

# Words that carry no meaning for channel names, e.g. "prepni NA jednotku".
FILLER = {"na", "to", "channel", "kanal", "tv", "the"}
GLUE = {"o", "sa", "je", "mi", "prosim", "please", "a", "co", "what", "is", "teraz", "now", "in", "by", "at"}
DIRECTION_BEFORE_NUMBER = {"o", "by", "about"}

NUMBER_WORDS = {
    # Slovak, accents removed
    "nula": 0, "jeden": 1, "jedna": 1, "dva": 2, "dve": 2, "tri": 3, "styri": 4, "pat": 5,
    "sest": 6, "sedem": 7, "osem": 8, "devat": 9, "desat": 10, "jedenast": 11, "dvanast": 12,
    "trinast": 13, "styrnast": 14, "patnast": 15, "sestnast": 16, "sedemnast": 17,
    "osemnast": 18, "devatnast": 19, "dvadsat": 20, "tridsat": 30, "styridsat": 40,
    "padesat": 50, "sestdesiat": 60,
    # English
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
}

WORD_GROUPS: dict[str, set[str]] = {}
for _group, _words in GROUPS.items():
    for _word in _words:
        WORD_GROUPS.setdefault(_word, set()).add(_group)


@dataclass(frozen=True)
class Intent:
    name: str
    args: dict = field(default_factory=dict)


def _number(token: str) -> int | None:
    if token.isdigit():
        return int(token)
    return NUMBER_WORDS.get(token)


def _groups(token: str) -> set[str]:
    if token in WORD_GROUPS:
        return WORD_GROUPS[token]
    if len(token) < FUZZY_MIN_LENGTH or _number(token) is not None:
        return set()
    cutoff = SHORT_FUZZY_CUTOFF if len(token) == FUZZY_MIN_LENGTH else FUZZY_CUTOFF
    best = difflib.get_close_matches(token, WORD_GROUPS, n=1, cutoff=cutoff)
    return WORD_GROUPS[best[0]] if best else set()


def parse(text: str) -> Intent:
    tokens = normalize(text).split()
    if not tokens or len(tokens) > MAX_COMMAND_WORDS:
        return Intent("unknown", {"text": text})

    groups = [_groups(token) for token in tokens]
    numbers = [(index, _number(token)) for index, token in enumerate(tokens) if _number(token) is not None]

    def has(group: str) -> bool:
        return any(group in found for found in groups)

    # Allow one unfamiliar word (a recognition mistake), but not a sentence with several unrelated words.
    unfamiliar = [
        token for token, found in zip(tokens, groups)
        if not found and _number(token) is None and token not in FILLER and token not in GLUE
    ]
    if not has("play") and len(unfamiliar) > MAX_UNFAMILIAR_WORDS:
        return Intent("unknown", {"text": text})

    # Screen off must come before the sleep timer and fullscreen checks, which also match "minút" and "obrazovk".
    if has("cancel") and has("display") and has("timer") and not numbers:
        return Intent("cancel_screen_timer")
    if has("display") and has("off") and not has("fullscreen"):
        if numbers and numbers[0][1] > 0:
            return Intent("screen_off_timer", {"minutes": float(numbers[0][1])})
        if not numbers:
            return Intent("screen_off")
        return Intent("unknown", {"text": text})
    if has("display") and has("on") and not has("fullscreen") and not numbers:
        return Intent("screen_on")

    if has("cancel") and has("timer") and not numbers:
        return Intent("cancel_timer")

    if has("timer") and numbers:
        minutes = numbers[0][1]
        if minutes > 0:
            return Intent("set_timer", {"minutes": float(minutes)})
        return Intent("unknown", {"text": text})

    if has("fullscreen") and (has("on") or has("off") or has("cancel")):
        return Intent("set_fullscreen", {"enabled": not (has("off") or has("cancel"))})

    if has("add") and has("sound"):
        return Intent("sound_up")
    if has("add") and has("volume"):
        return Intent("change_volume", {"delta": DEFAULT_VOLUME_STEP})

    # A bare "zvuk" (sound) is not enough: muting needs an action word.
    if has("mute") or has("unmute") or (has("sound") and (has("on") or has("off"))):
        return Intent("set_muted", {"muted": not (has("on") or has("unmute"))})

    if has("volume") or has("up") or has("down") or has("set"):
        return _volume_intent(tokens, numbers, has)

    if has("language") and not has("play"):
        return Intent("set_language")
    if has("schedule") and not has("play"):
        return Intent("schedule")
    if has("status") and not has("play"):
        return Intent("status")

    if has("stop"):
        return Intent("stop")

    if has("play"):
        query = _channel_query(tokens)
        if query:
            return Intent("play", {"channel": query})

    return Intent("unknown", {"text": text})


def _volume_intent(tokens: list[str], numbers: list[tuple[int, int]], has) -> Intent:
    if numbers:
        index, value = numbers[0]
        before = tokens[index - 1] if index > 0 else ""
        if before in DIRECTION_BEFORE_NUMBER and (has("up") or has("down")):
            delta = value if has("up") else -value
            return Intent("change_volume", {"delta": delta})
        if value <= 100:
            return Intent("set_volume", {"volume": value})
        return Intent("unknown", {"text": " ".join(tokens)})
    if has("up") and not has("down"):
        return Intent("change_volume", {"delta": DEFAULT_VOLUME_STEP})
    if has("down") and not has("up"):
        return Intent("change_volume", {"delta": -DEFAULT_VOLUME_STEP})
    return Intent("unknown", {"text": " ".join(tokens)})


def _channel_query(tokens: list[str]) -> str:
    """Return the words after the play verb, without filler words."""
    for index, token in enumerate(tokens):
        if "play" in _groups(token):
            rest = [word for word in tokens[index + 1:] if word not in FILLER and _number(word) is None]
            return " ".join(rest)
    return ""


def is_complete_command(text: str, channels: dict[str, Channel]) -> bool:
    """True when the text is a usable command: a known action, a channel that exists, and a volume phrase
    with more than one word (a bare "Zvýš" is an unfinished "Zvýš hlasitosť")."""
    intent = parse(text)
    if intent.name == "unknown":
        return False
    if intent.name == "play":
        return resolve_channel(intent.args["channel"], channels).status != "none"
    if intent.name in ("change_volume", "set_volume"):
        return len(normalize(text).split()) >= 2
    return True


def channel_confidence(query: str, channels: dict[str, Channel]) -> float:
    """How sure a spoken channel name is: 1.0 for an exact match, otherwise the best similarity to any channel name."""
    term = normalize(query)
    if not term:
        return 0.0
    def soundalike(text: str) -> str:
        return text.replace("y", "i")
    best = 0.0
    prefixed = []
    for channel in channels.values():
        name = soundalike(normalize(channel.name))
        if soundalike(term) == name or soundalike(term) == soundalike(normalize(channel.id)):
            return 1.0
        if name and soundalike(term).startswith(name):
            prefixed.append(channel)
        best = max(best, difflib.SequenceMatcher(None, soundalike(term), name).ratio())
    if len(prefixed) == 1:
        return 1.0  # "joj ku" or "jojku": the word starts with exactly one channel name, the same rule resolve_channel uses
    return best


@dataclass(frozen=True)
class Resolution:
    status: str  # "one", "many" or "none"
    channels: list[Channel]


def soundalike(text: str) -> str:
    """Canary often write "y" for "i" in names like Markíza ("markyzu"), so compare them the same way."""
    return text.replace("y", "i")


def resolve_channel(query: str, channels: dict[str, Channel]) -> Resolution:
    """Match a spoken channel name against the catalog. Ask the user when more than one is close."""
    term = normalize(query)
    if not term:
        return Resolution("none", [])

    exact = [c for c in channels.values() if soundalike(term) in (soundalike(normalize(c.name)), soundalike(normalize(c.id)))]
    if len(exact) == 1:
        return Resolution("one", exact)
    if len(exact) > 1:
        return Resolution("many", exact[:3])

    # A spoken word that starts with exactly one channel name is that channel with a Slovak ending: "Jojku" is JOJ.
    starts_with = [c for c in channels.values() if normalize(c.name) and soundalike(term).startswith(soundalike(normalize(c.name)))]
    if len(starts_with) == 1:
        return Resolution("one", starts_with)

    scored = sorted(
        ((difflib.SequenceMatcher(None, soundalike(term), soundalike(normalize(c.name))).ratio(), c) for c in channels.values()),
        key=lambda pair: pair[0],
        reverse=True,
    )
    best_score = scored[0][0]
    if best_score < FUZZY_CUTOFF:
        return Resolution("none", [])
    close = [c for score, c in scored if score >= best_score - 0.05 and score >= FUZZY_CUTOFF]
    if len(close) == 1:
        return Resolution("one", close)
    return Resolution("many", close[:3])
