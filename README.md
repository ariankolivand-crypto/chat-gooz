# CHAT GOOZ

Persian RTL admin dashboard foundation for a Gap Messenger bot, deployable on Render.

## Current implementation
- Password-protected admin panel (owner password from environment)
- SQLite event log and basic dashboard statistics
- Webhook receiver at `POST /webhook` that safely records incoming JSON events without assuming undocumented payload fields
- Settings storage, member/event views, and responsive dark RTL UI
- Render Blueprint and health endpoint

## Deploy on Render
1. Create a Render **Web Service** from this repository.
2. Render can use the included `render.yaml`.
3. Set `ADMIN_PASSWORD` to a strong unique password.
4. Set `GAP_BOT_TOKEN` in Render Environment only. Never commit the token to GitHub.
5. Deploy, then check `/health`.

## Gap integration status
The official developer documentation endpoint was not reachable during preparation. The publicly available GapSharp SDK example is an archived, unofficial sample and explicitly warns that some Gap operations may not work consistently. It documents webhook-style POST handling and sending text, but does not establish support for the extensive group moderation/member/permission controls shown in the requested dashboard.

Therefore this version does **not** pretend to delete messages, ban users, mute members, enumerate group members, or change group locks. Those controls require verified current Gap Bot API methods and permissions. The webhook stores incoming payloads for inspection so the exact live schema can be integrated safely next.

## Environment variables
- `ADMIN_PASSWORD` — required to log into the panel
- `SECRET_KEY` — session signing secret (Render Blueprint generates one)
- `GAP_BOT_TOKEN` — reserved for the verified Gap API adapter; do not expose it
- `DATABASE_PATH` — optional SQLite path

## Local run
```bash
pip install -r requirements.txt
ADMIN_PASSWORD=change-me python app.py
```
