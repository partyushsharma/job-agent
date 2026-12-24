// Sample mode: every screen works without a computer, so you can look around first. All companies and people
// here are made up, everything stays in memory, and nothing is ever sent. Answers have the same form as the
// real server's; tests/demo.test.ts compares the two.
import type { Digest } from './notices.ts';

type Any = Record<string, any>;
const ago = (days: number) => new Date(Date.now() - days * 864e5).toISOString();
const on = (days: number) => new Date(Date.now() + days * 864e5).toISOString().slice(0, 10);
const ME = 'Regards,\nAsha Verma | +91 98765 43210 | linkedin.com/in/asha-verma-sample';

const SEED: [string, string, string, number, string[], string[], string, string][] = [
  ['Backend Engineer', 'Marigold Payments', 'Bengaluru', 91, ['Python', 'FastAPI', 'PostgreSQL', 'Kafka'], ['Kubernetes'], 'careers@marigold.example', 'You will build payment services in Python and FastAPI, design PostgreSQL schemas, and work with Kafka events. Please write to careers@marigold.example with your resume and a link to something you have built.'],
  ['Software Engineer, Platform', 'Tidepool Health', 'Remote, India', 84, ['Python', 'Docker', 'AWS', 'Redis'], ['Terraform'], '', 'Our platform team runs the services that clinics rely on. You will work on Python services, Docker images and AWS infrastructure.'],
  ['Python Developer', 'Northlight Labs', 'Pune', 78, ['Python', 'Django', 'REST APIs', 'Git'], ['Celery'], 'jobs@northlight.example', 'We are looking for a Python developer to work on Django REST APIs for our logistics product. Send your resume to jobs@northlight.example.'],
  ['SDE 2, Payments', 'Cobalt Commerce', 'Hyderabad', 73, ['PostgreSQL', 'Redis', 'Kafka'], ['Java', 'Spring Boot'], '', 'You will own the checkout flow end to end, working mostly in Java with PostgreSQL, Redis and Kafka.'],
  ['Data Engineer', 'Fernway Analytics', 'Chennai', 58, ['Python', 'AWS'], ['Airflow', 'Spark', 'dbt'], '', 'Build and run data pipelines with Airflow, Spark and dbt on AWS.'],
  ['Backend Developer', 'Quillstone', 'Mumbai', 66, ['Python', 'PostgreSQL', 'Docker'], ['GraphQL'], 'hiring@quillstone.example', 'A small team building publishing tools with Python, GraphQL and PostgreSQL. Write to hiring@quillstone.example.'],
];

function fresh() {
  const jobs: Any[] = SEED.map(([title, company, location, score, matched, missing, email, description], i) => ({
    id: i + 1, source: 'Sample', external_id: String(i + 1), title, company, location, remote: location.startsWith('Remote') ? 1 : 0, url: 'https://example.com/', description, posted_at: ago(i + 1).slice(0, 10), found_at: ago(i),
    skills: [...matched, ...missing], hidden_contact: 0, score, reasons: { matched, missing, location: 'Location matches', gap: '' }, status: i === 5 ? 'applied' : 'new',
    contacts: email ? [{ id: i + 1, kind: 'email', value: email, name: '', context: description.slice(-120).replace(/^\S*\s/, ''), found_at: ago(i) }] : [], site: 'example.com', needs_description: false }));
  const drafts: Any[] = [mail(1, jobs[0], ago(0)), { ...mail(2, jobs[5], ago(6)), status: 'sent', sent_at: ago(6), thread_id: '', message_id: '' }];
  const tracker: Any[] = [track(jobs[5], 'Email', 6, [{ at: ago(6), text: 'Email sent to hiring@quillstone.example' }], on(0))];
  return { jobs, drafts, tracker, outreach: [] as Any[], next: 100 };
}
const track = (j: Any, channel: string, days: number, events: Any[], follow: string | null = on(7)): Any => ({ job_id: j.id, stage: 'applied', channel, applied_at: ago(days), follow_up_on: follow, notes: '', did_apply: channel === 'Email' ? 0 : 1, title: j.title, company: j.company, url: j.url, source: j.source, location: j.location, site: j.site, due: !!follow && follow <= on(0), events });
const mail = (id: number, j: Any, at: string, kind = 'first'): Any => ({ id, job_id: j.id, kind, to_email: j.contacts[0].value, status: 'draft', error: '', created_at: at, sent_at: null, thread_id: null, message_id: null, replied: 0, approved_at: null, auto: 0, why: '', title: j.title, company: j.company, url: j.url, source: j.source, score: j.score, context: j.contacts[0].context, has_followup: 0, stopped: 0,
  subject: `${kind === 'first' ? '' : 'Re: '}${j.title} application – Asha Verma`,
  body: kind === 'first' ? `Hi Hiring team,\n\nI saw ${j.company}'s ${j.title} opening and I'm interested in applying.\n\nI have 4 years of experience and work with ${j.reasons.matched.slice(0, 3).join(', ')}. Most recently, I built a refunds service in Python and FastAPI that handles 40,000 requests a day.\n\nMy resume is attached. Would you be open to a short call this week?\n\n${ME}`
    : `Hi Hiring team,\n\nI wanted to follow up on my note about the ${j.title} role. I'm still interested and happy to share anything else that would help.\n\n${ME}` });

