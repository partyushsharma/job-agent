import { useContext, useEffect, useState } from 'react';
import { FlatList, RefreshControl, View } from 'react-native';
import { call, queued } from '../link.ts';
import { useLoad } from '../load.ts';
import { App, Btn, Card, Chip, day, Empty, Field, Notice, Row, Score, T, useTheme } from '../ui.tsx';

export type Job = { id: number; title: string; company: string; location: string; site: string; url: string; source: string; score: number; posted_at: string | null; status: string; description?: string; needs_description: boolean; hidden_contact: number; draft: { id: number; status: string } | null; contacts: { id: number; kind: string; value: string; context: string }[]; reasons: { matched?: string[]; missing?: string[]; location?: string; gap?: string; note?: string } };

export default function Jobs() {
  const c = useTheme(), { open, say, version } = useContext(App);
  const [text, setText] = useState(''), [q, setQ] = useState(''), [email, setEmail] = useState(false), [limit, setLimit] = useState(40), [waiting, setWaiting] = useState(0);
  const { data, error, busy, load } = useLoad<{ total: number; jobs: Job[] }>(`/api/jobs?limit=${limit}&contact=${email}&q=${encodeURIComponent(q)}`);
  useEffect(() => { const t = setTimeout(() => setQ(text.trim()), 350); return () => clearTimeout(t); }, [text]);
  useEffect(() => { void queued().then(x => setWaiting(x.length)); }, [busy, version]);
  const find = async () => {
    const r = await call('POST', '/api/refresh');
    await load(); say(r.busy ? 'Your computer is already checking.' : `${r.added} new jobs found.`);
  };
  return (
    <FlatList data={data?.jobs ?? []} keyExtractor={j => String(j.id)} keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: 16, gap: 12 }}
      refreshControl={<RefreshControl refreshing={busy && !!data} onRefresh={load} colors={[c.main]} />}
      ListHeaderComponent={<View style={{ gap: 12 }}>
        <Row style={{ justifyContent: 'space-between' }}><T kind="title">Your matches</T><Btn label="Add a job" onPress={() => open({ at: 'add' })} /></Row>
        {!!error && <Notice>{error}</Notice>}
        {waiting > 0 && <Notice>{waiting === 1 ? '1 saved job will be added when your computer is in reach.' : `${waiting} saved jobs will be added when your computer is in reach.`}</Notice>}
        <Field label="Search" value={text} onChange={setText} hint="Title, company or place" />
        <Row><Chip label="Has an email" on={email} onPress={() => setEmail(!email)} /><Btn label="Find new jobs" kind="quiet" onPress={find} busyLabel="Checking…" /></Row>
      </View>}
      renderItem={({ item: j }) => (
        <Card onPress={() => open({ at: 'job', id: j.id })} label={`${j.title} at ${j.company}, score ${j.score}`}>
          <View style={{ flexDirection: 'row', gap: 12 }}><Score n={j.score} /><View style={{ flex: 1, gap: 2 }}>
            <T kind="head">{j.title}</T><T kind="soft">{[j.company, j.location, j.site, day(j.posted_at)].filter(Boolean).join(' · ')}</T>
          </View></View>
          <T kind="soft" style={{ color: c.ink }}>{j.reasons.note || (j.needs_description && 'Add the job description to get a real score') || [j.reasons.matched?.length ? `You have ${j.reasons.matched.slice(0, 6).join(', ')}` : 'No matching skills found', j.reasons.gap].filter(Boolean).join('. ')}</T>
          {(j.draft || j.contacts.some(x => x.kind === 'email')) && <T kind="soft" style={{ color: c.main, fontWeight: '600' }}>{j.draft ? (j.draft.status === 'draft' ? 'Email ready to review' : 'Email sent') : 'Lists an email'}</T>}
        </Card>)}
      ListEmptyComponent={busy ? <Empty>Loading your jobs…</Empty> : error ? undefined : <Empty>No jobs match. Try another search, or share a job from LinkedIn or Naukri.</Empty>}
      ListFooterComponent={data && data.total > data.jobs.length && limit < 200 ? <Btn label={`Show more of ${data.total}`} onPress={() => setLimit(Math.min(200, limit + 40))} /> : undefined} />
  );
}
