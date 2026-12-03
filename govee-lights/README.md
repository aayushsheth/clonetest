# govee-lights

Control your Govee lights from your **laptop**, **Siri**, **Claude** (MCP), and your **music**. No Google Home needed.

| What | How |
|---|---|
| 🎵 Lights that react to music | `govee music pulse`: beat detection + bass punch, over local Wi-Fi (fast, no cloud) |
| 💿 Room matches the album cover | `govee album-art`: Spotify / Apple Music cover → dominant color, changes every song |
| 🗣️ "Hey Siri, party mode" | Siri Shortcuts call a tiny server on your laptop. See [docs/SIRI.md](docs/SIRI.md) |
| 🗣️ "Hey Siri, lights" → *"make it purple in the bedroom"* | One shortcut that understands phrases (`/say` endpoint) |
| 🌅 Wake-up sunrise | 15-min red→daylight fade, triggered by your iPhone alarm |
| 🤖 "Claude, set a cozy reading vibe" | MCP server for Claude Desktop / Claude Code |
| 🎬 Scenes | chill, focus, reading, sunset, movie, romance, night, gaming, party, rainbow, breathe, candle, sunrise |

## 1. Setup (5 minutes)

**In the Govee Home app:** open each light → ⚙️ settings → turn on **LAN Control**. (Most Wi-Fi Govee lights from 2021 on have it. Bluetooth-only lights don't.)

**On your laptop** (same Wi-Fi as the lights, Python 3.10+):

```bash
cd govee-lights
pip install -e '.[all]'          # or just `pip install -e .` for basic control
govee discover                   # finds lights and saves them
govee name 192.168.1.50 desk     # optional friendly names (use the IPs it printed)
govee name 192.168.1.51 bedroom
govee color purple               # 🎉
```

If `discover` finds nothing: check LAN Control is on, you're not on a guest network, and the firewall allows UDP 4001–4003. You can also point it at IPs directly: `govee config --scan-ip 192.168.1.50`.

**Optional cloud key** (for lights without LAN Control, or Siri while your laptop is off): Govee Home app → Profile → ⚙️ → *Apply for API Key* (emailed to you). Then:

```bash
govee config --api-key YOUR_KEY
govee cloud-sync                 # pulls names from the app; prints sku/device ids for Siri
```

## 2. Everyday commands

```bash
govee on / off
govee color teal | warm | 2700k | '#ff8800' | 255,136,0
govee brightness 30
govee -l bedroom scene movie     # -l targets lights whose name contains "bedroom"
govee scenes                     # list scenes + music modes
govee scene sunrise --minutes 20
govee say "dim to 20 percent"    # same phrase parser Siri uses
govee status
```

## 3. Music sync 🎵

```bash
govee audio-devices              # pick an input
govee music pulse                # or: spectrum | strobe | chill
govee music strobe --input "BlackHole 2ch"
```

| mode | feel |
|---|---|
| `pulse` | brightness punches with the kick; color jumps around the wheel each beat (best all-rounder) |
| `spectrum` | bass = red, mids = green, highs = blue: the color *is* the sound |
| `strobe` | every light flashes a different color on each beat, then fades (parties) |
| `chill` | slow color drift that breathes with loudness (background) |

**Audio source.** The laptop mic works out of the box and is great for parties (it hears the whole room). For a clean signal straight from Spotify/Apple Music on a Mac:

1. `brew install blackhole-2ch`
2. Open **Audio MIDI Setup** → **+** → *Create Multi-Output Device* → tick your speakers/headphones **and** BlackHole 2ch.
3. Set that Multi-Output device as the system output (menu bar 🔊).
4. `govee music pulse --input "BlackHole 2ch"`

Windows: enable *Stereo Mix*. Linux: use the *Monitor of …* source.

Music sync uses the LAN protocol (~15 updates/sec). The Govee cloud API is rate-limited (≈100 req/min), so it can't do this. The Govee Desktop app's own "DreamView" music mode is an alternative, but it isn't scriptable or Siri-triggerable.

## 4. Album-art lighting 💿

```bash
govee album-art
```

Polls Spotify or Apple Music (macOS) or any `playerctl` player (Linux) every 3 s. When the track changes, it extracts the most *vivid* color from the cover art and sets the room to it. Great as an "ambient" mode while you work.

## 5. Siri 🗣️

The full step-by-step walkthrough is in **[docs/SIRI.md](docs/SIRI.md)**. Short version:

```bash
govee serve        # prints http://192.168.1.20:8787 and a token
```

Then on your iPhone, make a Shortcut named **"Party mode"** with one action, *Get Contents of URL* →
`http://YOUR-MAC.local:8787/scene/party?token=YOUR_TOKEN`. Say "Hey Siri, party mode." Done.
Run the server permanently with the LaunchAgent in docs/SIRI.md so it's always ready.

## 6. Claude (MCP) 🤖

`~/Library/Application Support/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "govee-lights": { "command": "govee-mcp-lights" }
  }
}
```

(Use the full path from `which govee-mcp-lights` if Claude can't find it.) For Claude Code: `claude mcp add govee-lights -- govee-mcp-lights`.

Tools: `list_lights`, `power`, `set_color`, `set_brightness`, `list_scenes`, `set_scene`, `start_music_sync`, `start_album_art_sync`, `stop_effects`, `do`. Then ask things like *"give me a sunset vibe in the bedroom and start music sync on the desk light."*

**Other Govee MCP servers** (I looked at what's out there):
- [evefromwayback/govee-mcp](https://github.com/evefromwayback/govee-mcp): LAN-first with cloud fallback, groups, and **Govee's built-in cloud scenes** (the app's preset effects). Good complement if you want those presets; it doesn't do music sync or Siri.
- [danjam/mcp-govee](https://glama.ai/mcp/servers/scl7si0utb) (Node) and [mathd/govee_mcp_server](https://mcp.so/servers/govee_mcp_server) (cloud-only: on/off, color, brightness; last pushed Apr 2025).

This project adds music sync, album-art mode, animated scenes and the Siri bridge on top of the basics.

## How it works

```
 iPhone / HomePod / Mac Siri ──HTTP──▶ govee serve ─┐
 Claude ──MCP (stdio)──▶ govee-mcp-lights ──────────┼──▶ UDP :4003 (LAN, ~ms) ──▶ lights
 Terminal ──▶ govee ...  ───────────────────────────┘     cloud API (fallback)  ──▶ lights
 Mic / BlackHole ──FFT + beat detection──▶ music sync
```

- `goveelights/lan.py`: Govee LAN protocol (scan on 239.255.255.250:4001, replies on :4002, commands on :4003)
- `goveelights/cloud.py`: Govee Developer API v2 (`openapi.api.govee.com/router/api/v1`)
- `goveelights/music.py`: auto-gain FFT analyzer, beat detector, 4 visual modes
- `goveelights/nowplaying.py`: album art → vivid dominant color
- `goveelights/scenes.py`, `actions.py` (incl. the phrase parser), `server.py`, `mcp_server.py`, `cli.py`

Tests run against a fake Govee light that speaks the LAN protocol: `pip install -e '.[all,test]' && pytest`.

**Security:** the Govee LAN protocol has no authentication; anything on your Wi-Fi can control the lights. The Siri server requires a token. Keep it on your home network and don't port-forward it. Rotate the token with `govee config --new-token`.