let S = fresh();
export const resetDemo = () => { S = fresh(); };

const fail = (s: number, detail: string) => ({ s, b: { detail } });
const ok = (b: any = { ok: true }) => ({ s: 200, b: JSON.parse(JSON.stringify(b)) });       // a copy, as from a server

function view(j: Any, full = false): Any {
  const d = S.drafts.find(x => x.job_id === j.id && x.status !== 'discarded'), { description, ...rest } = j;
  return { ...rest, ...(full ? { description } : {}), draft: d ? { id: d.id, status: d.status, approved_at: d.approved_at } : null };
}
function log(j: Any, text: string, channel: string) {
  let t = S.tracker.find(x => x.job_id === j.id);
  if (!t) S.tracker.unshift(t = track(j, channel, 0, []));
  t.events.unshift({ at: ago(0), text }); j.status = 'applied';
}
function digest(): Digest {
  const wait = S.drafts.filter(d => d.status === 'draft').map(d => ({ id: d.id, kind: d.kind, title: d.title, company: d.company }));
  const due = S.tracker.filter(t => t.due && t.stage !== 'rejected').map(t => ({ id: t.job_id, title: t.title, company: t.company, stage: t.stage }));
  return { now: ago(0), strong: 0, best: [], drafts: wait, due, sent_today: S.drafts.filter(d => d.status === 'sent' && d.sent_at > ago(1)).length, daily_limit: 10, auto: false, gmail: true, resume_name: 'Asha_Verma.pdf', last_refresh: { at: ago(0.1) } };
}
function kit(j: Any, person: string) {
  const work = 'Built a refunds service in Python and FastAPI that handles 40,000 requests a day';
  const hi = person ? `Hi ${person.split(' ')[0]},` : 'Hi,', top = j.reasons.matched.slice(0, 3).join(', ') || 'Python', applied = S.tracker.some(t => t.job_id === j.id && t.did_apply);
  return { job: view(j, true), applied, form: { kind: 'none', url: '', window: false }, headline: `Backend Engineer | 4 years experience | ${top}`,
    proof: j.reasons.matched.map((skill: string) => ({ skill, from: ['Resume'], project: null, work: work.includes(skill) ? work : '' })),
    tips: { lead_with: j.reasons.matched, bullets: [work], missing: j.reasons.missing },
    basics: [{ label: 'Notice period', field: 'notice_period', answer: '30 days' }, { label: 'Current city', field: 'city', answer: 'Bengaluru' }],
    note: `${hi} I'm interested in the ${j.title} role at ${j.company}. I'm a Backend Engineer (4 years) working with ${top}. Happy to connect.`,
    message: `${hi}\n\nI'm interested in the ${j.title} role at ${j.company}.\n\nI have 4 years of experience and work with ${top}. Would you be open to a short chat?\n\nThanks,\nAsha Verma`,
    note_limit: 200, notes_used: S.outreach.filter(o => o.kind === 'note').length, notes_per_month: 5, sent: S.outreach.filter(o => o.job_id === j.id).map(({ job_id, ...o }) => o) };
}

