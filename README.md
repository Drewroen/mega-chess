# Mega Chess

One chess game runs at all times. Anyone who opens the site joins it.

## Rules

- **No landing page.** Opening the site drops you straight into the game as `Guest000000`-style name.
- **Teams.** A joining player goes to whichever team (White/Black) has fewer players; when the teams are tied, players alternate away from the last join.
- **Turns.** Every turn the side to move gets a 5-second window. Each player on that team may submit one move, and can change it until the window closes.
- **Resolution.** When the window closes, one submitted move is picked by weighted random: every human vote is worth 4 tickets, every bot vote 1 (25% of a person).
- **Bots.** Any side with fewer than 5 human players gets 5 bots, named `Guest######` like everyone else, and they count toward that team's player total in the state (`teams`). They are mixed strength: one 800, two 1000, one 1200 and one 1500 Elo bot (`engine.BOT_PROFILES` — search depth, quiescence length, root noise and sampling temperature per level; the engine is flat material + piece-square alpha-beta). Each bot picks its own move every turn and its vote is worth 25% of a human's.
- **Nobody to vote** (bots disabled, or the engine has nothing): a small built-in engine plays a move, so the game never stalls.
- **Basic chess** otherwise: full legal-move rules (castling, en passant, check/checkmate/stalemate/draws) via `python-chess`. Promoting pawns ask the mover which piece to become (queen if none is sent).
- **Game over**: the result is shown for 8 seconds, then the board resets and the same teams play on.

## Layout

```
backend/    FastAPI + WebSocket game server (Python 3.12, python-chess)
frontend/   React 19 + Vite board UI (look borrowed from rechess.club)
Dockerfile  backend image for Fly.io
fly.toml    Fly.io app config (one always-on shared-cpu-1x/256MB machine)
```

## Wire protocol (`/ws`)

Server sends `{"type":"state", ...}` on every change (join/leave, move submitted, move played, turn start):

- `you`: `{id, name, color}`
- `board`: 8x8 matrix, `row 0 = rank 8`, `col 0 = file a`; entries `{type, color}` or `null`
- `turn`, `in_check`, `check_square`, `history` (SAN), `game_over`, `result`, `outcome` (`{kind: "win"|"stalemate"|"draw", winner: "white"|"black"|null}` or `null`)
- `last_move`: `{from, to, san, by, by_id, same_count, yours}` — `by`/`by_id` is the randomly picked submitter (`null` if nobody submitted), `same_count` is how many players submitted that exact move, `yours` says whether it was your move too
- `legal_moves`: `{"row,col": [[row,col], ...]}` — only populated when it is your team's turn
- `submitted`: your own pending move `{from, to, promotion}` or `null` (`promotion` is a piece name on a promotion move, else `null`)
- `submission_counts`, `teams`, `deadline` (epoch ms), `turn_seconds`, `reset_deadline`

Client sends `{"type":"move","from":[row,col],"to":[row,col],"promotion":"queen|rook|bishop|knight"}`, `{"type":"premove",...}` (same shape, `promotion` optional and queened if omitted) (a move queued for your next turn while the opponent is on move) or `{"type":"set_name","name":"..."}` (max 20 chars, remembered per pid). Errors come back as `{"type":"error","message":"..."}`.

Premoves: while waiting, the state carries `premove_moves` (pseudo-legal targets for your own pieces) and your queued `premove`. At the start of your team's turn every queued premove is validated with the real move generator: legal ones become that player's normal submission (changeable during the window), illegal ones are dropped.

Players connect with no name: the server assigns `Guest` + 6 random digits that no current player is using (pass `?name=...` to override, handy for tests). The web client sends a stable `?pid=` (kept in localStorage) and the server remembers that id's team and display name, so a disconnected player who reconnects lands back on the same team with the same name; unknown ids are balanced normally.

## Local dev

```bash
# backend (port 8080)
cd backend && uv sync && uv run uvicorn main:app --reload --port 8080

# frontend (port 5173)
cd frontend && npm install && npm run dev
```

Tests: `cd backend && uv run pytest`

Useful env vars: `TURN_SECONDS` (default 5), `RESET_SECONDS` (default 8).

## Deploy

- **Backend → Fly.io**: `flyctl launch --no-deploy` (once, to create the app; keep the name `mega-chess`), then `flyctl deploy --remote-only`. Put a deploy token in the repo secret `FLY_API_TOKEN` for CI. Keep it to a single machine — the game loop lives in the process, and `fly.toml` disables auto-stop so it never sleeps.
- **Frontend → GitHub Pages**: the workflow builds `frontend/` and publishes it. Set repo variable `VITE_BACKEND_URL` to the Fly host (e.g. `mega-chess.fly.dev`).
