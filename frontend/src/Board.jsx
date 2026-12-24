const SQUARE = 88;

/**
 * Board is an 8x8 matrix: board[row][col], row 0 = rank 8, col 0 = file a.
 * Flip = true renders from Black's point of view (180 degree rotation).
 */
export default function Board({
  board,
  flip,
  lastMove,
  checkSquare,
  selected,
  targets,
  submitted,
  gameOver,
  onSquareClick,
}) {
  const toSvg = (row, col) =>
    flip
      ? { x: (7 - col) * SQUARE, y: (7 - row) * SQUARE }
      : { x: col * SQUARE, y: row * SQUARE };

  const isSame = (a, b) => a && b && a[0] === b[0] && a[1] === b[1];

  return (
    <svg
      className="board"
      viewBox={`0 0 ${SQUARE * 8} ${SQUARE * 8}`}
      role="img"
      aria-label="Chess board"
      style={{ filter: gameOver ? 'grayscale(60%) brightness(0.8)' : 'none' }}
    >
      {board.map((rowArr, row) =>
        rowArr.map((_, col) => (
          <rect
            key={`sq-${row}-${col}`}
            x={toSvg(row, col).x}
            y={toSvg(row, col).y}
            width={SQUARE}
            height={SQUARE}
            fill={(row + col) % 2 === 0 ? '#e8eaec' : '#798495'}
            style={{ cursor: 'pointer' }}
            onClick={() => onSquareClick(row, col)}
          />
        )),
      )}

      {lastMove &&
        [lastMove.from, lastMove.to].map(
          (sq, i) =>
            sq && (
              <rect
                key={`last-${i}`}
                {...toSvg(sq[0], sq[1])}
                width={SQUARE}
                height={SQUARE}
                fill="rgba(155, 199, 0, .41)"
                style={{ pointerEvents: 'none' }}
              />
            ),
        )}

      {submitted &&
        [submitted.from, submitted.to].map(
          (sq, i) =>
            sq && (
              <rect
                key={`sub-${i}`}
                {...toSvg(sq[0], sq[1])}
                width={SQUARE}
                height={SQUARE}
                fill="rgba(212, 160, 23, .45)"
                style={{ pointerEvents: 'none' }}
              />
            ),
        )}

      {selected && (
        <rect
          {...toSvg(selected[0], selected[1])}
          width={SQUARE}
          height={SQUARE}
          fill="rgba(20, 85, 30, 0.5)"
          style={{ pointerEvents: 'none' }}
        />
      )}

      {targets.map(([r, c], i) => {
        const isCapture = !!board[r][c];
        const { x, y } = toSvg(r, c);
        return (
          <foreignObject
            key={`tgt-${i}`}
            x={x}
            y={y}
            width={SQUARE}
            height={SQUARE}
            style={{ pointerEvents: 'none' }}
          >
            <div
              style={{
                width: '100%',
                height: '100%',
                background: isCapture
                  ? 'radial-gradient(transparent 0%, transparent 79%, rgba(20, 85, 0, 0.3) calc(80% + 1px))'
                  : 'radial-gradient(rgba(20, 85, 30, 0.5) 19%, rgba(0, 0, 0, 0) calc(20% + 1px))',
              }}
            />
          </foreignObject>
        );
      })}

      {checkSquare && (
        <foreignObject
          x={toSvg(checkSquare[0], checkSquare[1]).x}
          y={toSvg(checkSquare[0], checkSquare[1]).y}
          width={SQUARE}
          height={SQUARE}
          style={{ pointerEvents: 'none' }}
        >
          <div
            style={{
              width: '100%',
              height: '100%',
              background:
                'radial-gradient(ellipse at center, rgb(255, 0, 0) 0%, rgb(231, 0, 0) 25%, rgba(169, 0, 0, 0) 89%, rgba(158, 0, 0, 0) 100%)',
            }}
          />
        </foreignObject>
      )}

      {board.map((rowArr, row) =>
        rowArr.map((piece, col) => {
          if (!piece) return null;
          const { x, y } = toSvg(row, col);
          return (
            <image
              key={`p-${row}-${col}`}
              href={`${import.meta.env.BASE_URL}chess-pieces/standard/${piece.type}_${piece.color}.svg`}
              x={x}
              y={y}
              width={SQUARE}
              height={SQUARE}
              style={{ cursor: 'pointer', pointerEvents: 'all' }}
              onClick={() => onSquareClick(row, col)}
            />
          );
        }),
      )}
    </svg>
  );
}
