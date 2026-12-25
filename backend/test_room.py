import asyncio
import json
import re

import chess
import pytest
from fastapi.testclient import TestClient

import main
from main import Room

E2 = [6, 4]
E4 = [4, 4]
D2 = [6, 3]
D4 = [4, 3]


class FakeWS:
    def __init__(self):
        self.sent = []

    async def send_text(self, text):
        self.sent.append(json.loads(text))


def join(room, name):
    ws = FakeWS()
    return room.add_player(ws, name), ws


def test_reconnecting_client_keeps_its_team():
    room = Room()
    a = room.add_player(FakeWS(), None, "cli-1")  # first in -> white
    room.add_player(FakeWS(), None, "cli-2")  # black
    assert a.color == "white"
    room.remove_player(a.id)
    # while cli-1 is away, someone else takes the open white seat
    assert room.add_player(FakeWS(), None, "cli-3").color == "white"
    # black now has fewer players, but cli-1 still comes back to white
    assert room.add_player(FakeWS(), None, "cli-1").color == "white"


def test_set_name_updates_player_and_is_remembered():
    room = Room()
    a = room.add_player(FakeWS(), None, "cli-1")
    old = a.name
    room.set_name(a, "  Drew  ")
    assert a.name == "Drew"
    assert room.snapshot(a)["you"]["name"] == "Drew"
    assert room.identities["cli-1"] == {"color": "white", "name": "Drew"}
    # reconnect with the same client id: same team and same name
    room.remove_player(a.id)
    back = room.add_player(FakeWS(), None, "cli-1")
    assert back.color == "white" and back.name == "Drew" and back.name != old
    with pytest.raises(ValueError):
        room.set_name(a, "   ")
    assert a.name == "Drew"


def test_explicit_name_param_overrides_remembered_name():
    room = Room()
    a = room.add_player(FakeWS(), None, "cli-1")
    room.set_name(a, "Drew")
    room.remove_player(a.id)
    assert room.add_player(FakeWS(), "Alice", "cli-1").name == "Alice"


def test_unknown_client_id_is_balanced_normally():
    room = Room()
    assert room.add_player(FakeWS(), None, "cli-1").color == "white"
    assert room.add_player(FakeWS(), None, "cli-2").color == "black"
    assert room.add_player(FakeWS(), None, "cli-3").color == "white"


def test_team_memory_is_bounded(monkeypatch):
    room = Room()
    monkeypatch.setattr(main, "MAX_REMEMBERED_PIDS", 2)
    room.add_player(FakeWS(), None, "a")
    room.add_player(FakeWS(), None, "b")
    room.add_player(FakeWS(), None, "c")
    assert list(room.identities) == ["b", "c"]


def test_anonymous_players_get_unique_guest_names():
    room = Room()
    players = [room.add_player(FakeWS(), None) for _ in range(5)]
    names = [p.name for p in players]
    assert all(re.fullmatch(r"Guest\d{6}", n) for n in names), names
    assert len(set(names)) == 5


def test_guest_names_avoid_taken_numbers(monkeypatch):
    room = Room()
    existing = room.add_player(FakeWS(), None)
    # force a collision once, then expect a different unused number
    room.players[existing.id].name = "Guest111111"
    picks = iter([111111, 111111, 222222])
    monkeypatch.setattr(main.random, "randint", lambda a, b: next(picks))
    assert room.guest_name() == "Guest222222"


def test_explicit_name_still_wins():
    room = Room()
    assert room.add_player(FakeWS(), "Alice").name == "Alice"


def test_teams_fill_up_to_balance_and_alternate():
    room = Room()
    colors = [room.add_player(FakeWS(), f"p{i}").color for i in range(5)]
    assert colors == ["white", "black", "white", "black", "white"]
    # White has 3, black 2 -> the next joiner goes to black even though it alternated
    assert room.add_player(FakeWS(), "p5").color == "black"
    # now tied 3-3, so it alternates away from the last join (black) -> white
    assert room.next_team() == "white"


def test_submitted_move_is_played():
    room = Room()
    player, _ = join(room, "Alice")
    room.submit_move(player, E2, E4)
    room.resolve_turn()
    assert room.game.board.piece_at(chess.E4) is not None
    assert room.game.turn == "black"
    assert room.last_move_by == "Alice"
    assert room.submissions == {}


def test_engine_move_plays_when_nobody_submits():
    room = Room()
    join(room, "Alice")
    room.resolve_turn()
    assert len(room.game.moves) == 1
    assert room.game.turn == "black"
    assert room.last_move_by is None


