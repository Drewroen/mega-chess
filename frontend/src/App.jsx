import { useEffect, useRef, useState } from 'react';
import Board from './Board';
import { lastMoveLine } from './lastMove';

const BACKEND = import.meta.env.VITE_BACKEND_URL || 'localhost:8080';

// Stable per-browser id so a reconnect lands on the same team
function playerId() {
  const KEY = 'mega-chess-player-id';
  try {
    let id = localStorage.getItem(KEY);
    if (!id) {
      id =
        typeof crypto.randomUUID === 'function'
          ? crypto.randomUUID()
          : `${Math.random().toString(36).slice(2)}${Date.now().toString(36)}`;
      localStorage.setItem(KEY, id);
    }
    return id;
  } catch {
    return null; // storage blocked (private mode etc.): server just balances normally
  }
}

function wsUrl() {
  const host = BACKEND.replace(/^https?:\/\//, '')
    .replace(/^wss?:\/\//, '')
    .replace(/\/$/, '');
  const proto = host.startsWith('localhost') || host.startsWith('127.0.0.1') ? 'ws' : 'wss';
  const pid = playerId();
  return `${proto}://${host}/ws${pid ? `?pid=${encodeURIComponent(pid)}` : ''}`;
}

const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);


export default function App() {
  const [state, setState] = useState(null);
  const [connected, setConnected] = useState(false);
  const [selected, setSelected] = useState(null);
  const [pending, setPending] = useState(null); // move clicked this turn, shown as a premove until the window closes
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
          setPending(null); // rejected move: drop the premove highlight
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

  // A move landed: drop the selection and the local premove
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
          <div className="bottom">
            <div className="track" />
          </div>
        </div>
      </div>
    );
  }

  const premove = state.submitted ?? pending;

  const deadline = state.game_over ? state.reset_deadline ?? state.deadline : state.deadline;
  const totalMs = (state.game_over ? state.reset_seconds : state.turn_seconds) * 1000;
  const msLeft = Math.max(0, deadline - now);
  const pct = Math.max(0, Math.min(100, (msLeft / totalMs) * 100));
  const barColor = state.game_over ? '#d4a017' : state.turn === 'white' ? '#e8eaec' : '#798495';
  const secondsLeft = (msLeft / 1000).toFixed(1);
  const mine = state.you.color === state.turn;
  const turnText = state.game_over
    ? state.result
    : mine
      ? "It's YOUR turn"
      : `It's ${cap(state.turn)}'s turn`;
  const lastLine = lastMoveLine(state.last_move, state.you);

  return (
    <div className="app">
      <div className="game" style={{ opacity: connected ? 1 : 0.4 }}>
        <Board
          board={state.board}
          flip={state.you.color === 'black'}
          lastMove={state.last_move}
          premove={premove}
          checkSquare={state.check_square}
          selected={selected}
          targets={selected ? legal[`${selected[0]},${selected[1]}`] || [] : []}
          gameOver={state.game_over}
          onSquareClick={handleSquareClick}
        />
        <div className="bottom">
          <div className="timerhead">
            <span className={`turntext ${mine && !state.game_over ? 'you' : ''}`}>{turnText}</span>
            <span className="clock">{secondsLeft}s</span>
          </div>
          <div className="track">
            <div className="timefill" style={{ width: `${pct}%`, background: barColor }} />
          </div>
        </div>
      </div>
      {lastLine && (
        <div key={moveCount} className="movetext">
          {lastLine}
        </div>
      )}
    </div>
  );
}
