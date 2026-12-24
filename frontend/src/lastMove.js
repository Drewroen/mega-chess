/**
 * Who got the move that was played:
 *   yours - the random pick landed on your submission (bold green)
 *   same  - someone else was picked, but they played the move you submitted (green)
 *   other - someone else's move was picked and it was not yours
 *   auto  - nobody submitted, a random legal move was played
 */
export function lastMoveLine(lm, you) {
  if (!lm || !lm.san) return null;
  if (!lm.by) {
    return { kind: 'auto', text: `Last: ${lm.san} · nobody submitted, random move` };
  }
  if (lm.by_id === you.id) {
    const others = lm.same_count - 1;
    const shared = others > 0 ? ` (shared with ${others} other${others > 1 ? 's' : ''})` : '';
    return { kind: 'yours', text: `Last: ${lm.san} · your move was chosen${shared}` };
  }
  if (lm.yours) {
    return { kind: 'same', text: `Last: ${lm.san} · ${lm.by}'s move was chosen — same as yours` };
  }
  return { kind: 'other', text: `Last: ${lm.san} · ${lm.by}'s move was chosen` };
}