def test_illegal_and_out_of_turn_moves_are_rejected():
    room = Room()
    white, _ = join(room, "White")
    black = room.add_player(FakeWS(), "Black")
    with pytest.raises(ValueError, match="Illegal move"):
        room.submit_move(white, E2, [2, 4])  # white pawn cannot jump to e6
    with pytest.raises(ValueError, match="Illegal move"):
        room.submit_move(white, [6, 4], [5, 5])  # pawns do not capture forward-diagonal empty squares
    with pytest.raises(ValueError, match="not yours"):
        room.submit_move(black, [1, 4], [3, 4])  # black moving on white's turn
    assert room.submissions == {}


def test_random_pick_among_submitters(monkeypatch):
    room = Room()
    a, _ = join(room, "A")
    b = room.add_player(FakeWS(), "B")
    c = room.add_player(FakeWS(), "C")
    assert (a.color, b.color, c.color) == ("white", "black", "white")
    room.submit_move(a, E2, E4)
    room.submit_move(c, D2, D4)
    monkeypatch.setattr(main.random, "choice", lambda seq: seq[-1])
    room.resolve_turn()
    assert room.last_move_by == "C"
    assert room.game.board.piece_at(chess.D4) is not None
    assert room.game.board.piece_at(chess.E4) is None


def test_last_move_flags_same_move_submitters(monkeypatch):
    room = Room()
    a, _ = join(room, "A")  # white
    b = room.add_player(FakeWS(), "B")  # black
    c = room.add_player(FakeWS(), "C")  # white
    room.submit_move(a, E2, E4)
    room.submit_move(c, E2, E4)  # picked the same move
    monkeypatch.setattr(main.random, "choice", lambda seq: seq[0])
    room.resolve_turn()
    sa = room.snapshot(a)["last_move"]
    sb = room.snapshot(b)["last_move"]
    sc = room.snapshot(c)["last_move"]
    assert sa["by"] == "A" and sa["by_id"] == a.id
    assert sa["same_count"] == 2 and sa["yours"] is True
    assert sc["by"] == "A" and sc["yours"] is True
    assert sb["yours"] is False and sb["same_count"] == 2


def test_last_move_flags_other_players_pick(monkeypatch):
    room = Room()
    a, _ = join(room, "A")
    room.add_player(FakeWS(), "B")
    c = room.add_player(FakeWS(), "C")
    room.submit_move(a, E2, E4)
    room.submit_move(c, D2, D4)
    monkeypatch.setattr(main.random, "choice", lambda seq: seq[-1])  # C's move wins
    room.resolve_turn()
    sa = room.snapshot(a)["last_move"]
    sc = room.snapshot(c)["last_move"]
    assert sc["by"] == "C" and sc["by_id"] == c.id and sc["yours"] is True and sc["same_count"] == 1
    assert sa["by"] == "C" and sa["yours"] is False and sa["same_count"] == 1


def test_last_move_is_anonymous_when_auto_played():
    room = Room()
    join(room, "A")
    room.resolve_turn()
    lm = room.snapshot(room.players[next(iter(room.players))])["last_move"]
    assert lm["by"] is None and lm["by_id"] is None and lm["same_count"] == 0 and lm["yours"] is False


def test_snapshot_personalization():
    room = Room()
    white, _ = join(room, "White")
    black = room.add_player(FakeWS(), "Black")
    room.submit_move(white, E2, E4)
    w_state = room.snapshot(white)
    b_state = room.snapshot(black)
    assert w_state["you"]["color"] == "white"
    assert "6,4" in w_state["legal_moves"]  # white sees its own moves
    assert b_state["legal_moves"] == {}  # black is not on move
    assert w_state["submitted"] == {"from": E2, "to": E4, "promotion": None}
    assert b_state["submitted"] is None
    assert w_state["submission_counts"] == {"white": 1, "black": 0}
    assert w_state["board"][0][0] == {"type": "rook", "color": "black"}
    assert w_state["board"][7][4] == {"type": "king", "color": "white"}


def test_disconnect_drops_submission():
    room = Room()
    white, ws = join(room, "White")
    room.submit_move(white, E2, E4)
    room.players[white.id].ws.send_text = None  # make send fail
    asyncio.run(room.broadcast())
    assert white.id not in room.players
    assert room.submissions == {}
    room.resolve_turn()
    assert room.last_move_by is None


def test_game_loop_ends_game_and_resets():
    room = Room(turn_seconds=0.01, reset_seconds=0.02)
    room.game.board = chess.Board("6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1")
    white, ws = join(room, "Alice")
    # nobody submits in this loop, so force the random pick to be the mate
    room.game.auto_move = lambda: chess.Move.from_uci("a1a8")

    async def scenario():
        task = asyncio.create_task(room.run())
        await asyncio.sleep(0.12)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    states = ws.sent
    over = [s for s in states if s["game_over"]]
    assert over and over[0]["result"] == "White wins by checkmate"
    assert any(s["history"] == [] and not s["game_over"] for s in states[states.index(over[0]) :])


