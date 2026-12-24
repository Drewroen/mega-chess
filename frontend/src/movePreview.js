/**
 * Client-side preview of a submitted move, so a chosen move shows on the board
 * the moment it is clicked instead of waiting for the turn window to close.
 * Mirrors the server's rules: captures, en passant, castling, auto-queen.
 * Board is an 8x8 matrix (row 0 = rank 8, col 0 = file a).
 */
export function applyPreview(board, from, to) {
  const [fr, fc] = from;
  const [tr, tc] = to;
  const piece = board[fr]?.[fc];
  if (!piece) return board;

  const next = board.map((row) => row.slice());
  const target = next[tr][tc];

  // en passant: a pawn capturing diagonally onto an empty square
  if (piece.type === 'pawn' && fc !== tc && !target) {
    next[fr][tc] = null;
  }

  next[tr][tc] = piece;
  next[fr][fc] = null;

  // castling: king moves two files, rook jumps to the other side of it
  if (piece.type === 'king' && Math.abs(tc - fc) === 2) {
    const rookFrom = tc > fc ? 7 : 0;
    const rookTo = tc > fc ? tc - 1 : tc + 1;
    next[tr][rookTo] = next[fr][rookFrom];
    next[fr][rookFrom] = null;
  }

  // promotion
  if (piece.type === 'pawn' && (tr === 0 || tr === 7)) {
    next[tr][tc] = { type: 'queen', color: piece.color };
  }

  return next;
}
