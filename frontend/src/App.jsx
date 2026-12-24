import { useEffect, useRef, useState } from 'react';
import Board from './Board';

const BACKEND = import.meta.env.VITE_BACKEND_URL || 'localhost:8080';

function wsUrl(name) {
  const host = BACKEND.replace(/^https?:\/\//, '')
    .replace(/^wss?:\/\//, '')
    .replace(/\/$/, '');
  const proto = host.startsWith('localhost') || host.startsWith('127.0.0.1') ? 'ws' : 'wss';
  return `${proto}://${host}/ws?name=${encodeURIComponent(name)}`;
}

const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);

export default function App() {
  const [phase, setPhase] = useState('landing');
  const [nameInput, setNameInput] = useState('');
  const [myName, setMyName] = useState('Guest');
  const [state, setState] = useState(null);
  const [connected, setConnected] = useState(false);
  const [error, setError] = useState('');
  const [selected, setSelected] = useState(null);
  const [now, setNow] = useState(Date.now());
  const wsRef = useRef(null);

  // WebSocket with auto-reconnect
  useEffect(() => {
    if (phase !== 'playing') return;
    let closed = false;
    let retry;
    const open = () => {
      const ws = new WebSocket(wsUrl(myName));
      wsRef.current = ws;
      ws.onopen = () => {
        setConnected(true);
        setError('');
      };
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
          setError(msg.message);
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
  }, [phase, myName]);

  // Countdown clock
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 100);
    return () => clearInterval(t);
  }, []);

  // Clear transient errors
  useEffect(() => {
    if (!error) return;
    const t = setTimeout(() => setError(''), 3500);
    return () => clearTimeout(t);
  }, [error]);

  // Clear selection whenever a move lands
  const moveCount = state?.history?.length ?? 0;
  useEffect(() => {
    setSelected(null);
  }, [moveCount]);

  const myTurn =
    !!state && !state.game_over && state.you.color === state.turn && connected;
  const legal = state?.legal_moves ?? {};

  const handleSquareClick = (r, c) => {
    if (!state || state.game_over || !myTurn) return;
    if (selected) {
      const targets = legal[`${selected[0]},${selected[1]}`] || [];
      if (targets.some(([tr, tc]) => tr === r && tc === c)) {
        wsRef.current?.send(JSON.stringify({ type: 'move', from: selected, to: [r, c] }));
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

  if (phase === 'landing') {
    return (
      <div className="app">
        <div className="landing">
          <h1 className="title">Mega Chess</h1>
          <p className="tagline">One board. Two teams. Five seconds.</p>
          <form
            className="join-form"
            onSubmit={(e) => {
              e.preventDefault();
              setMyName(nameInput.trim() || 'Guest');
              setPhase('playing');
            }}
          >
            <input
              className="field"
              placeholder="Your name"
              maxLength={20}
              value={nameInput}
              onChange={(e) => setNameInput(e.target.value)}
            />
            <button className="btn" type="submit">
              Play
            </button>
          </form>
          <p className="hint">
            You are placed on White or Black automatically. Every player on the team to
            move gets 5 seconds; one submitted move is picked at random. If nobody on
            that team submits, a random legal move is played.
          </p>
        </div>
      </div>
    );
  }

  const msLeft = state ? Math.max(0, state.deadline - now) : 0;
  const turnTotal = (state?.turn_seconds ?? 5) * 1000;
  const pct = Math.max(0, Math.min(100, (msLeft / turnTotal) * 100));
  const secondsLeft = (msLeft / 1000).toFixed(1);
  const flip = state?.you.color === 'black';
  const myColor = state?.you.color;
  const targets = selected ? legal[`${selected[0]},${selected[1]}`] || [] : [];

  return (
    <div className="app">
      <div className="game">
        <div className="board-wrap">
          {state ? (
            <Board
              board={state.board}
              flip={flip}
              lastMove={state.last_move}
              checkSquare={state.check_square}
              selected={selected}
              targets={targets}
              submitted={state.submitted}
              gameOver={state.game_over}
              onSquareClick={handleSquareClick}
            />
          ) : (
            <div className="board placeholder">Connecting…</div>
          )}

          {state?.game_over && (
            <div className="banner">
              <div className="banner-result">{state.result}</div>
              <div className="banner-sub">
                New game in{' '}
                {Math.max(0, Math.ceil(((state.reset_deadline ?? now) - now) / 1000))}s
              </div>
            </div>
          )}
        </div>

        <aside className="panel">
          <h1 className="title small">Mega Chess</h1>

          {state && (
            <div className="badge">
              You are <span className={`chip ${myColor}`} />{' '}
              <strong>{cap(myColor)}</strong> — {state.you.name}
            </div>
          )}

          {state && (
            <div className={`card ${state.turn === 'white' ? 'active' : ''}`}>
              <h2>
                <span className="dot white" /> White ({state.teams.white.length})
              </h2>
              <Roster team={state.teams.white} me={state.you.id} />
            </div>
          )}
          {state && (
            <div className={`card ${state.turn === 'black' ? 'active' : ''}`}>
              <h2>
                <span className="dot black" /> Black ({state.teams.black.length})
              </h2>
              <Roster team={state.teams.black} me={state.you.id} />
            </div>
          )}

          {state && !state.game_over && (
            <div className="card">
              <div className="turnline">
                <h2>{cap(state.turn)} to move</h2>
                <span className="clock">{secondsLeft}s</span>
              </div>
              <div className="timer">
                <div style={{ width: `${pct}%` }} />
              </div>
              <p className={`status ${myTurn ? 'my-turn' : ''}`}>
                {myTurn
                  ? state.submitted
                    ? 'Move submitted — you can change it until the timer runs out.'
                    : 'Your team moves! Click a piece, then a destination.'
                  : `Waiting on ${cap(state.turn)}.`}
                {myTurn && ` ${state.submission_counts[state.turn]} submitted.`}
              </p>
            </div>
          )}

          {state?.last_move && (
            <div className="card">
              <h2>Last move</h2>
              <div className="lastmove">
                <strong>{state.last_move.san}</strong>
                {' · '}
                {state.last_move.by
                  ? `${state.last_move.by} (random pick)`
                  : 'random legal move (nobody submitted)'}
              </div>
            </div>
          )}

          {state && state.history.length > 0 && (
            <div className="card">
              <h2>Moves</h2>
              <div className="history">
                {state.history.map((san, i) => (
                  <span key={i}>
                    {i % 2 === 0 && <span className="num">{i / 2 + 1}.</span>} {san}
                  </span>
                ))}
              </div>
            </div>
          )}

          {!connected && <div className="conn">Disconnected — reconnecting…</div>}
          {error && <div className="error">{error}</div>}
        </aside>
      </div>
    </div>
  );
}

function Roster({ team, me }) {
  if (team.length === 0) return <div className="empty">No players</div>;
  return (
    <ul className="roster">
      {team.map((p) => (
        <li key={p.id} className={p.id === me ? 'you' : ''}>
          {p.name}
          {p.id === me ? ' (you)' : ''}
        </li>
      ))}
    </ul>
  );
}
