import { useContext, useEffect, useState } from 'react';
import { ScrollView, View } from 'react-native';
import { call } from '../link.ts';
import { useLoad } from '../load.ts';
import { App, Btn, Card, copy, CopyLine, day, Empty, Field, Notice, openLink, Row, Score, T, useTheme } from '../ui.tsx';
import type { Job } from './Jobs.tsx';

type Kit = { job: Job; applied: boolean; headline: string; tips: { lead_with: string[]; bullets: string[]; missing: string[] }; basics: { label: string; answer: string }[]; note: string; message: string; note_limit: number; notes_used: number; notes_per_month: number; sent: { person: string; kind: string; sent_at: string }[] };
type Answer = { question: string; answer: string; status: 'ready' | 'yours'; why: string };

export default function JobPage({ id }: { id: number }) {
  const [person, setPerson] = useState(''), [who, setWho] = useState('');
  const { data: k, error, load } = useLoad<Kit>(`/api/jobs/${id}/kit?person=${encodeURIComponent(who)}`);
  const { say, open, back, refresh } = useContext(App), [desc, setDesc] = useState(''), [full, setFull] = useState(false);
  if (!k) return <Empty>{error || 'Loading…'}</Empty>;
  const j = k.job, email = j.contacts.find(x => x.kind === 'email'), phone = j.contacts.find(x => x.kind === 'phone');
  const mark = async (status: string, msg: string) => { await call('POST', `/api/jobs/${id}/status`, { status }); await refresh(); say(msg); };
  const answers = k.basics.filter(b => b.answer);
  return (
    <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: 16, gap: 14, paddingBottom: 40 }}>
      {!!error && <Notice>{error}</Notice>}
      <View style={{ flexDirection: 'row', gap: 12 }}><View style={{ flex: 1, gap: 2 }}><T kind="title">{j.title}</T><T kind="soft">{[j.company, j.location].filter(Boolean).join(' · ')}</T></View><Score n={j.score} /></View>
      <Row>
        {j.draft ? j.draft.status === 'draft' && <Btn label="Review email" kind="main" onPress={() => open({ at: 'draft', id: j.draft!.id })} />
          : email && <Btn label="Write email" kind="main" busyLabel="Writing…" onPress={async () => { const d = await call('POST', '/api/drafts', { contact_id: email.id }); await refresh(); await load(); open({ at: 'draft', id: d.id }); }} />}
        <Btn label={`Open on ${j.site}`} kind={j.draft || email ? 'plain' : 'main'} onPress={() => openLink(j.url)} />
        {k.applied ? <T kind="soft">You applied</T> : <Btn label="I applied" onPress={async () => { await mark('applied', 'Added to your tracker. You’ll get a reminder in 7 days.'); await load(); }} />}
        {j.status === 'new' && <Btn label="Skip" kind="quiet" onPress={async () => { await mark('skipped', 'Skipped.'); back(); }} />}
      </Row>
      {j.needs_description && <Card><T kind="head">Add the job description</T><T kind="soft">Copy it from {j.site} and paste it here. The score can’t reflect this job without it.</T><Field label="Job description" value={desc} onChange={setDesc} lines={5} /><Btn label="Save" kind="main" onPress={async () => { await call('PUT', `/api/jobs/${id}/description`, { description: desc }); await load(); }} /></Card>}
      {(email || phone) && <Card><T kind="head">Contact in the post</T>{[email, phone].map(x => x && <View key={x.id}><T style={{ fontWeight: '600' }}>{x.value}</T><T kind="soft">“…{x.context}…”</T></View>)}</Card>}
      <Card>
        <T kind="head">Resume for this job</T>
        <T>{k.tips.lead_with.length ? `List these skills first: ${k.tips.lead_with.join(', ')}` : 'No skills in your resume match this job yet.'}</T>
        {k.tips.bullets.length > 0 && <T style={{ fontWeight: '600' }}>Move these points to the top:</T>}
        {k.tips.bullets.map(b => <T key={b}>• {b}</T>)}
        {k.tips.missing.length > 0 && <T kind="soft">It also asks for {k.tips.missing.join(', ')}. Add these only if you have them.</T>}
      </Card>
      <Questions site={j.site}>{answers.map(b => <CopyLine key={b.label} label={b.label} text={b.answer} />)}<CopyLine label="Naukri resume headline" text={k.headline} /></Questions>
      <Recruiter k={k} id={id} person={person} setPerson={setPerson} rename={() => setWho(person.trim())} done={load} />
      {!!j.description && <Card><T kind="head">Job description</T><T lines={full ? undefined : 8}>{j.description}</T><Btn label={full ? 'Show less' : 'Show all'} kind="quiet" onPress={() => setFull(!full)} /></Card>}
    </ScrollView>
  );
}

