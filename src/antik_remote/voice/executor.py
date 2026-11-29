"""Run a parsed voice command against the ANTIK API.

Each intent maps to one API call. Commands the API has no route for (stop) are reported as unsupported
instead of guessed at. Channel names are resolved against the catalog, and an ambiguous or unknown name
is never sent to the player.
"""

from datetime import datetime
from typing import Awaitable, Callable

from antik_remote.voice.intents import Intent, resolve_channel

Send = Callable[[str, str, dict | None], Awaitable[dict | None]]


async def set_tv_muted(send: Send, muted: bool) -> None:
    """Mute or unmute the ANTIK player. Best effort: the picture still switches if the API cannot be reached."""
    try:
        await send("PATCH", "/v1/audio", {"muted": muted})
    except Exception:
        pass


async def run(intent: Intent, send: Send, channels: dict, screen=None) -> str:
    """Execute the intent and return a short Slovak result for the log or speech."""
    name, args = intent.name, intent.args
    if name in ("screen_off", "screen_on", "screen_off_timer", "cancel_screen_timer"):
        if screen is None:
            return "Obrazovku sa nepodarilo ovládať."
        if name == "screen_on":
            await set_tv_muted(send, False)  # "zapni televizor" also brings the sound back
            return "Zapínam obrazovku." if screen.on() else "Obrazovku sa nepodarilo zapnúť."
        if name == "screen_off":
            await set_tv_muted(send, True)  # "vypni televizor" also mutes the sound
            return "Vypínam obrazovku." if screen.off_now() else "Obrazovku sa nepodarilo vypnúť."
        if name == "cancel_screen_timer":
            screen.cancel()
            return "Časovač obrazovky zrušený."
        screen.off_in(args["minutes"])
        return f"Obrazovka sa vypne o {int(args['minutes'])} minút."
    if name == "play":
        resolution = resolve_channel(args["channel"], channels)
        if resolution.status == "none":
            return "Taký kanál nepoznám."
        if resolution.status == "many":
            return "Viac kanálov sedí, skús presnejší názov."
        await send("PUT", "/v1/playback/channel", {"channel_id": resolution.channels[0].id})
        try:
            # Every new channel starts in Slovak. A channel without a Slovak track keeps its own audio.
            await send("PUT", "/v1/audio-track", {"code": "sk"})
        except Exception:
            pass
        return f"Prepínam na {resolution.channels[0].name}."
    if name == "set_volume":
        await send("PATCH", "/v1/audio", {"volume": args["volume"]})
        return f"Hlasitosť {args['volume']}."
    if name == "change_volume":
        status = await send("GET", "/v1/status", None) or {}
        if status.get("muted") is True:
            await send("PATCH", "/v1/audio", {"muted": False})  # raising the volume of a muted player must also unmute it
        audio = await send("PATCH", "/v1/audio", {"delta": args["delta"]}) or {}
        level = audio.get("volume")
        return f"Hlasitosť je {level}." if level is not None else "Hlasitosť zmenená."
    if name == "sound_up":
        status = await send("GET", "/v1/status", None) or {}
        if status.get("muted") is True:
            await send("PATCH", "/v1/audio", {"muted": False})
            return "Zvuk zapnutý."
        audio = await send("PATCH", "/v1/audio", {"delta": 10}) or {}
        level = audio.get("volume")
        return f"Hlasitosť je {level}." if level is not None else "Hlasitosť zvýšená."
    if name == "set_muted":
        await send("PATCH", "/v1/audio", {"muted": args["muted"]})
        return "Zvuk stlmený." if args["muted"] else "Zvuk zapnutý."
    if name == "set_fullscreen":
        await send("PUT", "/v1/fullscreen", {"enabled": args["enabled"]})
        return "Celá obrazovka zapnutá." if args["enabled"] else "Celá obrazovka vypnutá."
    if name == "set_timer":
        await send("PUT", "/v1/timer", {"minutes": args["minutes"]})
        return f"Vypnem o {int(args['minutes'])} minút."
    if name == "cancel_timer":
        await send("DELETE", "/v1/timer", None)
        return "Časovač zrušený."
    if name == "status":
        status = await send("GET", "/v1/status", None) or {}
        channel = status.get("selected_channel") or {}
        return f"Beží: {channel.get('name', 'nič')}." if channel else "Nič práve nebeží."
    if name == "schedule":
        items = await send("GET", "/v1/schedule", None) or []
        now = datetime.now().strftime("%H:%M")
        past = [item for item in items if item.get("time", "") <= now]
        upcoming = [item for item in items if item.get("time", "") > now][:3]
        if not past and not upcoming:
            return "Program nie je k dispozícii."
        parts = []
        if past:
            parts.append(f"Teraz beží {past[-1]['title']}.")
        if upcoming:
            parts.append("Potom: " + ", ".join(f"{i['time']} {i['title']}" for i in upcoming) + ".")
        return " ".join(parts)
    if name == "set_language":
        tracks = await send("GET", "/v1/audio-track", None) or {}
        if not tracks:
            return "Jazyk nie je k dispozícii."
        target = "mul" if tracks.get("sk") else "sk"
        if target not in tracks:
            return "Tento kanál nemá iný jazyk."
        await send("PUT", "/v1/audio-track", {"code": target})
        return "Jazyk: originál." if target == "mul" else "Jazyk: slovenčina."
    if name == "stop":
        return "Zastavenie zatiaľ nie je podporované."
    return "Tomu príkazu nerozumiem."
