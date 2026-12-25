"""Mega Chess backend: one shared game, two teams, 5-second 5-way move windows.

Rules implemented here:
  * Exactly one game runs at all times; when it ends the board resets.
  * A joining player is put on the team with fewer players; on a tie, teams
    alternate starting with White. A client that reconnects with the same
    ?pid= keeps the team it had before.
  * At the start of every turn the side to move gets TURN_SECONDS. Every player
    on that team may submit one move (last submission wins). When the window
    closes, one submitted move is picked at random and played. If nobody on that
    team submitted (or the team is empty), a random legal move is played.
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import time
import uuid
from contextlib import asynccontextmanager, suppress
from typing import Any, Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

import engine
from game import PROMOTION_BY_NAME, MegaChess, to_rc

TURN_SECONDS = float(os.environ.get("TURN_SECONDS", "5"))
RESET_SECONDS = float(os.environ.get("RESET_SECONDS", "8"))
MAX_NAME_LEN = 20
MAX_PID_LEN = 64
MAX_REMEMBERED_PIDS = 1000
BOTS_ENABLED = os.environ.get("BOTS_ENABLED", "1") != "0"
BOT_START_BELOW = 5  # a side with fewer human players than this gets bots
BOTS_PER_SIDE = 5
HUMAN_TICKETS = 4  # a human vote is 4 tickets, a bot vote 1: bots count 25% of a person
BOT_TICKETS = 1


def clean_name(raw: Optional[str]) -> str:
    return " ".join((raw or "").split())[:MAX_NAME_LEN].strip()


class Player:
    def __init__(
        self,
        pid: str,
        name: str,
        color: str,
        ws: Any,
        client_id: Optional[str] = None,
        is_bot: bool = False,
        elo: Optional[int] = None,
    ) -> None:
        self.id = pid
        self.name = name
        self.color = color  # "white" | "black"
        self.ws = ws
        self.client_id = client_id  # stable ?pid= from the browser, if any
        self.is_bot = is_bot
        self.elo = elo  # bots only: their strength level


class Room:
    def __init__(
        self,
        turn_seconds: float = TURN_SECONDS,
        reset_seconds: float = RESET_SECONDS,
        bots: bool = BOTS_ENABLED,
    ) -> None:
        self.turn_seconds = turn_seconds
        self.reset_seconds = reset_seconds
        self.bots_enabled = bots
        self.bots: dict[str, list[Player]] = {"white": [], "black": []}  # filler voters, not players
        self.players: dict[str, Player] = {}
        self.game = MegaChess()
        self.submissions: dict[str, tuple[list[int], list[int], Optional[str]]] = {}
        self.last_join_color = "black"  # ties alternate away from whoever joined last
        self.deadline = time.time() + turn_seconds
        self.last_move_by: Optional[str] = None  # player name, or None for an auto move
        self.last_move_by_id: Optional[str] = None
        self.last_move_same_ids: set[str] = set()  # submitters whose move was the one played
        self.reset_at: Optional[float] = None  # epoch seconds when the next game starts
        self.identities: dict[str, dict[str, str]] = {}  # ?pid= -> {color, name} kept across reconnects
        self.premoves: dict[str, tuple[list[int], list[int], Optional[str]]] = {}  # queued while waiting, applied at turn start

    # ---- players ----
    def _team_sizes(self) -> tuple[int, int]:
        white = sum(1 for p in self.players.values() if p.color == "white")
        return white, len(self.players) - white

    def next_team(self) -> str:
        white, black = self._team_sizes()
        if white != black:
            return "white" if white < black else "black"
        return "white" if self.last_join_color == "black" else "black"

    def guest_name(self, taken_extra: Optional[set[str]] = None) -> str:
        """Guest + 6 random digits that nobody (players or bots) is using."""
        taken = {p.name for p in self.players.values()} | (taken_extra or set())
        while True:
            name = f"Guest{random.randint(100000, 999999)}"
            if name not in taken:
                return name

    def add_player(self, ws: Any, name: Optional[str], client_id: Optional[str] = None) -> Player:
        pid = " ".join((client_id or "").split())[:MAX_PID_LEN] or None
        known = self.identities.get(pid, {}) if pid else {}
        color = known.get("color") or self.next_team()
        display = clean_name(name) or known.get("name") or self.guest_name()
        player = Player(uuid.uuid4().hex[:8], display, color, ws, pid)
        self.players[player.id] = player
        self.last_join_color = color
        if pid:
            self._remember(pid, color=color, name=display)
        return player

    def _remember(self, pid: str, **fields: str) -> None:
        if pid not in self.identities and len(self.identities) >= MAX_REMEMBERED_PIDS:
            self.identities.pop(next(iter(self.identities)))  # forget the oldest client
        self.identities.setdefault(pid, {}).update(fields)

    def set_name(self, player: Player, raw_name: Optional[str]) -> None:
        name = clean_name(raw_name)
        if not name:
            raise ValueError("Pick a name with at least one character.")
        player.name = name
        if player.client_id:
            self._remember(player.client_id, name=name)

    def remove_player(self, pid: str) -> None:
        self.players.pop(pid, None)
        self.submissions.pop(pid, None)
        self.premoves.pop(pid, None)

    # ---- moves ----
    def submit_move(
        self, player: Player, from_rc: list[int], to_rc: list[int], promotion: Optional[str] = None
    ) -> None:
        """Record this player's move for the open window. Raises ValueError with a user-facing reason."""
        if self.game.is_over():
            raise ValueError("This game is over — the next one starts in a moment.")
        if self.game.turn != player.color:
            raise ValueError(f"It is {self.game.turn.capitalize()}'s turn, not yours.")
        if promotion is not None and promotion not in PROMOTION_BY_NAME:
            raise ValueError("Unknown promotion piece.")
        if self.game.resolve(from_rc, to_rc, promotion) is None:
            raise ValueError("Illegal move.")
        self.submissions[player.id] = (from_rc, to_rc, promotion)

    def set_premove(
        self, player: Player, from_rc: list[int], to_rc: list[int], promotion: Optional[str] = None
    ) -> None:
        """Queue a move for your next turn. Only checked lightly now; applied at turn start if legal."""
        if self.game.is_over():
            raise ValueError("This game is over — the next one starts in a moment.")
        if self.game.turn == player.color:
            raise ValueError("It's your turn — pick the move directly.")
        if promotion is not None and promotion not in PROMOTION_BY_NAME:
            raise ValueError("Unknown promotion piece.")
        allowed = self.game.waiting_moves().get(f"{from_rc[0]},{from_rc[1]}", [])
        if to_rc not in allowed:
            raise ValueError("That move is not possible right now.")
        self.premoves[player.id] = (from_rc, to_rc, promotion)

    def apply_premoves(self) -> None:
        """Turn start: legal queued premoves become submissions, the rest are dropped."""
        side = self.game.turn
        for p in list(self.players.values()):
            if p.color != side or p.id not in self.premoves:
                continue
            from_rc, to_rc, promotion = self.premoves.pop(p.id)
            if self.game.resolve(from_rc, to_rc, promotion) is not None:
                self.submissions[p.id] = (from_rc, to_rc, promotion)

    # ---- bots ----
    def team(self, color: str) -> list[Player]:
        """Everyone on a side, bots included: humans first, then the bots."""
        humans = [p for p in self.players.values() if p.color == color]
        return humans + list(self.bots.get(color, []))

    def sync_bots(self) -> None:
        """Keep 5 bots on any side with fewer than 5 human players, none otherwise."""
        for side in ("white", "black"):
            humans = sum(1 for p in self.players.values() if p.color == side)
            if self.bots_enabled and humans < BOT_START_BELOW:
                if not self.bots[side]:
                    self.bots[side] = [
                        self._new_bot(side, level) for level in engine.BOT_LEVELS[:BOTS_PER_SIDE]
                    ]
            else:
                self.bots[side] = []

    def _new_bot(self, color: str, elo: int) -> Player:
        taken = {b.name for bs in self.bots.values() for b in bs}
        return Player(uuid.uuid4().hex[:8], self.guest_name(taken), color, None, None, is_bot=True, elo=elo)

    def _bot_moves(self, side: str) -> list[tuple[Player, Any]]:
        bots = self.bots.get(side, [])
        if not bots:
            return []
        # bots that search the same way share one search
        cache: dict[tuple[int, int], list[tuple[int, Any]]] = {}
        out = []
        for bot in bots:
            profile = engine.BOT_PROFILES.get(bot.elo or 1000, engine.BOT_PROFILES[1000])
            key = (profile["depth"], profile["quiesce"])
            if key not in cache:
                cache[key] = engine.scored_moves(
                    self.game.board, depth=profile["depth"], noise=0, quiesce_plies=profile["quiesce"]
                )
            scored = cache[key]
            if not scored:
                continue
            move = engine.sample_move(
                self.game.board, scored, temperature=profile["temperature"], noise=profile["noise"]
            )
            if move is not None:
                out.append((bot, move))
        return out

    def resolve_turn(self) -> None:
        """Close the window: play one submitted move (weighted pick), or the engine's if none.

        Humans get 4 tickets, bots 1, so a bot vote is worth 25% of a player's.
        """
        side = self.game.turn
        self.sync_bots()
        submitters = [p for p in self.players.values() if p.color == side and p.id in self.submissions]
        tickets: list[tuple[Player, Any]] = [(p, None) for p in submitters for _ in range(HUMAN_TICKETS)]
        tickets += self._bot_moves(side)
        if tickets:
            picker, bot_move = random.choice(tickets)
            if picker.is_bot:
                move = bot_move
            else:
                from_rc, to_rc, promotion = self.submissions[picker.id]
                move = self.game.resolve(from_rc, to_rc, promotion)
            self.last_move_by = picker.name
            self.last_move_by_id = picker.id
            self.last_move_same_ids = {
                p.id for p in submitters if self.game.resolve(*self.submissions[p.id]) == move
            }
        else:
            move = self.game.auto_move()
            self.last_move_by = None
            self.last_move_by_id = None
            self.last_move_same_ids = set()
        assert move is not None
        self.game.apply(move)
        self.submissions = {}

    # ---- wire ----
    def snapshot(self, player: Player) -> dict[str, Any]:
        g = self.game
        self.sync_bots()  # keep the team lists (and their counts) current
        mine = self.submissions.get(player.id)
        last = None
        if g.last_move is not None:
            last = {
                "from": list(to_rc(g.last_move.from_square)),
                "to": list(to_rc(g.last_move.to_square)),
                "san": g.moves[-1] if g.moves else None,
                "by": self.last_move_by,
                "by_id": self.last_move_by_id,
                "same_count": len(self.last_move_same_ids),
                "yours": player.id in self.last_move_same_ids,
            }
        my_turn = player.color == g.turn and not g.is_over()
        premove = self.premoves.get(player.id)
        return {
            "type": "state",
            "you": {"id": player.id, "name": player.name, "color": player.color},
            "board": g.board_matrix(),
            "turn": g.turn,
            "teams": {
                color: [{"id": p.id, "name": p.name} for p in self.team(color)]
                for color in ("white", "black")
            },
            "legal_moves": g.legal_moves() if my_turn else {},
            "submitted": {"from": mine[0], "to": mine[1], "promotion": mine[2]} if mine else None,
            "premove": {"from": premove[0], "to": premove[1], "promotion": premove[2]} if premove else None,
            "premove_moves": {} if my_turn or g.is_over() else g.waiting_moves(),
            "submission_counts": {
                color: sum(1 for p in self.players.values() if p.color == color and p.id in self.submissions)
                for color in ("white", "black")
            },
            "last_move": last,
            "in_check": g.board.is_check(),
            "check_square": g.check_square(),
            "history": g.moves,
            "deadline": int(self.deadline * 1000),
            "turn_seconds": self.turn_seconds,
            "reset_seconds": self.reset_seconds,
            "game_over": g.is_over(),
            "outcome": g.outcome(),
            "result": g.result_text(),
            "reset_deadline": int(self.reset_at * 1000) if self.reset_at else None,
        }

    async def broadcast(self) -> None:
        dead: list[Player] = []
        for p in list(self.players.values()):
            try:
                await p.ws.send_text(json.dumps(self.snapshot(p)))
            except Exception:
                dead.append(p)
        for p in dead:
            self.remove_player(p.id)

    # ---- game loop ----
    async def run(self) -> None:
        while True:
            self.submissions = {}
            self.apply_premoves()
            self.deadline = time.time() + self.turn_seconds
            await self.broadcast()
            await asyncio.sleep(self.turn_seconds)
            self.resolve_turn()
            if self.game.is_over():
                self.reset_at = time.time() + self.reset_seconds
            await self.broadcast()
            if self.game.is_over():
                await asyncio.sleep(self.reset_seconds)
                self.game = MegaChess()
                self.last_move_by = None
                self.last_move_by_id = None
                self.last_move_same_ids = set()
                self.reset_at = None


