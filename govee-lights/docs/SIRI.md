# Siri + Govee (no Google Home needed)

There are four ways to use Siri. Most people want **A**, plus **D** if your lights support Matter.

| | Route | Works when | Gets you |
|---|---|---|---|
| **A** | Siri → Shortcut → `govee serve` on your Mac | Mac awake + same Wi-Fi | **everything**: scenes, music sync, album art, "make it purple" phrases |
| **B** | Siri on the Mac → Shortcut → `govee` command | Using the Mac | same as A, nothing to host |
| **C** | Siri → Shortcut → Govee cloud API | anywhere, Mac off | on/off, color, brightness |
| **D** | Apple Home via **Matter** | always | native "Hey Siri, bedroom lights purple", Home automations |

> **Check Matter first (route D).** Many newer Govee lights support Matter. If yours do: Govee Home app → device → settings → *Matter* (or look for a Matter QR code on the box/device) → add it in Apple's **Home** app. Siri then controls basic on/off/color/brightness natively with zero setup. Use routes A–C on top for the fun stuff (music, scenes, album art). For non-Matter lights, [Homebridge](https://homebridge.io) + the `homebridge-govee` plugin is the other way into Apple Home.

---

## A. Siri → your laptop (recommended)

### 1. Start the server

```bash
govee serve
# Govee lights server on http://192.168.1.20:8787  (also http://my-macbook.local:8787)
# Token: Xy3...
```

Note the **`.local` address** (it survives IP changes) and the **token**. Test it in your phone's browser:
`http://my-macbook.local:8787/scene/party?token=Xy3...`

### 2. Make it always-on (macOS LaunchAgent)

Save as `~/Library/LaunchAgents/com.goveelights.server.plist`. Replace the path with the output of `which govee`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.goveelights.server</string>
  <key>ProgramArguments</key>
  <array>
    <string>/Users/YOU/.local/bin/govee</string>
    <string>serve</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>/tmp/goveelights.log</string>
  <key>StandardErrorPath</key><string>/tmp/goveelights.log</string>
</dict>
</plist>
```

```bash
launchctl load ~/Library/LaunchAgents/com.goveelights.server.plist
```

Notes:
- The server only answers while the Mac is awake. On a desktop or a plugged-in MacBook: System Settings → Battery/Energy → *Prevent automatic sleeping when the display is off*.
- Music sync from the background server needs microphone permission. If macOS doesn't prompt you, run `govee music` once from Terminal and allow it there; if the background server still can't hear anything, check System Settings → Privacy & Security → Microphone.
- First time a Shortcut calls the Mac, iOS asks to allow **Local Network** access for Shortcuts. Say yes.

### 3. Build the Shortcuts (iPhone → Shortcuts app → +)

Each Shortcut's **name is what you say to Siri**.

**"Party mode"**
1. Add action **Get Contents of URL**
2. URL: `http://my-macbook.local:8787/scene/party?token=YOUR_TOKEN`

That's the whole shortcut. Siri reads the reply out loud ("Scene 'party' running").

Make more by changing the path:

| Shortcut name ("Hey Siri, …") | URL path |
|---|---|
| Lights on / Lights off | `/on`, `/off` |
| Sync the lights | `/music/pulse` (or `/music/strobe`, `/music/spectrum`, `/music/chill`) |
| Album colors | `/album-art` |
| Movie time | `/scene/movie` |
| Focus lights | `/scene/focus` |
| Chill lights | `/scene/chill` |
| Stop the lights | `/stop` |
| Bedroom purple | `/color/purple?light=bedroom&token=…` |

(Remember `?token=…`; if the path already has a `?`, use `&token=…`.)

**The one-shortcut-for-everything version: "Lights"**
1. **Dictate Text** (or *Ask for Input*, prompt "What should the lights do?")
2. **URL Encode**: *Dictated Text*
3. **Get Contents of URL**: `http://my-macbook.local:8787/say?token=YOUR_TOKEN&text=` then insert the *URL Encoded Text* variable at the end
4. **Speak Text**: *Contents of URL*

"Hey Siri, lights" → *"make it purple in the bedroom"* / *"party mode"* / *"sync to the music"* / *"dim to 20 percent"* / *"movie time"* / *"turn off"* / *"stop"*.

These Shortcuts sync over iCloud, so the same phrases work on your **Mac, iPad, Apple Watch and HomePod** (HomePod needs *Personal Requests* turned on).

### 4. Automations (Shortcuts → Automation tab → set to *Run Immediately*)

| Trigger | Call | Why it's nice |
|---|---|---|
| Time of day = 15 min before your alarm | `/scene/sunrise` | wake up to a sunrise |
| Alarm is stopped | `/scene/focus` | bright daylight to get you going |
| Focus: **Work** turns on | `/scene/focus` | lights follow your Focus mode |
| Focus: **Sleep** turns on | `/scene/night` | amber nightlight at bedtime |
| App: **Spotify** is opened | `/album-art` | room follows your music |
| Arrive home | `/on` | lights on as you walk in |
| Charger connected after 11pm | `/off` | phone on charger = lights out |

---

## B. Siri on the Mac directly

macOS Shortcuts can run a shell script. New Shortcut → **Run Shell Script**:

```bash
curl -s "http://localhost:8787/scene/party?token=YOUR_TOKEN"
```

Calling the local server (instead of `govee scene party`) means animated scenes and music sync keep running in the background after the shortcut finishes. One-shot commands like `govee color purple` also work directly: use the full path from `which govee`.

---

## C. Siri → Govee cloud (works away from home / Mac off)

Get an API key (Govee Home → Profile → ⚙️ → *Apply for API Key*), then run `govee config --api-key KEY && govee cloud-sync` to print each light's `sku` and `device`.

Shortcut action **Get Contents of URL**:
- URL: `https://openapi.api.govee.com/router/api/v1/device/control`
- Method: **POST**
- Headers: `Govee-API-Key` = your key, `Content-Type` = `application/json`
- Request Body: **JSON**:

| Key | Type | Value |
|---|---|---|
| requestId | Text | `siri` |
| payload | Dictionary | ↓ |
| payload → sku | Text | e.g. `H6159` |
| payload → device | Text | e.g. `AA:BB:CC:DD:EE:FF:00:11` |
| payload → capability | Dictionary | ↓ |
| capability → type | Text | see below |
| capability → instance | Text | see below |
| capability → value | Number | see below |

| Want | type | instance | value |
|---|---|---|---|
| on / off | `devices.capabilities.on_off` | `powerSwitch` | `1` / `0` |
| brightness | `devices.capabilities.range` | `brightness` | `1`–`100` |
| color | `devices.capabilities.color_setting` | `colorRgb` | R×65536 + G×256 + B (purple `9175295`, teal `51360`, sunset `16734730`) |
| white temp | `devices.capabilities.color_setting` | `colorTemperatureK` | e.g. `2700` |

The cloud API is limited to roughly 100 requests/minute and 10,000/day, which is plenty for Siri but too slow for music sync.
