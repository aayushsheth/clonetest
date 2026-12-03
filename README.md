# clonetest: your texting twin

A phone number that texts exactly like you. Friends iMessage your Linq number, and a Claude
model replies in your voice. It learns from your real iMessage history: your length, caps,
slang, emoji, and how you talk to each specific friend.

## How it works

1. **Export:** `export_imessages.py` reads `~/Library/Messages/chat.db` on your Mac and writes
   `data/messages.jsonl`.
2. **Profile:** `build_profile.py` turns your history into thousands of *(what they said → what you
   replied)* examples, measures your style (stats), and has Claude write a style guide
   (`data/persona.md`) that you can edit.
3. **Reply:** for each incoming text, the twin gets your style guide, ~80 fixed real examples
   (cached), your **most similar past replies** to what was just said, and your **recent real
   texts with that same person** (matched by phone number). Claude then writes the next text or
   texts as JSON. Replies can be split into several bubbles or left on read.
4. **Linq:** `server.py` receives Linq webhooks. It waits for the friend to finish a burst of
   texts, marks the chat read, shows the typing indicator, and sends each bubble with
   human-like delays.

Everything in `data/` is private and git-ignored.

## Setup

### 1. Export your messages (on your Mac)

```bash
git clone <this repo> && cd clonetest
python3 export_imessages.py --since 2022-01-01      # add --include-groups if you want
```
Your terminal needs **Full Disk Access** (System Settings → Privacy & Security → Full Disk Access).

### 2. Build your profile

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # set TWIN_NAME, keys
ant auth login                  # or set ANTHROPIC_API_KEY in .env
python build_profile.py
```
Then **read `data/persona.md`** and fix anything that's off. Fill in `data/about_me.md` with
facts the twin is allowed to use. Optionally add `data/contacts.json` (`{"+14155551234": "Jake"}`)
so it knows who it's talking to.

### 3. Test it before your friends do

```bash
python chat.py                         # text it as a stranger
python chat.py --as +14155551234       # pretend to be a specific friend
python blind_test.py --n 20            # pick which reply was really yours
```
On `blind_test.py`, ~50% correct means the twin is indistinguishable from you. If you can
always tell, edit `persona.md` (it's the biggest lever) and run the test again.

### 4. Go live on your Linq number

The server must be reachable over HTTPS 24/7. Any of these work:
- **Railway / Render / Fly.io:** deploy the `Dockerfile` and mount `data/` as a volume, or bake it in.
  Keep the repo private if you bake it in.
- **Your Mac:** `uvicorn server:app --port 8000` plus `ngrok http 8000`. This only works while the Mac is awake.

```bash
python setup_webhook.py https://your-server.example.com   # prints LINQ_WEBHOOK_SECRET
# put LINQ_API_KEY + LINQ_WEBHOOK_SECRET in the server's env, restart
```

Set `ALLOWED_HANDLES` to your friends' numbers so random people can't run up your bill.

## Settings (`.env`)

| Var | Default | What it does |
|---|---|---|
| `TWIN_NAME` | `me` | Your first name, used in the prompt |
| `TWIN_MODEL` | `claude-opus-5-5` | Model |
| `TWIN_EFFORT` | `low` | Thinking effort; `low` is fast and fine for texting |
| `ALLOWED_HANDLES` | *(anyone)* | Comma-separated numbers that get replies |
| `RESPOND_IN_GROUPS` | `false` | Reply in group chats |
| `DEBOUNCE_SECONDS` | `6` | How long to wait for a friend to stop sending before replying |
| `MIN_REPLY_DELAY` / `MAX_REPLY_DELAY` | `2` / `15` | Random pause before it starts "typing" |
| `TYPING_CHARS_PER_SEC` | `7` | How fast it "types" each bubble |

## Built-in guardrails

- If a friend sincerely asks whether it's a bot, it says it's your AI twin, in your voice.
- It won't make plans, promises or money commitments for the real you, and it won't make up
  facts about your life beyond `about_me.md`.
- "stop" opts a number out, and "start" opts it back in. Linq enforces this too.
- Webhook signatures are verified and duplicate deliveries are ignored.

## Tests

```bash
pytest -q
```
