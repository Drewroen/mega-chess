/**
 * One line about the move that was just played, from your point of view:
 *   auto  - nobody submitted, a random legal move was played
 *   yours - the random pick landed on your submission
 *   same  - someone else was picked, but they played the move you submitted
 *   other - someone else's move was picked and it was not yours
 */
export function lastMoveLine(lm, you) {
  if (!lm || !lm.san) return null;
  if (!lm.by) {
    return `Last: ${lm.san} · nobody submitted, random move`;
  }
  if (lm.by_id === you.id) {
    const others = lm.same_count - 1;
    const shared = others > 0 ? ` (shared with ${others} other${others > 1 ? 's' : ''})` : '';
    return `Last: ${lm.san} · your move was chosen${shared}`;
  }
  if (lm.yours) {
    return `Last: ${lm.san} · ${lm.by}'s move was chosen (same as yours)`;
  }
  return `Last: ${lm.san} · ${lm.by}'s move was chosen`;
}
