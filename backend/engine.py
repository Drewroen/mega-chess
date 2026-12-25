"""Tiny chess engine for the auto move when nobody has submitted (~500-700 Elo).

Two-ply alpha-beta negamax with material + piece-square evaluation, plus a dose
of random noise at the root so it misses tactics and hangs the odd piece like a
weak club player. No external dependencies beyond python-chess.
"""

from __future__ import annotations

import math
import random
from typing import Optional

import chess

MATE = 100_000
DEPTH = 2  # our move + the opponent's best reply
ROOT_NOISE = 70  # centipawn jitter at the root: keeps it beatable

# Bot strength profiles. `depth` is the search depth (1 = sees no reply, so it
# hangs the odd piece), `noise` is root jitter, `temperature` the softmax
# temperature (centipawns) used when picking among the scored moves.
BOT_PROFILES = {
    500: {"depth": 1, "noise": 150, "temperature": 260.0},
    750: {"depth": 2, "noise": 60, "temperature": 45.0},
    1000: {"depth": 2, "noise": 10, "temperature": 15.0},
}
BOT_LEVELS = (500, 750, 750, 1000, 1000)  # one 500, two 750s, two 1000s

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


def _search(board: chess.Board, depth: int, alpha: int, beta: int) -> int:
    if board.is_checkmate():
        return -MATE - depth  # prefer being mated later
    if board.is_stalemate() or board.is_insufficient_material():
        return 0
    if board.can_claim_threefold_repetition() or board.can_claim_fifty_moves():
        return 0
    if depth == 0:
        return _relative(board)
    best = -2 * MATE
    for move in board.legal_moves:
        board.push(move)
        score = -_search(board, depth - 1, -beta, -alpha)
        board.pop()
        if score > best:
            best = score
        if best > alpha:
            alpha = best
        if alpha >= beta:
            break
    return best


def scored_moves(
    board: chess.Board, depth: int = DEPTH, noise: int = ROOT_NOISE
) -> list[tuple[int, chess.Move]]:
    """Every legal move with its noisy root score, best first."""
    scored: list[tuple[int, chess.Move]] = []
    for move in board.legal_moves:
        board.push(move)
        score = -_search(board, depth - 1, -2 * MATE, 2 * MATE)
        board.pop()
        if noise:
            score += random.randint(-noise, noise)
        scored.append((score, move))
    scored.sort(key=lambda s: s[0], reverse=True)
    return scored


def best_move(board: chess.Board, depth: int = DEPTH, noise: int = ROOT_NOISE) -> Optional[chess.Move]:
    """Pick a move for the side to move; None if the game is already over."""
    scored = scored_moves(board, depth, noise)
    return scored[0][1] if scored else None


def sample_move(
    board: chess.Board,
    scored: Optional[list[tuple[int, chess.Move]]] = None,
    temperature: float = 60.0,
) -> Optional[chess.Move]:
    """A varied choice for the bots: softmax over every root move's score.

    `temperature` (centipawns) sets how sloppy the pick is; one shared
    `scored_moves` result lets all the bots share a single search.
    """
    if scored is None:
        scored = scored_moves(board)
    if not scored:
        return None
    best = scored[0][0]
    weights = [math.exp((s - best) / max(temperature, 1e-6)) for s, _ in scored]
    return random.choices([m for _, m in scored], weights=weights)[0]
