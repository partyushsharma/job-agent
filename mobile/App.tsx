import * as Notifications from 'expo-notifications';
import { clearSharedPayloads, getSharedPayloads } from 'expo-sharing';
import { StatusBar } from 'expo-status-bar';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AppState, BackHandler, KeyboardAvoidingView, Platform, Pressable, Text, View } from 'react-native';
import { SafeAreaProvider, useSafeAreaInsets } from 'react-native-safe-area-context';
import { check } from './src/background.ts';
import { current, isSample, type Pair } from './src/link.ts';
import type { Digest } from './src/notices.ts';
import Add from './src/screens/Add.tsx';
import Connect from './src/screens/Connect.tsx';
import JobPage from './src/screens/JobPage.tsx';
import Jobs from './src/screens/Jobs.tsx';
import Review, { DraftPage } from './src/screens/Review.tsx';
import Settings from './src/screens/Settings.tsx';
import Tracker from './src/screens/Tracker.tsx';
import { App, Btn, Confirm, useTheme, type Ask, type Screen, type Tab } from './src/ui.tsx';

const phone = Platform.OS === 'android';
const TABS: [Tab, string][] = [['jobs', 'Jobs'], ['review', 'Review'], ['tracker', 'Tracker'], ['settings', 'Settings']];

export default function Root() { return <SafeAreaProvider><Main /></SafeAreaProvider>; }

