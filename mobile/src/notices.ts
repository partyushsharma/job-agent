// Decides what deserves a notification. Pure, so it is easy to test.
export type Item = { id: number; title: string; company: string; score?: number; kind?: string };
export type Digest = { now: string; strong: number; best: Item[]; drafts: Item[]; due: Item[]; sent_today: number; daily_limit: number; auto: boolean; gmail: boolean; resume_name: string | null; last_refresh: { at: string } | null };
export type Seen = { at: string; drafts: number[]; dueDay: string };
export type Notice = { title: string; body: string; go: 'jobs' | 'review' | 'tracker' };

const names = (list: Item[], total = list.length) => list.slice(0, 2).map(x => `${x.title}, ${x.company}`).join('; ') + (total > 2 ? `; and ${total - 2} more` : '');

export function decide(d: Digest, seen: Seen | null, day: string): { notices: Notice[]; seen: Seen } {
  const next: Seen = { at: d.now, drafts: d.drafts.map(x => x.id), dueDay: seen?.dueDay ?? '' };
  if (!seen) return { notices: [], seen: { ...next, dueDay: d.due.length ? day : '' } };   // first look: nothing is news yet
  const notices: Notice[] = [];
  const fresh = d.drafts.filter(x => !seen.drafts.includes(x.id));
  if (d.strong) notices.push({ go: 'jobs', title: d.strong === 1 ? '1 new strong match' : `${d.strong} new strong matches`, body: names(d.best, d.strong) });
  if (fresh.length) notices.push({ go: 'review', title: fresh.length === 1 ? 'An email is ready to review' : `${fresh.length} emails are ready to review`, body: names(fresh) });
  if (d.due.length && seen.dueDay !== day) { notices.push({ go: 'tracker', title: d.due.length === 1 ? 'Time to follow up' : `${d.due.length} jobs to follow up`, body: names(d.due) }); next.dueDay = day; }
  return { notices, seen: next };
}