def test_websocket_joins_and_receives_state():
    with TestClient(main.app) as client:
        assert client.get("/health").json()["ok"] is True
        with client.websocket_connect("/ws?name=Alice") as ws:
            state = ws.receive_json()
            assert state["type"] == "state"
            assert state["you"]["name"] == "Alice"
            assert state["you"]["color"] in ("white", "black")
            assert any(p["name"] == "Alice" for p in state["teams"][state["you"]["color"]])
            ws.send_json({"type": "move", "from": [9, 9], "to": [0, 0]})
            msg = ws.receive_json()
            # either an error for the bogus move or a newer state broadcast
            assert msg["type"] in ("error", "state")


E7 = [1, 4]
E5 = [3, 4]


def test_premove_needs_the_waiting_side_and_a_possible_move():
    room = Room()
    white, _ = join(room, "W")  # white is on move
    black = room.add_player(FakeWS(), "B")
    with pytest.raises(ValueError):
        room.set_premove(white, E2, E4)  # not waiting: submit directly instead
    with pytest.raises(ValueError):
        room.set_premove(black, E7, [4, 4])  # e7 to e4 is not pseudo-legal
    room.set_premove(black, E7, E5)
    assert room.snapshot(black)["premove"] == {"from": E7, "to": E5, "promotion": None}
    assert room.snapshot(white)["premove"] is None


def test_premove_hints_go_only_to_the_waiting_side():
    room = Room()
    white, _ = join(room, "W")
    black = room.add_player(FakeWS(), "B")
    assert room.snapshot(white)["premove_moves"] == {}
    assert E5 in room.snapshot(black)["premove_moves"]["1,4"]


def test_legal_premove_becomes_a_submission_when_the_turn_starts():
    room = Room()
    white, _ = join(room, "W")
    black = room.add_player(FakeWS(), "B")
    room.set_premove(black, E7, E5)
    room.submit_move(white, E2, E4)
    room.resolve_turn()
    assert room.game.turn == "black"
    room.apply_premoves()
    assert room.submissions == {black.id: (E7, E5, None)}
    assert room.premoves == {}
    assert room.snapshot(black)["submitted"] == {"from": E7, "to": E5, "promotion": None}


def test_premove_invalidated_by_the_opponents_move_is_dropped():
    room = Room()
    room.game.board = chess.Board("4k3/8/8/1q6/8/8/4P3/4K3 b - - 0 1")  # black to move
    white, _ = join(room, "W")
    black = room.add_player(FakeWS(), "B")
    room.set_premove(white, E2, E4)  # legal as an idea, until black checks
    room.submit_move(black, [3, 1], [4, 1])  # ...Qb4+
    room.resolve_turn()
    room.apply_premoves()
    assert room.submissions == {}  # e4 does not answer the check, so it is dropped
    assert room.premoves == {}
    assert room.snapshot(white)["submitted"] is None


def test_promotion_choice_is_used_when_the_move_is_played(monkeypatch):
    room = Room()
    room.game.board = chess.Board("7k/4P3/8/8/8/8/8/4K3 w - - 0 1")  # white pawn on e7
    white, _ = join(room, "W")
    room.submit_move(white, [1, 4], [0, 4], "knight")  # e8=N
    assert room.snapshot(white)["submitted"] == {"from": [1, 4], "to": [0, 4], "promotion": "knight"}
    room.resolve_turn()
    assert room.game.moves[-1] == "e8=N"
    with pytest.raises(ValueError):
        room.submit_move(white, [1, 4], [0, 4], "dragon")  # unknown piece name


def test_promotion_without_a_choice_still_queens():
    room = Room()
    room.game.board = chess.Board("7k/4P3/8/8/8/8/8/4K3 w - - 0 1")
    white, _ = join(room, "W")
    room.submit_move(white, [1, 4], [0, 4])  # no promotion field
    room.resolve_turn()
    assert room.game.moves[-1] == "e8=Q+"


def test_premove_can_carry_a_promotion_choice():
    room = Room()
    room.game.board = chess.Board("4k3/8/8/8/8/3K4/4p3/8 w - - 0 1")  # black pawn on e2, white to move
    white, _ = join(room, "W")
    black = room.add_player(FakeWS(), "B")
    room.set_premove(black, [6, 4], [7, 4], "bishop")  # e1=B, queued while White is on move
    room.submit_move(white, [5, 3], [6, 3])  # Kd2
    room.resolve_turn()
    room.apply_premoves()
    assert room.submissions == {black.id: ([6, 4], [7, 4], "bishop")}
    room.resolve_turn()
    assert room.game.moves[-1].startswith("e1=B")


def test_engine_takes_a_free_queen_and_mates_in_one():
    from engine import best_move

    board = chess.Board("4k3/8/8/8/3q4/2P5/8/4K3 w - - 0 1")  # c3 pawn can take the d4 queen
    assert board.san(best_move(board, noise=0)) == "cxd4"
    board = chess.Board("6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1")
    assert board.san(best_move(board, noise=0)) == "Ra8#"