function Main() {
  const c = useTheme(), edge = useSafeAreaInsets();
  const [pair, setPair] = useState<Pair | null | undefined>(undefined), [tab, setTab] = useState<Tab>('jobs'), [stack, setStack] = useState<Screen[]>([]), [digest, setDigest] = useState<Digest | null>(null);
  const [toast, setToast] = useState(''), [ask, setAsk] = useState<Ask | null>(null), [problem, setProblem] = useState(''), [missed, setMissed] = useState(false), [version, setVersion] = useState(0), timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const say = useCallback((m: string) => { setToast(m); clearTimeout(timer.current); timer.current = setTimeout(() => setToast(''), 5000); }, []);
  const open = useCallback((s: Screen) => setStack(x => [...x, s]), []), back = useCallback(() => setStack(x => x.slice(0, -1)), []);
  const refresh = useCallback(async () => {
    try { const d = await check(true); if (d) setDigest(d); setProblem(''); return true; }
    catch (e) { setProblem(e instanceof Error ? e.message : 'Can’t reach your computer.'); return false; }
    finally { setVersion(v => v + 1); }               // every open screen loads again
  }, []);
  const ctx = useMemo(() => ({ say, confirm: setAsk, open, back, refresh, version }), [say, open, back, refresh, version]);
  const goTab = useCallback((t: Tab) => { setTab(t); setStack([]); }, []);

  // A job shared from another app. Only its text is read; the link inside is not followed.
  const takeShare = useCallback(async () => {
    if (!phone) return;
    const text = getSharedPayloads().map(p => p.value).join('\n').trim();
    if (!text) return;
    clearSharedPayloads();
    if (await current()) setStack([{ at: 'add', text: text.slice(0, 20000) }]); else setMissed(true);
  }, []);

  useEffect(() => {
    void current().then(p => { setPair(p); if (p) void refresh(); });
    void takeShare().catch(() => {});
    const s = AppState.addEventListener('change', x => { if (x === 'active') { void refresh(); void takeShare().catch(() => {}); } });
    if (!phone) return () => s.remove();
    const follow = (r: Notifications.NotificationResponse | null) => { const go = r?.notification.request.content.data?.go; if (TABS.some(t => t[0] === go)) { goTab(go as Tab); Notifications.clearLastNotificationResponse(); } };
    follow(Notifications.getLastNotificationResponse());
    const n = Notifications.addNotificationResponseReceivedListener(follow);
    return () => { s.remove(); n.remove(); };
  }, [refresh, takeShare, goTab]);

  useEffect(() => {
    const b = BackHandler.addEventListener('hardwareBackPress', () => { if (stack.length) { back(); return true; } if (tab !== 'jobs' && pair) { setTab('jobs'); return true; } return false; });
    return () => b.remove();
  }, [stack.length, tab, pair, back]);

  const top = stack[stack.length - 1], badge: Partial<Record<Tab, number>> = { review: digest?.drafts.length, tracker: digest?.due.length };
  const over = !pair ? null : top?.at === 'job' ? <JobPage key={'j' + top.id} id={top.id} /> : top?.at === 'draft' ? <DraftPage key={'d' + top.id} id={top.id} digest={digest} /> : top?.at === 'add' ? <Add key={'a' + (top.text ?? '')} text={top.text} /> : null;
  const page = pair === undefined ? null
    : !pair ? <Connect shared={missed} onDone={() => { void current().then(p => { setPair(p); setMissed(false); void refresh(); }); }} />
    : tab === 'jobs' ? <Jobs /> : tab === 'review' ? <Review digest={digest} /> : tab === 'tracker' ? <Tracker /> : <Settings pair={pair} digest={digest} problem={problem} onLeave={() => { setPair(null); setDigest(null); setTab('jobs'); setStack([]); }} />;

  return (
    <App.Provider value={ctx}>
      <StatusBar style="auto" />
      <KeyboardAvoidingView behavior="padding" style={{ flex: 1, backgroundColor: c.bg, paddingTop: edge.top }}>
        {pair && isSample() && <View style={{ backgroundColor: c.warnBg, paddingHorizontal: 16, paddingVertical: 8 }}><Text style={{ color: c.warn, fontSize: 14, textAlign: 'center' }}>Sample mode. Everything here is made up.</Text></View>}
        {top && <View style={{ paddingHorizontal: 8, flexDirection: 'row' }}><Btn label="‹ Back" kind="quiet" onPress={back} /></View>}
        {over && <View style={{ flex: 1 }}>{over}</View>}
        <View style={{ flex: 1, display: over ? 'none' : 'flex' }}>{page}</View>{/* kept, so Back returns to the same place */}
        {!!toast && <View accessibilityLiveRegion="polite" pointerEvents="none" style={{ position: 'absolute', left: 16, right: 16, bottom: 84 + edge.bottom, alignItems: 'center' }}><View style={{ backgroundColor: c.ink, borderRadius: 12, paddingHorizontal: 18, paddingVertical: 12 }}><Text style={{ color: c.bg, fontSize: 15, lineHeight: 21 }}>{toast}</Text></View></View>}
        {pair && !top && <View accessibilityRole="tablist" style={{ flexDirection: 'row', backgroundColor: c.card, borderTopWidth: 1, borderColor: c.line, paddingBottom: edge.bottom }}>
          {TABS.map(([id, name]) => { const on = tab === id, n = badge[id]; return (
            <Pressable key={id} accessibilityRole="tab" accessibilityLabel={n ? `${name}, ${n} waiting` : name} accessibilityState={{ selected: on }} onPress={() => goTab(id)} style={{ flex: 1, minHeight: 60, alignItems: 'center', justifyContent: 'center' }}>
              <View style={{ flexDirection: 'row', gap: 6, alignItems: 'center', paddingHorizontal: 12, paddingVertical: 6, borderRadius: 16, backgroundColor: on ? c.tint : 'transparent' }}><Text style={{ color: on ? c.main : c.soft, fontSize: 14, fontWeight: on ? '700' : '500' }}>{name}</Text>{!!n && <Text style={{ color: c.main, fontSize: 13, fontWeight: '700' }}>{n}</Text>}</View>
            </Pressable>); })}
        </View>}
        <Confirm ask={ask} close={() => setAsk(null)} />
      </KeyboardAvoidingView>
    </App.Provider>
  );
}
