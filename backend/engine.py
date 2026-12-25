"""Tiny chess engine for the bots and the auto move (levels 800-1500 Elo).

Alpha-beta negamax with material + piece-square evaluation and a short
capture-only quiescence extension; bot strength comes from search depth,
quiescence length, root noise and the softmax temperature used to pick among
the scored moves. No external dependencies beyond python-chess.
"""

from __future__ import annotations

import math
import random
from typing import Optional

import chess

MATE = 100_000
DEPTH = 2  # our move + the opponent's best reply
ROOT_NOISE = 70  # centipawn jitter at the root: keeps it beatable

QUIESCE_PLIES = 2  # short capture-only extension at the leaves (bounded: this is pure Python)

# Bot strength profiles. `depth` is the search depth, `noise` root jitter,
# `temperature` the softmax temperature (centipawns) when picking among the
# scored moves — all three climb with the level.
BOT_PROFILES = {
    800: {"depth": 2, "quiesce": 2, "noise": 45, "temperature": 60.0},
    1000: {"depth": 2, "quiesce": 2, "noise": 15, "temperature": 25.0},
    1200: {"depth": 3, "quiesce": 0, "noise": 5, "temperature": 12.0},
    1500: {"depth": 3, "quiesce": 0, "noise": 0, "temperature": 4.0},
}
BOT_LEVELS = (800, 1000, 1000, 1200, 1500)  # one 800, two 1000s, one 1200, one 1500

VALUES = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
    chess.KING: 0,
}

# Piece-square tables, first row = rank 8, first column = file a (White's view).
PAWN_PST = (
    0, 0, 0, 0, 0, 0, 0, 0,
    50, 50, 50, 50, 50, 50, 50, 50,
    10, 10, 20, 30, 30, 20, 10, 10,
    5, 5, 10, 25, 25, 10, 5, 5,
    0, 0, 0, 20, 20, 0, 0, 0,
    5, -5, -10, 0, 0, -10, -5, 5,
    5, 10, 10, -20, -20, 10, 10, 5,
    0, 0, 0, 0, 0, 0, 0, 0,
)
KNIGHT_PST = (
    -50, -40, -30, -30, -30, -30, -40, -50,
    -40, -20, 0, 0, 0, 0, -20, -40,
    -30, 0, 10, 15, 15, 10, 0, -30,
    -30, 5, 15, 20, 20, 15, 5, -30,
    -30, 0, 15, 20, 20, 15, 0, -30,
    -30, 5, 10, 15, 15, 10, 5, -30,
    -40, -20, 0, 5, 5, 0, -20, -40,
    -50, -40, -30, -30, -30, -30, -40, -50,
)
BISHOP_PST = (
    -20, -10, -10, -10, -10, -10, -10, -20,
    -10, 0, 0, 0, 0, 0, 0, -10,
    -10, 0, 5, 10, 10, 5, 0, -10,
    -10, 5, 5, 10, 10, 5, 5, -10,
    -10, 0, 10, 10, 10, 10, 0, -10,
    -10, 10, 10, 10, 10, 10, 10, -10,
    -10, 5, 0, 0, 0, 0, 5, -10,
    -20, -10, -10, -10, -10, -10, -10, -20,
)
ROOK_PST = (
    0, 0, 0, 0, 0, 0, 0, 0,
    5, 10, 10, 10, 10, 10, 10, 5,
    -5, 0, 0, 0, 0, 0, 0, -5,
    -5, 0, 0, 0, 0, 0, 0, -5,
    -5, 0, 0, 0, 0, 0, 0, -5,
    -5, 0, 0, 0, 0, 0, 0, -5,
    -5, 0, 0, 0, 0, 0, 0, -5,
    0, 0, 0, 5, 5, 0, 0, 0,
)
QUEEN_PST = (
    -20, -10, -10, -5, -5, -10, -10, -20,
    -10, 0, 0, 0, 0, 0, 0, -10,
    -10, 0, 5, 5, 5, 5, 0, -10,
    -5, 0, 5, 5, 5, 5, 0, -5,
    0, 0, 5, 5, 5, 5, 0, -5,
    -10, 5, 5, 5, 5, 5, 0, -10,
    -10, 0, 5, 0, 0, 0, 0, -10,
    -20, -10, -10, -5, -5, -10, -10, -20,
)
KING_PST = (
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -20, -30, -30, -40, -40, -30, -30, -20,
    -10, -20, -20, -20, -20, -20, -20, -10,
    20, 20, 0, 0, 0, 0, 20, 20,
    20, 30, 10, 0, 0, 10, 30, 20,
)

