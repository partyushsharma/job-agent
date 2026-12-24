import { CameraView, useCameraPermissions } from 'expo-camera';
import { useContext, useRef, useState } from 'react';
import { Platform, ScrollView, View } from 'react-native';
import { SITE } from '../about.ts';
import { connect, startSample } from '../link.ts';
import { App, Btn, Card, Field, Notice, openLink, T } from '../ui.tsx';

export default function Connect({ onDone, shared }: { onDone: () => void; shared: boolean }) {
  const { say } = useContext(App), [perm, ask] = useCameraPermissions(), [scan, setScan] = useState(false), [paste, setPaste] = useState(false), [code, setCode] = useState(''), [error, setError] = useState(''), busy = useRef(false);
  const name = (Platform.constants as { Model?: string })?.Model ?? 'Phone';
  const use = async (text: string) => {
    if (busy.current) return;                        // the camera reports the same code many times a second
    busy.current = true; setScan(false); setError('');
    try { const p = await connect(text, name); say(`Connected to ${p.computer}.`); onDone(); } catch (e) { setError(e instanceof Error ? e.message : 'Pairing didn’t work.'); } finally { busy.current = false; }
  };
  const start = async () => { setError(''); const p = perm?.granted ? perm : await ask(); if (p.granted) setScan(true); else setError('Allow the camera to scan the code, or paste the code as text.'); };
  return (
    <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: 20, gap: 16, flexGrow: 1, justifyContent: 'center' }}>
      <T kind="title">Connect your computer</T>
      {shared && <Notice>Connect first, then share the job again.</Notice>}
      <T>Job agent runs on your computer. This app shows your matches, lets you approve emails, and saves jobs you share.</T>
      <T>On your computer, open Job agent, go to Setup and choose “Connect a phone”. Both need to be on the same Wi-Fi.</T>
      {!!SITE && <Btn label="Get Job agent for your computer" onPress={() => openLink(SITE)} />}
      {!!error && <Notice>{error}</Notice>}
      {scan ? <View style={{ gap: 12 }}><View style={{ height: 320, borderRadius: 16, overflow: 'hidden' }}><CameraView style={{ flex: 1 }} facing="back" barcodeScannerSettings={{ barcodeTypes: ['qr'] }} onBarcodeScanned={r => { void use(r.data); }} /></View><Btn label="Stop scanning" onPress={() => setScan(false)} /></View>
        : <Btn label="Scan code" kind="main" onPress={start} />}
      {paste ? <><Field label="Pairing code" value={code} onChange={setCode} type="default" lines={3} hint="JOBAGENT1:…" /><Btn label="Connect" onPress={() => use(code)} busyLabel="Connecting…" /></> : <Btn label="Paste the code instead" kind="quiet" onPress={() => setPaste(true)} />}
      <Card><T kind="head">Just looking?</T><T kind="soft">Try the app with made-up jobs and emails. You don’t need a computer, and nothing is really sent.</T><Btn label="Try it with sample jobs" onPress={async () => { await startSample(); onDone(); }} /></Card>
    </ScrollView>
  );
}