function Questions({ site, children }: { site: string; children: React.ReactNode }) {
  const [text, setText] = useState(''), [list, setList] = useState<Answer[]>([]), c = useTheme();
  return <Card>
    <T kind="head">Screening questions</T><T kind="soft">Paste what {site} asks, one question per line. Anything your resume and saved answers don’t cover is left to you.</T>
    <Field label="Questions" value={text} onChange={setText} lines={3} hint="What is your notice period?" />
    <Btn label="Get answers" onPress={async () => setList(await call('POST', '/api/answers/match', { text }))} />
    {list.map(a => a.status === 'ready' ? <CopyLine key={a.question} label={a.question} text={a.answer} /> : <View key={a.question} style={{ borderLeftWidth: 3, borderColor: c.warn, paddingLeft: 12 }}><T style={{ fontWeight: '600' }}>{a.question}</T><T kind="soft">Needs your answer. {a.why}</T></View>)}
    {children}
  </Card>;
}

function Recruiter({ k, id, person, setPerson, rename, done }: { k: Kit; id: number; person: string; setPerson: (s: string) => void; rename: () => void; done: () => Promise<void> }) {
  const { say, refresh } = useContext(App), [url, setUrl] = useState(''), [note, setNote] = useState(k.note), [msg, setMsg] = useState(k.message), [warn, setWarn] = useState('');
  useEffect(() => { setNote(k.note); }, [k.note]);
  useEffect(() => { setMsg(k.message); }, [k.message]);
  const profile = () => { if (!/^https:\/\/([\w-]+\.)?linkedin\.com\/in\//i.test(url.trim())) throw new Error('Paste the recruiter’s profile link first.'); return url.trim(); };
  // Copies, then opens their profile. You paste and send: LinkedIn bans apps that do it for you.
  const go = (text: string) => async () => { const u = profile(); await copy(text); say('Copied. Paste it on LinkedIn.'); await openLink(u); };
  const sent = (kind: string) => async () => { await call('POST', `/api/jobs/${id}/outreach`, { person: person.trim() || 'the recruiter', profile_url: profile(), kind }); await refresh(); await done(); say('Added to your tracker.'); };
  const known = async () => { if (!url.trim()) return setWarn(''); try { const r = await call('GET', '/api/outreach?profile_url=' + encodeURIComponent(url.trim())); setWarn(r.person ? `You already wrote to ${r.person} on ${day(r.sent_at)} about ${r.company}.` : ''); } catch { /* shown when they try to send */ } };
  return <Card>
    <T kind="head">Message the recruiter on LinkedIn</T><T kind="soft">You paste and send it yourself. LinkedIn restricts accounts that use tools to send messages.</T>
    {k.sent.map(s => <T key={s.person + s.sent_at} kind="soft">{s.kind === 'note' ? 'Note' : 'Message'} sent to {s.person} on {day(s.sent_at)}</T>)}
    <Btn label="Find recruiters at this company" onPress={() => openLink('https://www.linkedin.com/search/results/people/?keywords=' + encodeURIComponent(`${k.job.company} recruiter`))} />
    <Field label="Recruiter’s name" value={person} onChange={setPerson} onDone={rename} hint="Priya Nair" />
    <Field label="Profile link" value={url} onChange={setUrl} onDone={known} type="url" hint="https://www.linkedin.com/in/…" note={warn ? <T kind="bad">{warn}</T> : null} />
    <Field label="Note with a connection request" value={note} onChange={setNote} lines={5} note={<T kind={note.length > k.note_limit ? 'bad' : 'soft'}>{note.length} of {k.note_limit} characters. Notes recorded in 30 days: {k.notes_used}. Free accounts get about {k.notes_per_month} a month.</T>} />
    <Row><Btn label="Copy note, open profile" kind="main" onPress={go(note)} /><Btn label="I sent it" onPress={sent('note')} /></Row>
    <Field label="Direct message, if you’re already connected" value={msg} onChange={setMsg} lines={8} />
    <Row><Btn label="Copy message, open profile" onPress={go(msg)} /><Btn label="I sent it" onPress={sent('message')} /></Row>
  </Card>;
}