room = Room()


@asynccontextmanager
async def lifespan(_: FastAPI):
    task = asyncio.create_task(room.run())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="mega-chess", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health() -> dict[str, Any]:
    return {"ok": True, "players": len(room.players), "turn": room.game.turn, "game_over": room.game.is_over()}


@app.websocket("/ws")
async def ws_endpoint(websocket: WebSocket) -> None:
    await websocket.accept()
    player = room.add_player(
        websocket,
        websocket.query_params.get("name"),
        websocket.query_params.get("pid"),
    )
    await room.broadcast()
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if not isinstance(msg, dict):
                continue
            if msg.get("type") == "set_name":
                try:
                    room.set_name(player, msg.get("name"))
                except ValueError as exc:
                    await websocket.send_text(json.dumps({"type": "error", "message": str(exc)}))
                else:
                    await room.broadcast()
                continue
            if msg.get("type") not in ("move", "premove"):
                continue
            try:
                from_rc = [int(v) for v in msg["from"]]
                to_rc = [int(v) for v in msg["to"]]
                promotion = msg.get("promotion")
                if len(from_rc) != 2 or len(to_rc) != 2 or not (promotion is None or isinstance(promotion, str)):
                    raise ValueError
            except Exception:
                await websocket.send_text(json.dumps({"type": "error", "message": "Malformed move."}))
                continue
            try:
                if msg.get("type") == "premove":
                    room.set_premove(player, from_rc, to_rc, promotion)
                else:
                    room.submit_move(player, from_rc, to_rc, promotion)
            except ValueError as exc:
                await websocket.send_text(json.dumps({"type": "error", "message": str(exc)}))
            else:
                await room.broadcast()
    except WebSocketDisconnect:
        pass
    finally:
        room.remove_player(player.id)
        await room.broadcast()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))