PST = {
    chess.PAWN: PAWN_PST,
    chess.KNIGHT: KNIGHT_PST,
    chess.BISHOP: BISHOP_PST,
    chess.ROOK: ROOK_PST,
    chess.QUEEN: QUEEN_PST,
    chess.KING: KING_PST,
}


def evaluate(board: chess.Board) -> int:
    """Material + piece-square score from White's point of view."""
    score = 0
    for square, piece in board.piece_map().items():
        rank = chess.square_rank(square)
        file = chess.square_file(square)
        if piece.color == chess.WHITE:
            pst = PST[piece.piece_type][(7 - rank) * 8 + file]
            score += VALUES[piece.piece_type] + pst
        else:
            pst = PST[piece.piece_type][rank * 8 + file]
            score -= VALUES[piece.piece_type] + pst
    return score


def _relative(board: chess.Board) -> int:
    score = evaluate(board)
    return score if board.turn == chess.WHITE else -score


def _order(board: chess.Board, captures_only: bool = False) -> list[chess.Move]:
    """Legal moves with captures/promotions first (MVV-LVA-ish): makes alpha-beta bite."""
    moves = []
    for move in board.legal_moves:
        if captures_only and not (board.is_capture(move) or move.promotion):
            continue
        moves.append(move)

    def key(mv: chess.Move) -> int:
        score = 0
        if board.is_capture(mv):
            victim = board.piece_type_at(mv.to_square)
            score += 10 * (VALUES.get(victim, 100) if victim else 100)
            attacker = board.piece_type_at(mv.from_square)
            score -= VALUES.get(attacker, 0) // 10
        if mv.promotion:
            score += 800
        return score

    moves.sort(key=key, reverse=True)
    return moves


def _quiesce(board: chess.Board, alpha: int, beta: int, plies: int) -> int:
    """Stand pat, then only look at captures/promotions (bounded).

    Deliberately does not test checkmate here: keeping the leaf cheap matters
    more than exact mates in the capture extension.
    """
    stand = _relative(board)
    if stand >= beta or plies == 0:
        return stand
    if stand > alpha:
        alpha = stand
    for move in _order(board, captures_only=True):
        board.push(move)
        score = -_quiesce(board, -beta, -alpha, plies - 1)
        board.pop()
        if score >= beta:
            return score
        if score > alpha:
            alpha = score
    return alpha


def _search(board: chess.Board, depth: int, alpha: int, beta: int, quiesce_plies: int) -> int:
    if depth == 0:
        return _quiesce(board, alpha, beta, quiesce_plies)
    moves = _order(board)  # enumerating legal moves also settles mate/stalemate
    if not moves:
        return -MATE - depth if board.is_check() else 0
    best = -2 * MATE
    for move in moves:
        board.push(move)
        score = -_search(board, depth - 1, -beta, -alpha, quiesce_plies)
        board.pop()
        if score > best:
            best = score
        if best > alpha:
            alpha = best
        if alpha >= beta:
            break
    return best


def scored_moves(
    board: chess.Board, depth: int = DEPTH, noise: int = ROOT_NOISE, quiesce_plies: int = QUIESCE_PLIES
) -> list[tuple[int, chess.Move]]:
    """Every legal move with its noisy root score, best first."""
    scored: list[tuple[int, chess.Move]] = []
    for move in board.legal_moves:
        board.push(move)
        score = -_search(board, depth - 1, -2 * MATE, 2 * MATE, quiesce_plies)
        board.pop()
        if noise:
            score += random.randint(-noise, noise)
        scored.append((score, move))
    scored.sort(key=lambda s: s[0], reverse=True)
    return scored


def best_move(
    board: chess.Board, depth: int = DEPTH, noise: int = ROOT_NOISE, quiesce_plies: int = QUIESCE_PLIES
) -> Optional[chess.Move]:
    """Pick a move for the side to move; None if the game is already over."""
    scored = scored_moves(board, depth, noise, quiesce_plies)
    return scored[0][1] if scored else None


def sample_move(
    board: chess.Board,
    scored: Optional[list[tuple[int, chess.Move]]] = None,
    temperature: float = 60.0,
    noise: int = 0,
) -> Optional[chess.Move]:
    """A varied choice for the bots: softmax over every root move's score.

    `temperature` (centipawns) sets how sloppy the pick is and `noise` adds a
    per-pick jitter to the scores; one shared `scored_moves` result lets all
    the bots share a single search.
    """
    if scored is None:
        scored = scored_moves(board)
    if not scored:
        return None
    scores = [s + (random.randint(-noise, noise) if noise else 0) for s, _ in scored]
    best = max(scores)
    weights = [math.exp((s - best) / max(temperature, 1e-6)) for s in scores]
    return random.choices([m for _, m in scored], weights=weights)[0]
