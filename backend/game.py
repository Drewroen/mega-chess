"""Mega Chess rules wrapper around python-chess.

Board coordinates used everywhere outside this module (wire format included):
    row 0 = rank 8 (top from White's view) ... row 7 = rank 1
    col 0 = file a ... col 7 = file h
"""

from __future__ import annotations

import random
from typing import Any, Optional

import chess

from engine import best_move

PROMOTION_CHOICE = chess.QUEEN  # fallback when a promotion move arrives without a choice
PROMOTION_BY_NAME = {
    "queen": chess.QUEEN,
    "rook": chess.ROOK,
    "bishop": chess.BISHOP,
    "knight": chess.KNIGHT,
}


def to_rc(square: chess.Square) -> tuple[int, int]:
    return 7 - chess.square_rank(square), chess.square_file(square)


def to_square(row: int, col: int) -> chess.Square:
    return chess.square(col, 7 - row)


class MegaChess:
    def __init__(self) -> None:
        self.board = chess.Board()
        self.last_move: Optional[chess.Move] = None
        self.moves: list[str] = []  # SAN of every played move

    # ---- state ----
    @property
    def turn(self) -> str:
        return "white" if self.board.turn == chess.WHITE else "black"

    def is_over(self) -> bool:
        return self.board.is_game_over(claim_draw=True)

    def outcome(self) -> Optional[dict[str, Optional[str]]]:
        """{"kind": "win"|"stalemate"|"draw", "winner": "white"|"black"|None} once the game is over."""
        if not self.board.is_game_over(claim_draw=True):
            return None
        o = self.board.outcome(claim_draw=True)
        if o is None:
            return None
        if o.winner is not None:
            return {"kind": "win", "winner": "white" if o.winner == chess.WHITE else "black"}
        if o.termination == chess.Termination.STALEMATE:
            return {"kind": "stalemate", "winner": None}
        return {"kind": "draw", "winner": None}

    def result_text(self) -> Optional[str]:
        outcome = self.board.outcome(claim_draw=True)
        if outcome is None:
            return None
        if outcome.winner is None:
            return {
                chess.Termination.STALEMATE: "Draw by stalemate",
                chess.Termination.INSUFFICIENT_MATERIAL: "Draw by insufficient material",
                chess.Termination.SEVENTYFIVE_MOVES: "Draw by 75-move rule",
                chess.Termination.FIVEFOLD_REPETITION: "Draw by fivefold repetition",
            }.get(outcome.termination, "Draw")
        side = "White" if outcome.winner == chess.WHITE else "Black"
        return f"{side} wins by {outcome.termination.name.lower().replace('_', ' ')}"

    # ---- moves ----
    def legal_moves(self) -> dict[str, list[list[int]]]:
        """{"row,col": [[row,col], ...]} for the side to move (promotions collapsed)."""
        out: dict[str, list[list[int]]] = {}
        for mv in self.board.legal_moves:
            r, c = to_rc(mv.from_square)
            tr, tc = to_rc(mv.to_square)
            targets = out.setdefault(f"{r},{c}", [])
            if [tr, tc] not in targets:
                targets.append([tr, tc])
        return out

    def waiting_moves(self) -> dict[str, list[list[int]]]:
        """Pseudo-legal targets for the side NOT to move (premove hints only).

        These ignore checks and pins, so they are a UI hint; any premove built from
        them is validated against real legal moves when that team's turn starts.
        """
        board = self.board.copy(stack=False)
        board.turn = not board.turn
        out: dict[str, list[list[int]]] = {}
        for mv in board.generate_pseudo_legal_moves():
            r, c = to_rc(mv.from_square)
            tr, tc = to_rc(mv.to_square)
            targets = out.setdefault(f"{r},{c}", [])
            if [tr, tc] not in targets:
                targets.append([tr, tc])
        return out

    def resolve(
        self, from_rc: list[int], to_rc_: list[int], promotion: Optional[str] = None
    ) -> Optional[chess.Move]:
        """Return the legal move matching this from/to pair, or None.

        `promotion` is a piece name (queen/rook/bishop/knight); a promotion move
        that arrives without one falls back to a queen.
        """
        frm = to_square(*from_rc)
        to = to_square(*to_rc_)
        plain = chess.Move(frm, to)
        if plain in self.board.legal_moves:
            return plain
        if promotion is not None and promotion not in PROMOTION_BY_NAME:
            return None
        promoted = chess.Move(frm, to, promotion=PROMOTION_BY_NAME.get(promotion or "", PROMOTION_CHOICE))
        if promoted in self.board.legal_moves:
            return promoted
        return None

    def random_legal_move(self) -> chess.Move:
        return random.choice(list(self.board.legal_moves))

    def auto_move(self) -> chess.Move:
        """Move for when nobody submitted: the small built-in engine (~500-700 Elo)."""
        move = best_move(self.board)
        return move if move is not None else self.random_legal_move()

    def apply(self, move: chess.Move) -> str:
        san = self.board.san(move)
        self.board.push(move)
        self.last_move = move
        self.moves.append(san)
        return san

    # ---- snapshot ----
    def board_matrix(self) -> list[list[Optional[dict[str, str]]]]:
        rows: list[list[Optional[dict[str, str]]]] = [[None] * 8 for _ in range(8)]
        for square, piece in self.board.piece_map().items():
            r, c = to_rc(square)
            rows[r][c] = {
                "type": chess.piece_name(piece.piece_type),
                "color": "white" if piece.color == chess.WHITE else "black",
            }
        return rows

    def check_square(self) -> Optional[list[int]]:
        if not self.board.is_check():
            return None
        king = self.board.king(self.board.turn)
        return list(to_rc(king)) if king is not None else None