def test_auto_move_falls_back_to_any_legal_move_when_engine_has_none(monkeypatch):
    room = Room()
    join(room, "Alice")
    monkeypatch.setattr("game.best_move", lambda board, **kw: None)
    room.resolve_turn()  # engine said nothing: still plays a legal move
    assert len(room.game.moves) == 1 and room.last_move_by is None


def test_bots_fill_sides_with_fewer_than_five_players():
    room = Room(bots=True)
    white, _ = join(room, "W")
    room.sync_bots()
    assert len(room.bots["white"]) == 5 and len(room.bots["black"]) == 5
    names = [b.name for b in room.bots["white"]]
    assert all(re.fullmatch(r"Guest\d{6}", n) for n in names) and len(set(names)) == 5
    # one 800, two 1000s, one 1200, one 1500 per side
    assert [b.elo for b in room.bots["white"]] == [800, 1000, 1000, 1200, 1500]
    assert [b.elo for b in room.bots["black"]] == [800, 1000, 1000, 1200, 1500]
    assert white.name not in names
    # bots are not connection records, but they DO count as team members in the snapshot
    assert all(b.id not in room.players for b in room.bots["white"])
    snap = room.snapshot(white)
    assert [p["name"] for p in snap["teams"]["white"]] == [white.name] + names
    assert [p["name"] for p in snap["teams"]["black"]] == [b.name for b in room.bots["black"]]
    assert snap["submission_counts"] == {"white": 0, "black": 0}
    # five humans on a side: that side drops its bots, the other keeps them
    for i in range(4):
        p = room.add_player(FakeWS(), None, f"cli-{i}")
        p.color = "white"
    room.sync_bots()
    assert room.bots["white"] == [] and len(room.bots["black"]) == 5


def test_bot_votes_are_weighted_at_a_quarter_of_a_human(monkeypatch):
    room = Room(bots=True)
    white, _ = join(room, "Alice")  # white to move
    room.submit_move(white, E2, E4)
    seen = {}

    def fake_choice(seq):
        for p, _ in seq:
            seen[p.name] = seen.get(p.name, 0) + 1
        return seq[0]  # the human's first ticket

    monkeypatch.setattr(main.random, "choice", fake_choice)
    room.resolve_turn()
    assert seen[white.name] == 4  # human = 4 tickets
    assert sorted(v for k, v in seen.items() if k != white.name) == [1, 1, 1, 1, 1]  # each bot = 1
    assert len(seen) == 6 and room.last_move_by == "Alice" and room.game.moves[-1] == "e4"


def test_sample_move_temperature_controls_sloppiness(monkeypatch):
    import engine as eng

    board = chess.Board()
    scored = [(100, chess.Move.from_uci("e2e4")), (40, chess.Move.from_uci("a2a3"))]
    seen = []

    def fake_choices(seq, weights):
        seen.append(list(weights))
        return [seq[0]]

    monkeypatch.setattr(eng.random, "choices", fake_choices)
    profiles = eng.BOT_PROFILES
    eng.sample_move(board, scored, temperature=profiles[1500]["temperature"])
    eng.sample_move(board, scored, temperature=profiles[800]["temperature"])
    tight, loose = seen
    assert tight[1] / tight[0] < 0.1 < loose[1] / loose[0]
    temps = [profiles[e]["temperature"] for e in (800, 1000, 1200, 1500)]
    assert temps == sorted(temps, reverse=True)
    depths = [profiles[e]["depth"] for e in (800, 1000, 1200, 1500)]
    assert depths == sorted(depths)


def test_bots_vote_when_no_human_submits():
    room = Room(bots=True)
    join(room, "Alice")
    room.resolve_turn()
    bot_names = {b.name for b in room.bots["white"]}
    assert room.last_move_by in bot_names and room.last_move_by_id in {b.id for b in room.bots["white"]}
    assert len(room.game.moves) == 1 and not room.game.is_over()


def test_outcome_kinds():
    from game import MegaChess

    g = MegaChess()
    assert g.outcome() is None
    g.board = chess.Board("6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1")
    g.apply(g.resolve([7, 0], [0, 0]))  # Ra8#
    assert g.outcome() == {"kind": "win", "winner": "white"}
    g.board = chess.Board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
    assert g.outcome() == {"kind": "stalemate", "winner": None}
    g.board = chess.Board("7k/8/8/8/8/8/8/4K3 w - - 0 1")
    assert g.outcome() == {"kind": "draw", "winner": None}


def test_disconnect_drops_a_premove():
    room = Room()
    join(room, "W")
    black = room.add_player(FakeWS(), "B")
    room.set_premove(black, E7, E5)
    room.remove_player(black.id)
    assert room.premoves == {}
