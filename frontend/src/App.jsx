import { useEffect, useRef, useState } from 'react';
import Board from './Board';
import { lastMoveLine } from './lastMove';

const BACKEND = import.meta.env.VITE_BACKEND_URL || 'localhost:8080';
const NAME_KEY = 'mega-chess-name';

// Display name kept in localStorage so it survives reloads and server restarts
function savedName() {
  try {
    return localStorage.getItem(NAME_KEY) || '';
  } catch {
    return '';
  }
}

function rememberName(name) {
  try {
    if (name) localStorage.setItem(NAME_KEY, name);
  } catch {
    // storage blocked: nothing to do
  }
}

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
  const name = savedName();
  const query = new URLSearchParams();
  if (pid) query.set('pid', pid);
  if (name) query.set('name', name);
  const qs = query.toString();
  return `${proto}://${host}/ws${qs ? `?${qs}` : ''}`;
}

const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);

export default function App() {
  const [state, setState] = useState(null);
  const [connected, setConnected] = useState(false);
  const [selected, setSelected] = useState(null);
  const [pending, setPending] = useState(null); // move clicked this turn, shown as a premove until the window closes
  const [pendingPremove, setPendingPremove] = useState(null); // move queued while waiting for our turn
  const [promoPick, setPromoPick] = useState(null); // {from, to, kind} while choosing a promotion piece
  const [now, setNow] = useState(Date.now());
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [nameDraft, setNameDraft] = useState('');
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
          if (msg.you?.name) rememberName(msg.you.name);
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
    setPromoPick(null);
  }, [moveCount]);

  // Our turn has started: any queued premove became a real submission (or was dropped)
  const myTurnNow = !!state && state.you.color === state.turn && connected;
  useEffect(() => {
    if (myTurnNow) setPendingPremove(null);
  }, [myTurnNow]);

  const myTurn = !!state && !state.game_over && state.you.color === state.turn && connected;
  const legal = state?.legal_moves ?? {};
  // While waiting: pseudo-legal hints for our own pieces (validated for real at turn start)
  const premoveMoves = state?.premove_moves ?? {};
  const moveMap = myTurn ? legal : premoveMoves;

  const sendMove = (move, kind) => {
    if (kind === 'move') {
      setPending(move);
      wsRef.current?.send(JSON.stringify({ type: 'move', ...move }));
    } else {
      setPendingPremove(move);
      wsRef.current?.send(JSON.stringify({ type: 'premove', ...move }));
    }
  };

  const choosePromotion = (piece) => {
    const pick = promoPick;
    setPromoPick(null);
    if (pick) sendMove({ from: pick.from, to: pick.to, promotion: piece }, pick.kind);
  };

  const handleSquareClick = (r, c) => {
    if (!state || state.game_over || !connected || promoPick) return;
    if (selected) {
      const targets = moveMap[`${selected[0]},${selected[1]}`] || [];
      if (targets.some(([tr, tc]) => tr === r && tc === c)) {
        const move = { from: selected, to: [r, c] };
        const kind = myTurn ? 'move' : 'premove';
        const piece = state.board[selected[0]][selected[1]];
        const promoRow = state.you.color === 'white' ? 0 : 7;
        setSelected(null);
        if (piece?.type === 'pawn' && r === promoRow) {
          setPromoPick({ ...move, kind }); // ask which piece, then send
        } else {
          sendMove(move, kind);
        }
        return;
      }
    }
    const piece = state.board[r][c];
    if (piece && piece.color === state.you.color && (moveMap[`${r},${c}`] || []).length) {
      setSelected([r, c]);
    } else {
      setSelected(null);
    }
  };

  const saveName = (e) => {
    e.preventDefault();
    const name = nameDraft.trim();
    if (!name) return;
    rememberName(name);
    wsRef.current?.send(JSON.stringify({ type: 'set_name', name }));
    setSettingsOpen(false);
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

  const premove = myTurn ? state.submitted ?? pending : state.premove ?? pendingPremove;

  const deadline = state.game_over ? state.reset_deadline ?? state.deadline : state.deadline;
  const totalMs = (state.game_over ? state.reset_seconds : state.turn_seconds) * 1000;
  const msLeft = Math.max(0, deadline - now);
  const pct = Math.max(0, Math.min(100, (msLeft / totalMs) * 100));
  const barColor = state.game_over ? '#d4a017' : state.turn === 'white' ? '#e8eaec' : '#798495';
  const secondsLeft = (msLeft / 1000).toFixed(1);
  const mine = state.you.color === state.turn;
  const turnText = state.game_over ? '' : `It's ${state.turn.toUpperCase()}'S turn`;
  const outcome = state.outcome;
  const overTitle = !outcome
    ? ''
    : outcome.kind === 'win'
      ? `${cap(outcome.winner)} wins!`
      : outcome.kind === 'stalemate'
        ? 'Stalemate!'
        : 'Draw!';
  const overSub = `Starting new game in ${Math.ceil(msLeft / 1000)} seconds…`;
  const lastLine = lastMoveLine(state.last_move, state.you);
  // Teams sitting at the top and bottom of the (possibly flipped) board
  const topTeam = state.you.color === 'white' ? 'black' : 'white';
  const topCount = state.teams[topTeam].length;
  const bottomCount = state.teams[state.you.color].length;
  const playersLabel = (n) => `${n} player${n === 1 ? '' : 's'}`;

  return (
    <div className="app">
      <button
        className="settings"
        aria-label="Settings"
        onClick={() => {
          setNameDraft(state.you.name);
          setSettingsOpen(true);
        }}
      >
        <svg
          viewBox="0 0 24 24"
          width="20"
          height="20"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <circle cx="12" cy="12" r="3" />
          <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1.08-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1.08 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.08a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.08a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
        </svg>
      </button>

      <div className="game" style={{ opacity: connected ? 1 : 0.4 }}>
        <div className="teamcount">{playersLabel(topCount)}</div>
        <div className="boardwrap">
          <Board
            board={state.board}
            flip={state.you.color === 'black'}
            lastMove={state.last_move}
            premove={premove}
            checkSquare={state.check_square}
            selected={selected}
            targets={selected ? moveMap[`${selected[0]},${selected[1]}`] || [] : []}
            gameOver={state.game_over}
            onSquareClick={handleSquareClick}
          />
          {state.game_over && outcome && (
            <div className="result">
              <div className="result-title">{overTitle}</div>
              <div className="result-sub">{overSub}</div>
            </div>
          )}
          {promoPick && (
            <div className="promo" onClick={() => setPromoPick(null)}>
              <div className="promo-inner" onClick={(e) => e.stopPropagation()}>
                {['queen', 'rook', 'bishop', 'knight'].map((piece) => (
                  <button
                    key={piece}
                    type="button"
                    className="promo-btn"
                    aria-label={`Promote to ${piece}`}
                    onClick={() => choosePromotion(piece)}
                  >
                    <img
                      src={`${import.meta.env.BASE_URL}chess-pieces/standard/${piece}_${state.you.color}.svg`}
                      alt={piece}
                    />
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
        <div className="teamcount">{playersLabel(bottomCount)}</div>
        <div className="bottom">
          <div className="timerhead">
            <span className={`turntext ${state.turn} ${mine && !state.game_over ? 'mine' : ''}`}>{turnText}</span>
            <span className="clock">{secondsLeft}s</span>
          </div>
          {!state.game_over && (
            <div className="track">
              <div className="timefill" style={{ width: `${pct}%`, background: barColor }} />
            </div>
          )}
        </div>
      </div>
      {lastLine && (
        <div key={moveCount} className="movetext">
          {lastLine}
        </div>
      )}

      {settingsOpen && (
        <div className="modal-backdrop" onClick={() => setSettingsOpen(false)}>
          <form className="modal" onClick={(e) => e.stopPropagation()} onSubmit={saveName}>
            <h2>Display name</h2>
            <input
              autoFocus
              maxLength={20}
              placeholder="Your name"
              value={nameDraft}
              onChange={(e) => setNameDraft(e.target.value)}
            />
            <div className="modal-actions">
              <button type="button" className="btn-ghost" onClick={() => setSettingsOpen(false)}>
                Cancel
              </button>
              <button type="submit" className="btn-primary" disabled={!nameDraft.trim()}>
                Save
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
