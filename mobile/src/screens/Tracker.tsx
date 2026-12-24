import { useContext, useState } from 'react';
import { RefreshControl, ScrollView, View } from 'react-native';
import { call } from '../link.ts';
import { useLoad } from '../load.ts';
import { App, Btn, Card, Chip, day, Empty, Field, isoIn, Notice, Row, T, useTheme } from '../ui.tsx';
import type { Draft } from './Review.tsx';

type Track = { job_id: number; stage: string; title: string; company: string; location: string; applied_at: string; follow_up_on: string | null; notes: string; due: boolean; events: { at: string; text: string }[] };
const STAGES: Record<string, string> = { applied: 'Waiting', replied: 'Replied', interview: 'Interview', offer: 'Offer', rejected: 'Rejected' };

export default function Tracker() {
  const c = useTheme(), [stage, setStage] = useState('all'), { data, error, busy, load } = useLoad<Track[]>('/api/tracker'), mails = useLoad<Draft[]>('/api/drafts');
  const rows = data ?? [], shown = rows.filter(r => stage === 'all' || (stage === 'due' ? r.due : r.stage === stage)), due = rows.filter(r => r.due).length;
  const reload = async () => { await Promise.all([load(), mails.load()]); };
  return (
    <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: 16, gap: 12, paddingBottom: 40 }} refreshControl={<RefreshControl refreshing={busy && !!data} onRefresh={reload} colors={[c.main]} />}>
      <T kind="title">Tracker</T>
      {!!error && <Notice>{error}</Notice>}
      {rows.length > 0 && <Row><Chip label={`All ${rows.length}`} on={stage === 'all'} onPress={() => setStage('all')} />{due > 0 && <Chip label={`Follow up ${due}`} on={stage === 'due'} onPress={() => setStage('due')} />}
        {Object.entries(STAGES).map(([k, v]) => { const n = rows.filter(r => r.stage === k).length; return n ? <Chip key={k} label={`${v} ${n}`} on={stage === k} onPress={() => setStage(k)} /> : null; })}</Row>}
      {shown.map(r => <TrackCard key={r.job_id} r={r} mails={(mails.data ?? []).filter(m => m.job_id === r.job_id && m.status !== 'draft')} reload={reload} />)}
      {data && !shown.length && <Empty>{rows.length ? 'No jobs in this stage.' : 'Nothing here yet. Jobs appear once you send an email, message a recruiter or tap “I applied”.'}</Empty>}
      {!data && !error && <Empty>Loading…</Empty>}
    </ScrollView>
  );
}

function TrackCard({ r, mails, reload }: { r: Track; mails: Draft[]; reload: () => Promise<void> }) {
  const { open, refresh, say } = useContext(App), [more, setMore] = useState(false), [notes, setNotes] = useState(r.notes);
  const save = async (b: object) => { await call('PATCH', `/api/tracker/${r.job_id}`, b); await Promise.all([reload(), refresh()]); };
  return (
    <Card>
      <T kind="head">{r.company}: {r.title}</T>
      <T kind="soft">{[STAGES[r.stage], r.location, `started ${day(r.applied_at)}`, !r.due && r.follow_up_on && `reminder ${day(r.follow_up_on)}`].filter(Boolean).join(' · ')}</T>
      {r.due && <Notice><T>{r.stage === 'applied' ? 'No reply yet? Time to follow up.' : 'You asked to be reminded about this.'}</T><Row><Btn label="In 7 days" onPress={() => save({ follow_up_on: isoIn(7) })} /><Btn label="Clear" kind="quiet" onPress={() => save({ follow_up_on: null })} /></Row></Notice>}
      {mails.map(m => { const age = (Date.now() - +new Date(m.sent_at ?? 0)) / 864e5, can = m.status === 'sent' && m.kind === 'first' && !m.replied && !m.has_followup && !m.stopped; return (
        <View key={m.id} style={{ gap: 6 }}><T kind="soft">{m.kind === 'followup' ? 'Follow-up' : 'Email'} to {m.to_email} · {day(m.sent_at)}{m.replied ? ' · Replied' : ''}</T>{!!m.error && <T kind="bad">{m.error}</T>}
          <Row>{can && age >= 5 && <Btn label="Write follow-up" kind="main" onPress={async () => { const d = await call('POST', `/api/drafts/${m.id}/followup`); await refresh(); open({ at: 'draft', id: d.id }); }} />}{!m.replied && m.status === 'sent' && <Btn label="They replied" onPress={async () => { await call('POST', `/api/drafts/${m.id}/replied`); await Promise.all([reload(), refresh()]); }} />}</Row></View>); })}
      <Row><Btn label="Open job" onPress={() => open({ at: 'job', id: r.job_id })} /><Btn label={more ? 'Less' : 'Update'} kind="quiet" onPress={() => setMore(!more)} /></Row>
      {more && <View style={{ gap: 10 }}>
        <T style={{ fontWeight: '600' }}>Stage</T><Row>{Object.entries(STAGES).map(([k, v]) => <Chip key={k} label={v} on={r.stage === k} onPress={() => { save({ stage: k }).catch(e => say(e.message)); }} />)}</Row>
        <Field label="Notes" value={notes} onChange={setNotes} lines={3} onDone={() => { if (notes !== r.notes) save({ notes }).then(() => say('Notes saved.'), e => say(e.message)); }} />
        {r.events.map((e, i) => <T key={i} kind="soft">{day(e.at)}: {e.text}</T>)}
      </View>}
    </Card>
  );
}
