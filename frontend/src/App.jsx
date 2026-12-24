import { useEffect, useRef, useState } from 'react';
import Board from './Board';
import { applyPreview } from './movePreview';

const BACKEND = import.meta.env.VITE_BACKEND_URL || 'localhost:8080';

function wsUrl() {
  const host = BACKEND.replace(/^https?:\/\//, '')
    .replace(/^wss?:\/\//, '')
    .replace(/\/$/, '');
  const proto = host.startsWith('localhost') || host.startsWith('127.0.0.1') ? 'ws' : 'wss';
  return `${proto}://${host}/ws`;
}

export default function App() {
  const [state, setState] = useState(null);
  const [connected, setConnected] = useState(false);
  const [selected, setSelected] = useState(null);
  const [pending, setPending] = useState(null); // move clicked this turn, previewed before the server echoes it
  const [now, setNow] = useState(Date.now());
  const wsRef = useRef(null);

  // WebSocket with auto-reconnect
  useEffect(() => {
    let closed = false;
    let retry;
    const open = () => {
      const ws = new WebSocket(wsUrl());
      wsRef.current = ws;
      ws.onopen = () => setConnected(true);
      ws.onmessage = (ev) => {
        let msg;
        try {
          msg = JSON.parse(ev.data);
        } catch {
          return;
        }
        if (msg.type === 'state') {
          setState(msg);
        } else if (msg.type === 'error') {
          setPending(null); // rejected move: drop the optimistic preview
        }
      };
      ws.onclose = () => {
        setConnected(false);
        if (!closed) retry = setTimeout(open, 1500);
      };
    };
    open();
    return () => {
      closed = true;
      clearTimeout(retry);
      wsRef.current?.close();
    };
  }, []);

  // Countdown clock
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 100);
    return () => clearInterval(t);
  }, []);

  // A move landed: drop the selection and the local preview
  const moveCount = state?.history?.length ?? 0;
  useEffect(() => {
    setSelected(null);
    setPending(null);
  }, [moveCount]);

  const myTurn = !!state && !state.game_over && state.you.color === state.turn && connected;
  const legal = state?.legal_moves ?? {};

  const handleSquareClick = (r, c) => {
    if (!state || state.game_over || !myTurn) return;
    if (selected) {
      const targets = legal[`${selected[0]},${selected[1]}`] || [];
      if (targets.some(([tr, tc]) => tr === r && tc === c)) {
        const move = { from: selected, to: [r, c] };
        setPending(move);
        wsRef.current?.send(JSON.stringify({ type: 'move', ...move }));
        setSelected(null);
        return;
      }
    }
    const piece = state.board[r][c];
    if (piece && piece.color === state.you.color && (legal[`${r},${c}`] || []).length) {
      setSelected([r, c]);
    } else {
      setSelected(null);
    }
  };

  if (!state) {
    return (
      <div className="app">
        <div className="game">
          <div className="board placeholder" />
          <div className="timebar" />
        </div>
      </div>
    );
  }

  // Your submitted move shows on the board right away
  const preview = state.submitted ?? pending;
  const board = preview ? applyPreview(state.board, preview.from, preview.to) : state.board;
  const lastMove = preview ? { from: preview.from, to: preview.to } : state.last_move;

  const deadline = state.game_over ? state.reset_deadline ?? state.deadline : state.deadline;
  const totalMs = (state.game_over ? state.reset_seconds : state.turn_seconds) * 1000;
  const msLeft = Math.max(0, deadline - now);
  const pct = Math.max(0, Math.min(100, (msLeft / totalMs) * 100));
  const barColor = state.game_over ? '#d4a017' : state.turn === 'white' ? '#e8eaec' : '#798495';

  return (
    <div className="app">
      <div className="game" style={{ opacity: connected ? 1 : 0.4 }}>
        <Board
          board={board}
          flip={state.you.color === 'black'}
          lastMove={lastMove}
          checkSquare={state.check_square}
          selected={selected}
          targets={selected ? legal[`${selected[0]},${selected[1]}`] || [] : []}
          gameOver={state.game_over}
          onSquareClick={handleSquareClick}
        />
        <div className="timebar">
          <div className="timefill" style={{ width: `${pct}%`, background: barColor }} />
        </div>
      </div>
    </div>
  );
}
