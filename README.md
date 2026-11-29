# ANTIK Remote

Unofficial project. Not affiliated with or endorsed by ANTIK Telecom.

ANTIK Remote plays ANTIK WebTV on a computer with a graphical desktop. Its HTTP API lets you search and switch channels, control player volume and fullscreen, and set a sleep timer. You can call the API from the TV computer, another computer, or an AI agent that can make HTTP requests.

## Quick start

```sh
git clone https://github.com/danyk20/AntikRemote.git ~/AntikRemote
cd ~/AntikRemote
scripts/install.sh
uv run antik-doctor
```

`scripts/install.sh` installs voice control by default. Use `scripts/install.sh --no-voice` to skip it, and `scripts/install.sh --browser NAME` to choose the playback browser (for example `safari`, `chrome` or `brave`). `uv run antik-doctor` checks the installation and prints what still needs attention.

## Start voice control (one command)

Run this in Terminal from the project folder. It starts Brave with its debugging port (if it isn't already), the API, and the voice service that listens for "Antik":

```sh
cd ~/AntikRemote
scripts/start.sh
```

Wait for `listening`, then say **"Antik"**, wait for the chime, and say the command (for example "Zapni zvuk" or "Prepni na Markizu"). Keep the window open. Press Ctrl+C to stop.

Options: `--no-brave` (do not touch Brave), `--no-llm` (no Gemma command service), `--no-mute` (keep the TV sound on).

### Start after every restart

`scripts/install.sh` installs a login item. At each login it opens a Terminal window that runs `scripts/start.sh`, so Brave, the API and voice control come back by themselves. It runs in Terminal because Terminal has microphone access; a background service does not get sound from the microphone.

The first time, macOS may ask whether Terminal may control Terminal or use the microphone. Allow both.

To remove the login item: `scripts/install_autostart.sh --uninstall`. To run without voice control (API and Brave only, in the background): `scripts/install.sh --no-voice`.

## Requirements

- A Mac (macOS 12 or newer) logged into its graphical desktop, with a microphone for voice control.
- Internet access, [uv](https://docs.astral.sh/uv/getting-started/installation/), and Python 3.12. `uv` can install Python if needed.
- For voice control: Xcode command-line tools (`xcode-select --install`), `git`, and at least 10 GB of free disk space for models and build files.
- An installed supported browser. Safari is available on macOS. Chrome, Edge, Brave, Opera, Vivaldi, and Firefox are also selectable. Chromium is selectable but its open-source build has no DRM support, so DRM channels will not play in it.
- An ANTIK account and appropriate subscription for channels that require them. Guest viewing may be limited.

## Compatibility

| Item | Supported |
| --- | --- |
| macOS | macOS 12 or newer (current releases included) |
| Hardware | Intel Macs, including the 2015 iMac 5K, and Apple Silicon Macs |
| Voice control | Intel: CPU only. Apple Silicon: Metal acceleration |
| Python | 3.12, installed and managed by `uv` |

The commands below use the macOS Terminal. Run them from the directory containing this README. On first run, `uv` creates the virtual environment and installs the locked dependencies.

## Run on the TV computer

From the project directory, run the following in the logged-in desktop session with [uv](https://docs.astral.sh/uv/) installed.

```sh
uv run --locked antik_api.py
```

The server listens on `127.0.0.1:8787` only, so just the TV computer can reach it. Other computers connect through an SSH tunnel (see below). Every request needs the bearer token in `.antik-remote/token`, which is the only access control. To accept LAN connections directly, start it with `--host 0.0.0.0` and use a firewall to limit who can reach the port. Anyone on the network who can reach it still needs the token, and the API has no TLS. The first tune opens the browser registered on the TV computer for HTTPS links. On macOS the service asks Launch Services through NSWorkspace. Ctrl+C shuts down the service and its managed session.

Open a second terminal on the TV computer, change to the project directory, and set up the API address and token:

```sh
API=http://127.0.0.1:8787
ANTIK_TOKEN="$(cat .antik-remote/token)"
```

Search for a channel, then use the returned ID to start it:

```sh
curl -sS -G "$API/v1/channels" -H "Authorization: Bearer $ANTIK_TOKEN" \
  --data-urlencode 'q=Markiza'

curl -sS -X PUT "$API/v1/playback/channel" -H "Authorization: Bearer $ANTIK_TOKEN" \
  -H 'Content-Type: application/json' -d '{"channel_id":"markiza"}'

curl -sS "$API/v1/status" -H "Authorization: Bearer $ANTIK_TOKEN"
```

Check that the service is up. `GET /v1/health` needs no token and returns only the status and version:

```sh
curl -sS "$API/v1/health"
# {"status":"ok","version":"1.0.0"}
```

Keep the service terminal open while watching. The player opens in its own browser window and may take a few seconds to start. If the channel requires a subscription, sign in through a supported managed browser session.

### Choose a browser

Omit the option to follow the system default, or select a browser at startup.

```sh
uv run --locked antik_api.py --browser safari
uv run --locked antik_api.py --browser chrome
```

The choices are `default`, `safari`, `chrome`, `edge`, `firefox`, `chromium`, `brave`, `opera`, and `vivaldi`. Startup precedence is: an explicit `--browser` option, then the browser last selected through the API (see below), then `ANTIK_BROWSER`, then `default`. Both the service and the catalog scraper accept the same options. Playback depends on the browser's support for ANTIK's encrypted streams.

For the `chromium` choice, install Playwright's browser with `uv run --locked playwright install chromium`. Firefox requires a working GeckoDriver, which Selenium can locate or download. The installed Chrome, Edge, Brave, Opera, and Vivaldi choices use those applications, launched from their installed app bundle or executable.

On macOS, Safari playback uses a dedicated tab in your regular Safari session, including its existing ANTIK login. Enable **Allow JavaScript from Apple Events** in Safari's Develop → Developer Settings, and allow your terminal to control Safari if macOS asks. The app identifies its tab using a marker and the sleep timer closes that tab. [Safari developer settings](https://developer.apple.com/documentation/safari-developer-tools/developer-settings)

Safari fullscreen entry uses a native mouse click. On macOS 27, enable **Device Control and Data Access** for the Python application in System Settings → Privacy & Security. On earlier macOS versions, the setting is called **Accessibility**. Grant the permission to the Python that runs the service; `uv run antik-doctor` prints its path. The fullscreen request brings Safari to the foreground and moves the pointer to the player. The catalog scraper uses Safari WebDriver when Safari is selected, so use `uv run --locked refresh_channels.py --browser chrome` to refresh independently of the playback tab.

Chrome, Edge, and Firefox use separate playback profiles under `.antik-remote/`. Chrome keeps the existing `chrome-profile` directory. For subscription viewing, sign in inside the managed browser where supported. Guest playback can be time-limited.

### Use your Brave browser

The `brave` choice plays in the Brave window you already use, with your normal profile, logins, and saved passwords. The app does not start Brave itself. It connects to Brave through its remote-debugging port on localhost (`127.0.0.1:9222`).

Start Brave this way, after quitting it completely (Cmd+Q, and check that no Brave process is left):

```sh
open -a "Brave Browser" --args --remote-debugging-port=9222
```

Use `open`, not the Brave binary from Terminal. A Terminal launch cannot unlock the saved passwords. If Brave is already running, `open` only opens a window in that session and ignores the port, so quit Brave first. Check that the port answers:

```sh
curl -s http://127.0.0.1:9222/json/version
```

Brave must stay started with this option while the app plays. When Brave is started without remote control, the API waits up to `ANTIK_BRAVE_WAIT` seconds (default 15) for the port to open, which covers a restart where the API tunes before Brave has finished launching. If the port is still closed after that, the API reports "Brave is not running with remote control". Turn off "Continue running background apps when Brave is closed" in Brave's System settings, so that quitting Brave really stops it.

Leave the port on localhost. Any program on the computer can control a Brave that has it open.

## Voice control

Voice control listens for the wake word "Antik", transcribes the command in Slovak, and runs it through this API. Everything runs on the Mac: no audio leaves the computer.

### Install on a new iMac (one command)

After cloning the repository, run this once from the project folder. It checks the requirements, sets up the voice tools, and installs the login items, so the API, the voice service and Brave on port 9222 start again after every restart:

```sh
scripts/install.sh
```

The install script downloads the Slovak speech model (about 3.9 GB) from Hugging Face and checks it against its SHA-256 checksum. The wake-word model (`wakeword/antik_v2.onnx`) is not published. Each user trains it from their own voice: the install script offers to do this (see [Train your own wake word](#train-your-own-wake-word)). Until the model is there, the API and Brave still start at login, and the voice service waits and retries every 5 minutes. Run `scripts/install.sh` again after training, or start the voice service by hand with `uv run --locked python -m antik_voice.start`.

### Set up

Run once from the project folder. The app runs this step by itself on its first start, in the background, and writes its progress to `.antik-remote/setup-voice.log`:

```sh
scripts/setup_voice.sh
```

The script does four things, and skips any step that is already done:

1. Installs the project environment with `uv sync --locked --python 3.12`.
2. Creates `.antik-remote/tools/llm-venv` and installs `llama-cpp-python 0.3.38` (CPU only) for the Gemma command service.
3. Clones [transcribe.cpp](https://github.com/handy-computer/transcribe.cpp) at a pinned revision into `.antik-remote/tools/transcribe.cpp` and builds `transcribe-cli` (CPU only).

The tools live in the project's `.antik-remote/tools` folder by default. An install from an earlier version kept them in `~/llm-venv` and `~/Documents/Projects/transcribe.cpp`. The script and the app still use those folders when they exist and the new location does not, and the script logs which one it uses. Set `ANTIK_TOOLS_DIR` to move the tools folder, or `ANTIK_TRANSCRIBE_CLI` and `ANTIK_LLM_PYTHON` to point at the executables directly.
4. Writes `.antik-remote/setup-voice.done` when everything is in place. Delete that file to run the setup again.

The first build compiles two libraries and takes several minutes.

### Models

`scripts/install.sh` downloads the speech model and the Gemma command model into `.antik-remote/models/` before the first start, so the first start has everything it needs. The English speech model is optional: `uv run --locked python -m antik_voice.models canary-1b-v2-F16.gguf`. If a download failed during the install, the service retries it in the background at the next start. Each file is checked against a SHA-256 checksum before it is used.

| File | Purpose | Source |
| --- | --- | --- |
| `canary-1b-v2-sk-F32.gguf` | Slovak speech (default) | [danyk20/antik-canary-sk-gguf](https://huggingface.co/danyk20/antik-canary-sk-gguf) |
| `canary-1b-v2-F16.gguf` | Multilingual speech, better for English | [handy-computer/canary-1b-v2-gguf](https://huggingface.co/handy-computer/canary-1b-v2-gguf) |
| `gemma-4-E4B-it-UD-Q2_K_XL.gguf` | Command model for free-form requests | [unsloth/gemma-4-E4B-it-GGUF](https://huggingface.co/unsloth/gemma-4-E4B-it-GGUF) |
| `wakeword/antik_v2.onnx` (+ `.data`) | Wake word "Antik" | Trained locally from your own takes. See [Train your own wake word](#train-your-own-wake-word). |

The wake-word model has no public download. Train it locally (see below). Until it is in place, the voice service reports it as missing at start. To check the setup without listening:

```sh
uv run --locked python -m antik_voice --check
```

To use the English-tuned speech model instead of the Slovak one:

```sh
ANTIK_SPEECH_MODEL=.antik-remote/models/canary-1b-v2-F16.gguf uv run --locked python -m antik_voice
```

### Run

Use the one-command start described at the top of this section (`scripts/start.sh`). It starts Brave, the API, the Gemma command service (if its model is installed) and the voice service in one window. To start the parts by hand, see the manual steps in the troubleshooting section.

The Gemma service is optional. Without it, start the voice service with `--no-llm`.

The service prints "listening" when it is ready. Say "Antik", wait for the chime, then say the command, for example "Prepni na Joj" (switch to JOJ) or "Zapni zvuk" (sound on). When the command is done the service says the result in Slovak. Ctrl+C stops it.

Options (see `python -m antik_voice --help`):

- `--no-mute`: keep the TV's sound on while listening.
- `--no-speech`, `--no-chime`: silence the spoken result or the sounds.
- `--no-llm`: use only the built-in command grammar, without the Gemma model.
- `--keep-clips`: keep the recorded commands (see Privacy).
- `--device NAME`: choose the microphone.

Voice commands use the same API as everything else, so the Brave setup below applies.

### Train your own wake word

The wake word "Antik" works best when it is recorded in your own voice and room. `scripts/install.sh` offers this step when no model is installed yet, and you can also run it any time:

```sh
uv run --locked python -m antik_voice.wakeword_training guided --preset normal
```

Choose a preset. More takes and longer training give better detection:

| Preset | Takes | Training steps | Training time on an Intel iMac |
| --- | --- | --- | --- |
| `fast` | 40 | 3000 | about 5 minutes |
| `normal` (recommended) | 70 | 6000 | about 10 minutes |
| `precise` | 150 | 12000 | about 20 minutes |

Every third take is said with background noise on purpose (a TV or music at normal volume, or a fan), so the model also hears "Antik" in a room with noise. Keep the same microphone position. The guided command records what is missing, trains, and copies the model to `.antik-remote/models/wakeword/`.

1. Open Terminal in the project folder and start recording:

   ```sh
   uv run --locked python -m antik_voice.wakeword_training record
   ```

2. For each take, the prompt shows its number. Press Enter, then say "Antik" once, clearly, within 2.5 seconds. Vary your distance, speed and volume across takes.
3. A take that is too quiet, clipped, or cut short is saved but reported. Redo it with `--redo N`, where N is the take number.
4. The recorder asks for at least 70 valid takes. Stop with Ctrl+C at any time: the takes already recorded are kept.
5. Check the result at any time:

   ```sh
   uv run --locked python -m antik_voice.wakeword_training status
   ```

Takes are stored in `.antik-remote/wakeword/takes/`, with a `manifest.json` file. To add more takes or retrain later, run `record` again: numbering continues from the last take.

Train the model from your takes, in the project folder:

```sh
uv run --locked --extra train python -m antik_voice.wakeword_training train
```

On first use the command downloads the public training data (about 3.2 GB) from Hugging Face. It is resumable: run the same command again if the download stops. Then it trains, writes the new model to `.antik-remote/wakeword/candidates/antik_v2.onnx` (the service does not use it until you copy it), and reports how many of your held-out takes it detects. Training takes a few minutes on an Apple Silicon Mac. The `--extra train` option installs PyTorch, which is large, so the first run takes longer.

Intel Macs train too. They use a separate environment in `.antik-remote/train-venv`, built from `scripts/requirements-train-intel.txt` with PyTorch 2.2 (the last release with Intel macOS wheels). The first training run builds it, which takes a few minutes.

### Wake word with the TV on

While the web TV plays, the TV sound is much louder in the microphone than the word "Antik". The voice service
therefore reads back what the speakers play, from BlackHole (a virtual audio device), and uses it in three ways:

- **Echo cancellation** removes the TV, and the service's own chimes and speech, from the microphone signal
  (WebRTC AEC3, from the `livekit` package).
- **TV guard** ignores a wake word when the TV itself said "Antik" at the same moment.
- **Retraining** can mix real recorded TV sound into the training data (`--tv-audio`).

The web TV is DRM-protected, so the browser cannot hand its sound over; the loopback is the way to get it. One-time
setup on the TV Mac:

1. Install [BlackHole 2ch](https://existential.audio/blackhole/) (needs an administrator).
2. Open **Audio MIDI Setup**, click **+** → **Create Multi-Output Device**, and tick **Built-in Output** (or the
   speakers or TV you use) and **BlackHole 2ch**. Set the speakers as the **Primary Device** and tick **Drift
   Correction** for BlackHole.
3. In **System Preferences → Sound → Output**, choose the **Multi-Output Device**.

macOS has no volume or mute control for a Multi-Output Device, so the volume keys stop working: set the volume by
voice or in the player. While a command is heard, the service then mutes the web TV instead of the whole Mac.

Nothing changes without BlackHole: the service listens to the microphone as before. Its status line, once a minute,
says whether the TV sound arrives. Flags for the service: `--no-tv-reference` (do not read BlackHole), `--tv-device`
(another loopback input), `--no-aec`, `--no-tv-guard` and `--tv-guard-threshold` (default 0.3).

To measure a change, record a benchmark on the iMac with the voice service stopped (Brave plays a channel with sound):

```sh
uv run --locked python tools/record_wake_bench.py tv --minutes 60                 # the TV only, nobody says Antik
uv run --locked python tools/record_wake_bench.py wake --count 40 --every 15      # say Antik when prompted
uv run --locked python tools/bench_wakeword.py .antik-remote/wakeword/bench/* \
    --configs raw,guard,aec,aec+guard --thresholds 0.2,0.3,0.35,0.4,0.5,0.6
```

The scorer prints detected prompts and false wakes per hour for each setting, and writes a CSV next to the sessions.
Recordings stay in `.antik-remote/wakeword/bench/` until you delete them by hand; they are not removed automatically.

### Privacy

- The microphone is always listening, but audio is only recorded after the wake word.
- While the player is open, the Mac is kept from idle sleep (`caffeinate -i`). The display may still go dark, and SSH and background apps keep running.
- Each command clip is deleted right after it is transcribed, unless you start the service with `--keep-clips`.
- Kept clips and old trial recordings are deleted automatically after 24 hours. The service checks at start and then every hour.
- Logs are written to `.antik-remote/voice.log`. They contain the transcribed text of commands, not audio.

### Troubleshooting

- **"wake-word model missing" or "speech model missing":** the model is not installed yet. Run `--check` to see which one, and see the Models section.
- **"transcribe-cli not found":** run `scripts/setup_voice.sh`, or delete `.antik-remote/setup-voice.done` and start the app again.
- **"ANTIK API not reachable":** start `antik_api.py` first. Voice commands fail until it runs.
- **Nothing happens after "Antik":** check the microphone with `--device`, and look at `.antik-remote/voice.log`.
- **Setup failed:** read `.antik-remote/setup-voice.log`.

### Licenses and attribution

ANTIK Remote is licensed under the MIT License. See [LICENSE](LICENSE).

- Canary 1B v2 (NVIDIA) and the Slovak fine-tune by KInIT are licensed under CC-BY-4.0.
- Gemma 4 E4B (GGUF by Unsloth) is listed as Apache-2.0 on its Hugging Face page.
- The other components and their licenses are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- The Slovak speech model is published on Hugging Face (see the model table). The wake-word model is trained locally on each user's own recordings and is not distributed.

## Connect from another computer

These examples use the macOS Terminal. The TV computer must accept SSH connections from the controller. On macOS that requires Remote Login for the SSH user. Substitute your SSH destination and the project location as needed. A LAN IP or VPN hostname also works when the .local name does not resolve.

Open the tunnel in one terminal and leave it running.

```sh
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:8787:127.0.0.1:8787 you@tv-mac.local
```

In a second terminal on the controlling computer, read the per-installation API token over SSH. It is generated at first startup and stored with owner-only file permissions. Keep the token and browser profiles private. Replace the SSH destination and project path if they differ on your TV computer.

```sh
ANTIK_TOKEN="$(ssh you@tv-mac.local 'cat ~/AntikRemote/.antik-remote/token')"
API=http://127.0.0.1:8787
```

For requests made directly on the TV computer, use the same API URL and set `ANTIK_TOKEN="$(cat .antik-remote/token)"` from the project directory.

## Select a browser remotely

```sh
curl -sS "$API/v1/browser" -H "Authorization: Bearer $ANTIK_TOKEN"

curl -sS -X PUT "$API/v1/browser" -H "Authorization: Bearer $ANTIK_TOKEN" \
  -H 'Content-Type: application/json' -d '{"browser":"safari"}'
```

The response shows the requested `browser`, the `resolved` browser for the next tune, and the `active` browser that owns the current session. Send `{"browser":"default"}` to follow the OS again. The service checks the HTTPS handler on each default tune. A selection applies on the next channel request, including a request for the current channel. If switching from a playing browser fails, its playback stays available. API selections are saved in `.antik-remote/state.sqlite3` and persist across service restarts, until the next API selection. An explicit `--browser` option at startup overrides the saved selection. Sending `default` is also saved, so it overrides `ANTIK_BROWSER` after a restart.

## Search, tune, and check playback

```sh
curl -sS -G "$API/v1/channels" -H "Authorization: Bearer $ANTIK_TOKEN" \
  --data-urlencode 'q=STV 1'

curl -sS -X PUT "$API/v1/playback/channel" -H "Authorization: Bearer $ANTIK_TOKEN" \
  -H 'Content-Type: application/json' -d '{"channel_id":"stv_1"}'

curl -sS "$API/v1/status" -H "Authorization: Bearer $ANTIK_TOKEN"
```

Search accepts channel names or IDs, ignores accents and case, and ranks exact matches first. Omit `q` to list all channels. Use the returned `id` to tune. For example, use `markiza` for Markíza. Browser commands are serialized. Allow at least 45 seconds for an individual tune request and extra time for the first WebDriver launch.

A successful tune or status response during playback looks like this.

```json
{
  "state": "playing",
  "selected_channel": {"id": "stv_1", "name": "Jednotka", "url": "https://webtv.sk/tv/stv_1"},
  "playing_channel": {"id": "stv_1", "name": "Jednotka", "url": "https://webtv.sk/tv/stv_1"},
  "volume": 35,
  "muted": false,
  "fullscreen": false,
  "timer": null
}
```

`GET /v1/status` samples the managed tab on every call. The channel route must match ANTIK's selected guide entry, and the same visible video must advance during the sample before `playing_channel` is populated. For paused or buffering video, the selection can still be present while `playing_channel` is null. If you change channels manually in that tab, subsequent requests read the new selection. Closing the browser leaves status idle. The next tune opens the selected browser.

| HTTP result | Meaning |
| --- | --- |
| 200 | Search or status succeeded, or the requested channel was observed playing |
| 401 | Missing or incorrect token |
| 404 | Unknown channel ID |
| 409 | Playback or a player control was unavailable |
| 422 | Invalid request body or query |
| 503 | Browser detection, launch, or control failed |
| 504 | The requested channel could not be confirmed playing before the deadline |

For 409 and 504, inspect `detail` for the reason or observed status. The interactive API client is available at [http://127.0.0.1:8787/docs](http://127.0.0.1:8787/docs) on the TV computer or through the SSH tunnel. Use its **Authorize** button and enter the token from `.antik-remote/token`. The OpenAPI schema is at `/openapi.json`.

## Player audio

Send one operation per `PATCH /v1/audio` request using the same bearer token as playback commands.

| Operation | JSON body |
| --- | --- |
| Set volume to 35% | `{"volume":35}` |
| Raise by 5 percentage points | `{"delta":5}` |
| Lower by 5 percentage points | `{"delta":-5}` |
| Mute | `{"muted":true}` |
| Unmute | `{"muted":false}` |

```sh
curl -sS -X PATCH "$API/v1/audio" -H "Authorization: Bearer $ANTIK_TOKEN" \
  -H 'Content-Type: application/json' -d '{"volume":35}'
```

The response contains the observed player settings, for example `{"volume":35,"muted":true}`. Mute preserves the level, and changing volume while muted sets the level used on unmute. Relative changes start from the player's current level and stop at 0 or 100. Each delta request applies once per call. If a response is lost, read status before retrying or set an absolute level.

Channel switches in the managed tab retain both settings. `GET /v1/status` reads them from the live player, including while paused. Both fields are `null` when there is no observable channel player.

## Player fullscreen

Tune to a channel first. Use `PUT /v1/fullscreen` with `{"enabled":true}` to enter or `{"enabled":false}` to exit. Repeating a request for the current state has no effect.

```sh
curl -sS -X PUT "$API/v1/fullscreen" -H "Authorization: Bearer $ANTIK_TOKEN" \
  -H 'Content-Type: application/json' -d '{"enabled":true}'
```

Both the command response and `GET /v1/status` report the observed `fullscreen` state. The field is `null` when there is no observable player. Channel changes use ANTIK's in-page guide when fullscreen is active so the video can stay fullscreen as the new stream loads.

## Sleep timer

```sh
curl -sS -X PUT "$API/v1/timer" -H "Authorization: Bearer $ANTIK_TOKEN" \
  -H 'Content-Type: application/json' -d '{"minutes":30}'

curl -sS -X DELETE "$API/v1/timer" -H "Authorization: Bearer $ANTIK_TOKEN"
```

The timer starts immediately and accepts positive durations in minutes, including fractions. Setting a new timer replaces the previous deadline. Channel switches keep the same deadline, and cancellation leaves playback running.

The set response and the `timer` field in `GET /v1/status` contain `expires_at` in UTC and `remaining_seconds` rounded up. The status shows `"timer": null` after cancellation or expiry. The deadline is saved locally across service restarts.

At expiry the service closes the managed playback tab and returns to idle. A browser command already in flight can finish before the tab closes. The next channel request can open a new playback tab.

## Refresh the catalog or run tests

```sh
uv run --locked refresh_channels.py
uv run --locked python -m unittest -v
```

Refreshes replace `channels.json` atomically. The API reads the updated catalog on the next request. If more than 10% of the previous channels disappear, the scraper keeps the existing catalog. Check ANTIK's guide and rerun with `--accept-large-removal` if the change is expected. The browser test uses installed Chrome and a generated video in a temporary profile.

## MCP server

`antik_mcp.py` exposes the API to AI agents through the Model Context Protocol. It is built on the official Python SDK, `mcp` 2.x, and is a thin HTTP client, so the API must already be running with `uv run --locked antik_api.py`. The MCP server does not start a browser.

Run it over stdio:

```sh
uv run --locked antik_mcp.py
```

Register it with Claude Code, replacing the path with the absolute project directory:

```sh
claude mcp add antik -- uv run --locked --directory /abs/path/AntikRemote antik_mcp.py
```

### OpenClaw

OpenClaw stores MCP servers under `mcp.servers` in its config ([OpenClaw docs](https://docs.openclaw.ai/tools/mcp)). Add an `antik` stdio entry through **Settings → MCP** in the Control UI or directly in the config, replacing the path with the absolute project directory:

```json5
{
  mcp: {
    servers: {
      antik: {
        command: "uv",
        args: ["run", "--locked", "--directory", "/abs/path/AntikRemote", "antik_mcp.py"],
        requestTimeoutMs: 70000,
      },
    },
  },
}
```

Check that the server answers with `openclaw mcp doctor antik --probe`. `play_channel` can take up to about 60 seconds, so keep `requestTimeoutMs` above that.

If OpenClaw runs on a different computer than the API, open the SSH tunnel from [Connect from another computer](#connect-from-another-computer) and set `ANTIK_URL` and `ANTIK_TOKEN` in the entry's `env`. OpenClaw advises storing sensitive environment values through its secret mechanisms rather than as literals in the config. Alternatively, launch the command over `ssh`.

Environment variables:

| Variable | Default | Meaning |
| --- | --- | --- |
| `ANTIK_URL` | `http://127.0.0.1:8787` | API base URL |
| `ANTIK_TOKEN` | contents of `.antik-remote/token` | Bearer token. The token is never returned or logged |

Configuration (set in the environment before starting a service; see `src/antik_remote/config.py`):

| Variable | Default | Meaning |
| --- | --- | --- |
| `ANTIK_API_PORT` | `8787` | API port, also used by the voice service |
| `ANTIK_LLM_PORT` | `8790` | Gemma command service port |
| `ANTIK_BRAVE_PORT` | `9222` | Brave remote-debugging port |
| `ANTIK_BRAVE_WAIT` | `15` | Seconds a Brave tune waits for the remote-debugging port. `0` disables the wait |
| `ANTIK_TOOLS_DIR` | `.antik-remote/tools` | Folder for transcribe.cpp and the Gemma environment |
| `ANTIK_TRANSCRIBE_CLI` | `<tools>/transcribe.cpp/build/bin/transcribe-cli`, else the legacy build | Path to transcribe-cli |
| `ANTIK_LLM_PYTHON` | `<tools>/llm-venv/bin/python`, else `~/llm-venv/bin/python` | Python of the Gemma service |

The tools are `list_channels`, `play_channel`, `get_status`, `set_volume`, `change_volume`, `set_muted`, `set_fullscreen`, `set_sleep_timer`, `cancel_sleep_timer`, `stop_playback`, `get_browser`, and `set_browser`. `stop_playback` is a workaround that sets a sleep timer of about 1.2 seconds because the API has no stop endpoint. `set_browser` saves the selection the same way as `PUT /v1/browser`, so it persists across API restarts.

Run the unit tests with:

```sh
uv run --locked python -m unittest -v tests/test_mcp.py
```

## Uninstall

Remove the autostart items, then delete the project folder:

```sh
scripts/install_autostart.sh --uninstall
rm -rf ~/AntikRemote
```

`--uninstall` stops and removes every `com.antik.remote.*` item. Delete the folder only when you no longer need the saved browser profiles and token.

## API stability

The `/v1` HTTP API changes only additively: new endpoints and new optional response fields may be added, but existing endpoints, fields and their meanings are not renamed, removed or changed within version 1.x. Breaking changes would require a new API version.
