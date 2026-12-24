import { useContext, useEffect, useState } from 'react';
import { Platform, ScrollView, Switch, View } from 'react-native';
import { EMAIL, SITE } from '../about.ts';
import { alertsOn, setAlerts } from '../background.ts';
import { disconnect, isSample, type Pair } from '../link.ts';
import type { Digest } from '../notices.ts';
import { App, Btn, Card, Notice, openLink, Row, T, useTheme, write as writeTo } from '../ui.tsx';
import app from '../../app.json';

export default function Settings({ pair, digest, problem, onLeave }: { pair: Pair; digest: Digest | null; problem: string; onLeave: () => void }) {
  const c = useTheme(), { say, confirm, refresh } = useContext(App), [on, setOn] = useState(false), sample = isSample();
  const leave = async () => { await setAlerts(false); await disconnect(); onLeave(); };
  useEffect(() => { alertsOn().then(setOn, () => setOn(false)); }, []);
  const flip = async (v: boolean) => { setOn(v); try { const r = await setAlerts(v); setOn(r); if (v && !r) say(Platform.OS === 'web' ? 'Notifications only work in the Android app.' : 'Allow notifications for Job agent in Android settings, then try again.'); } catch { setOn(!v); say('Could not change notifications.'); } };
  return (
    <ScrollView contentContainerStyle={{ padding: 16, gap: 14 }}>
      <T kind="title">Settings</T>
      {sample ? <Card><T kind="head">Sample jobs</T><T kind="soft">These jobs, people and emails are made up. Connect your computer to see your own matches.</T><Btn label="Connect my computer" kind="main" onPress={leave} /></Card>
      : <Card><T kind="head">{pair.computer}</T>{problem ? <Notice>{problem}</Notice> : <T kind="soft">Connected.{digest?.last_refresh ? ` Jobs last checked ${new Date(digest.last_refresh.at).toLocaleString()}.` : ''}</T>}<Btn label="Check connection" busyLabel="Checking…" onPress={async () => { say(await refresh() ? 'Connected.' : 'Can’t reach your computer.'); }} /></Card>}
      <Card><View style={{ flexDirection: 'row', alignItems: 'center', gap: 12 }}><View style={{ flex: 1 }}><T kind="head">Notifications</T><T kind="soft">New matches of 70 or more, emails to review, and follow-ups. Android checks now and then, at most every 15 minutes, and only while your computer is in reach.</T></View>
        <Switch accessibilityLabel="Notifications" value={on} onValueChange={flip} trackColor={{ true: c.main, false: c.line }} thumbColor="#ffffff" /></View></Card>
      <Card><T kind="head">On your computer</T><T kind="soft">Change your resume, target roles, saved answers and Gmail in Setup there.</T></Card>
      <Card><T kind="head">About</T><T kind="soft">Job agent {app.expo.version}. This phone keeps only the connection to your computer and any jobs waiting to be saved. The people who make the app receive nothing.</T>
        <Row>{!!SITE && <><Btn label="Privacy policy" kind="quiet" onPress={() => openLink(SITE + '/privacy.html')} /><Btn label="Terms" kind="quiet" onPress={() => openLink(SITE + '/terms.html')} /><Btn label="Help" kind="quiet" onPress={() => openLink(SITE + '/help.html')} /></>}{!!EMAIL && <Btn label="Contact" kind="quiet" onPress={() => writeTo(EMAIL, 'Job agent for Android', '')} />}</Row></Card>
      {!sample && <Btn label="Disconnect and delete this phone’s data" onPress={() => confirm({ title: 'Disconnect this phone?', body: 'This deletes the connection and any jobs still waiting on this phone. Also choose Remove in Setup on your computer. To delete your resume and jobs, choose “Delete everything” in Setup there.', yes: 'Disconnect', run: leave })} />}
    </ScrollView>
  );
}