export function demo(m: string, path: string, b: any): { s: number; b: any } {
  const [p, query = ''] = path.split('?'), q = (k: string) => decodeURIComponent((query.match(new RegExp(`(?:^|&)${k}=([^&]*)`))?.[1] ?? '').replace(/\+/g, ' '));
  const at = p.match(/^\/api\/(\w+)(?:\/(\d+))?(?:\/(\w+))?$/);
  if (p === '/api/answers/match') return ok(String(b?.text ?? '').split('\n').map(x => x.trim()).filter(Boolean).map(question => /notice/i.test(question) ? { question, answer: '30 days', status: 'ready', why: 'From your saved answers.', field: 'notice_period' }
    : /python/i.test(question) ? { question, answer: '4 years', status: 'ready', why: 'From your resume.', field: null } : { question, answer: '', status: 'yours', why: 'Your resume and saved answers don’t cover this.', field: null }));
  if (!at) return fail(404, 'Not found.');
  const [, kind, n, what] = at, id = Number(n), key = `${m} ${kind}${n ? '/id' : ''}${what ? '/' + what : ''}`;
  const j = S.jobs.find(x => x.id === (kind === 'tracker' || kind === 'jobs' ? id : -1)), d = kind === 'drafts' ? S.drafts.find(x => x.id === id && x.status !== 'discarded') : undefined;
  if (n && !j && !d) return fail(404, kind === 'drafts' ? 'Email not found.' : 'Job not found.');
  switch (key) {
    case 'GET digest': return ok(digest());
    case 'GET jobs': {
      const words = q('q').toLowerCase(), list = S.jobs.filter(x => x.status === 'new' && (q('contact') !== 'true' || x.contacts.length) && `${x.title} ${x.company} ${x.location}`.toLowerCase().includes(words)).sort((x, y) => y.score - x.score);
      return ok({ total: list.length, jobs: list.map(x => view(x)) });
    }
    case 'POST jobs': {
      const x = { ...S.jobs[0], id: ++S.next, external_id: b.url, title: b.title, company: b.company, location: b.location, url: b.url, description: b.description, score: b.description ? 68 : 12, reasons: { matched: b.description ? ['Python'] : [], missing: [], location: '', gap: '' }, status: 'new', contacts: [], needs_description: !b.description, posted_at: on(0), found_at: ago(0) };
      S.jobs.unshift(x); return ok(view(x));
    }
    case 'POST refresh': return ok({ at: ago(0), checked: S.jobs.length, added: 0, failed: [] });
    case 'GET jobs/id': return ok(view(j!, true));
    case 'GET jobs/id/kit': return ok(kit(j!, q('person')));
    case 'POST jobs/id/fit': return ok({ line: '' });
    case 'PUT jobs/id/description': Object.assign(j!, { description: b.description, needs_description: false, score: 68 }); j!.reasons.matched = ['Python']; return ok();
    case 'POST jobs/id/status': if (b.status === 'applied') { log(j!, 'You applied', ''); S.tracker.find(t => t.job_id === id)!.did_apply = 1; } else j!.status = b.status; return ok();
    case 'POST jobs/id/outreach': S.outreach.push({ job_id: id, person: b.person, profile_url: b.profile_url, kind: b.kind, sent_at: ago(0) }); log(j!, `LinkedIn ${b.kind} sent to ${b.person}`, 'LinkedIn'); return ok();
    case 'GET outreach': { const o = S.outreach.find(x => x.profile_url === q('profile_url')), of = S.jobs.find(x => x.id === o?.job_id); return ok(o && of ? { person: o.person, sent_at: o.sent_at, company: of.company, title: of.title } : {}); }
    case 'GET drafts': return ok(S.drafts.filter(x => x.status !== 'discarded'));
    case 'POST drafts': {
      const of = S.jobs.find(x => x.contacts.some((c: Any) => c.id === b.contact_id));
      if (!of) return fail(404, 'Contact not found.');
      if (S.drafts.some(x => x.job_id === of.id && x.status !== 'discarded')) return fail(409, 'You already have an email to this address.');
      const x = mail(++S.next, of, ago(0)); S.drafts.unshift(x); return ok({ id: x.id });
    }
    case 'PUT drafts/id': Object.assign(d!, { subject: b.subject, body: b.body }); return ok();
    case 'DELETE drafts/id': d!.status = 'discarded'; return ok();
    case 'POST drafts/id/send':
      if (d!.status !== 'draft') return fail(409, 'This email was already sent or is being sent.');
      Object.assign(d!, { subject: b.subject, body: b.body, status: 'sent', sent_at: ago(0) }); log(S.jobs.find(x => x.id === d!.job_id)!, `${d!.kind === 'first' ? 'Email' : 'Follow-up'} sent to ${d!.to_email}`, 'Email'); return ok();
    case 'POST drafts/id/followup': { d!.has_followup = 1; const x = mail(++S.next, S.jobs.find(y => y.id === d!.job_id)!, ago(0), 'followup'); S.drafts.unshift(x); return ok({ id: x.id }); }
    case 'POST drafts/id/replied': { d!.replied = 1 - d!.replied; const t = S.tracker.find(x => x.job_id === d!.job_id); if (t && d!.replied) t.stage = 'replied'; return ok(); }
    case 'POST drafts/id/stop': S.drafts.forEach(x => { if (x.to_email === d!.to_email) { x.stopped = 1; if (x.status === 'draft') x.status = 'discarded'; } }); return ok();
    case 'GET tracker': return ok(S.tracker);
    case 'PATCH tracker/id': { const t = S.tracker.find(x => x.job_id === id); if (!t) return fail(404, 'Not in your tracker.'); Object.assign(t, b); t.due = !!t.follow_up_on && t.follow_up_on <= on(0); return ok(); }
  }
  return fail(403, 'This can only be done on your computer.');
}
