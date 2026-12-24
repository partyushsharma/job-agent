import { useContext, useEffect, useState } from 'react';
import { RefreshControl, ScrollView } from 'react-native';
import type { Digest } from '../notices.ts';
import { EMAIL } from '../about.ts';
import { call, isSample } from '../link.ts';
import { useLoad } from '../load.ts';
import { App, Btn, Card, copy, Empty, Field, Notice, openLink, Row, T, useTheme, write } from '../ui.tsx';

export type Draft = { id: number; job_id: number; kind: string; to_email: string; subject: string; body: string; status: string; error: string; sent_at: string | null; title: string; company: string; url: string; score: number; context: string | null; approved_at: string | null; replied: number; has_followup: number; stopped: number };

export default function Review({ digest }: { digest: Digest | null }) {
  const c = useTheme(), { open } = useContext(App), { data, error, busy, load } = useLoad<Draft[]>('/api/drafts');
  const list = (data ?? []).filter(d => d.status === 'draft');
  return (
    <ScrollView contentContainerStyle={{ padding: 16, gap: 12 }} refreshControl={<RefreshControl refreshing={busy && !!data} onRefresh={load} colors={[c.main]} />}>
      <T kind="title">Emails to review</T>
      <T kind="soft">{digest?.auto ? 'Your computer sends the best matches itself. The rest wait for you.' : 'Nothing is sent until you approve it.'}{digest ? ` ${digest.sent_today} of ${digest.daily_limit} sent in the last 24 hours.` : ''}</T>
      {!!error && <Notice>{error}</Notice>}
      {digest && !digest.gmail && list.length > 0 && <Notice>Gmail isn’t connected. Connect it in Setup on your computer to send from here.</Notice>}
      {list.map(d => <Card key={d.id} onPress={() => open({ at: 'draft', id: d.id })} label={`Review email to ${d.company}`}><T kind="head">{d.company}: {d.title}</T><T kind="soft">{d.kind === 'followup' ? 'Follow-up to' : 'To'} {d.to_email}{d.approved_at ? ' · Scheduled on your computer' : ''}</T><T kind="soft" lines={3} style={{ color: c.ink }}>{d.body.split('\n\n').slice(1).join(' ')}</T></Card>)}
      {data && !list.length && <Empty>Nothing to review. New drafts appear here when a strong match lists an email.</Empty>}
      {!data && !error && <Empty>Loading…</Empty>}
    </ScrollView>
  );
}

export function DraftPage({ id, digest }: { id: number; digest: Digest | null }) {
  const { say, confirm, back, refresh } = useContext(App), { data, error, load } = useLoad<Draft[]>('/api/drafts');
  const d = data?.find(x => x.id === id), [subject, setSubject] = useState(''), [body, setBody] = useState(''), [ready, setReady] = useState(false);
  useEffect(() => { if (d && !ready) { setSubject(d.subject); setBody(d.body); setReady(true); } }, [d, ready]);
  if (!d) return <Empty>{error || (data ? 'This email is no longer here.' : 'Loading…')}</Empty>;
  if (d.status !== 'draft') return <Empty>{d.status === 'sent' ? 'This email was sent.' : d.error || 'This email is being sent.'}</Empty>;
  const text = { subject, body }, save = async () => { if (ready && (subject !== d.subject || body !== d.body)) { try { await call('PUT', `/api/drafts/${id}`, text); await load(); } catch (e) { say(e instanceof Error ? e.message : 'Not saved.'); } } };
  const send = () => confirm({ title: 'Send this email?', body: isSample() ? 'This is sample mode, so nothing is really sent.' : `To ${d.to_email} at ${d.company}, with ${digest?.resume_name ?? 'your resume'} attached. This can’t be undone.`, yes: 'Send',
    run: async () => { try { await call('POST', `/api/drafts/${id}/send`, text); say(isSample() ? 'Marked as sent. This is sample mode, so no email went out.' : `Sent to ${d.to_email}.`); back(); } finally { await refresh(); await load(); } } });
  return (
    <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: 16, gap: 14, paddingBottom: 40 }}>
      <T kind="title">{d.company}</T><T kind="soft">{d.title}{'\n'}{d.kind === 'followup' ? 'Follow-up to' : 'To'} {d.to_email}</T>
      {!!(error || d.error) && <Notice>{error || d.error}</Notice>}
      {d.context && d.context !== 'Added by you' && d.kind === 'first' && <Card><T kind="head">Check what the post asks for</T><T kind="soft">“…{d.context}…”</T><Btn label="Open the post" onPress={() => openLink(d.url)} /></Card>}
      <Field label="Subject" value={subject} onChange={setSubject} onDone={save} /><Field label="Message" value={body} onChange={setBody} onDone={save} lines={14} />
      <T kind="soft">Attached: {digest?.resume_name ?? 'your resume'}</T>
      {digest && !digest.gmail && <Notice>Connect Gmail in Setup on your computer to send from here.</Notice>}
      <Row><Btn label="Approve and send" kind="main" disabled={!digest?.gmail} onPress={send} /><Btn label="Copy text" onPress={async () => { await copy(`${subject}\n\n${body}`); say('Copied.'); }} /></Row>
      <Row><Btn label="Discard" kind="quiet" onPress={async () => { await call('DELETE', `/api/drafts/${id}`); await refresh(); say('Discarded.'); back(); }} />
        <Btn label="Never contact" kind="quiet" onPress={() => confirm({ title: `Never contact ${d.to_email}?`, body: 'This removes the draft and blocks any future email to this address.', yes: 'Never contact', run: async () => { await call('POST', `/api/drafts/${id}/stop`); await refresh(); back(); } })} />
        {!!EMAIL && <Btn label="Report this text" kind="quiet" onPress={() => write(EMAIL, 'Problem with a suggested email', `What is wrong with it?\n\n\nThe text (remove anything private):\n\n${body}`)} />}</Row>
    </ScrollView>
  );
}
