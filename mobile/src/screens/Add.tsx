import { useContext, useState } from 'react';
import { ScrollView } from 'react-native';
import { call, enqueue, LinkError } from '../link.ts';
import { readShare } from '../share.ts';
import { App, Btn, Field, T } from '../ui.tsx';

export default function Add({ text }: { text?: string }) {
  const { say, back, open, refresh } = useContext(App), [j, setJ] = useState(() => readShare(text ?? ''));
  const F = (k: keyof typeof j) => (v: string) => setJ({ ...j, [k]: v });
  const setLink = (v: string) => { const g = readShare(v); setJ({ ...j, url: v, title: j.title || g.title }); };
  const save = async () => {
    const job = { url: j.url.trim(), title: j.title.trim(), company: j.company.trim(), location: j.location.trim(), description: j.description.trim() };
    if (!/^https?:\/\/\S+$/i.test(job.url)) throw new Error('Paste the full link to the job, starting with https.');
    if (job.title.length < 2 || !job.company) throw new Error('Add the job title and company.');
    try { const r = await call('POST', '/api/jobs', job); await refresh(); say(`Added. Match score: ${r.score}.`); back(); open({ at: 'job', id: r.id }); }
    catch (e) {
      if (!(e instanceof LinkError) || (e.kind !== 'away' && e.kind !== 'unsure')) throw e;
      await enqueue(job); say('Saved on this phone. It will be added when your computer is in reach.'); back(); void refresh();
    }
  };
  return (
    <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: 16, gap: 14, paddingBottom: 40 }}>
      <T kind="title">{text ? 'Save this job' : 'Add a job'}</T>
      <T kind="soft">{text ? 'Check what was read from the link you shared.' : 'You can also tap Share on a job in LinkedIn or Naukri and choose Job agent.'} The app doesn’t open the link.</T>
      <Field label="Link" value={j.url} onChange={setLink} type="url" hint="https://" /><Field label="Job title" value={j.title} onChange={F('title')} /><Field label="Company" value={j.company} onChange={F('company')} /><Field label="Location (optional)" value={j.location} onChange={F('location')} />
      <Field label="Job description (needed for a real score)" value={j.description} onChange={F('description')} lines={7} hint="Copy it from the job page and paste it here" />
      <Btn label="Save job" kind="main" onPress={save} busyLabel="Saving…" />
    </ScrollView>
  );
}
