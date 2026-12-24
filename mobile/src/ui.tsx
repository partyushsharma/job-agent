import * as Clipboard from 'expo-clipboard';
import { createContext, useContext, useState, type ReactNode } from 'react';
import { ActivityIndicator, KeyboardTypeOptions, Linking, Modal, Pressable, Text, TextInput, useColorScheme, View, type StyleProp, type TextStyle, type ViewStyle } from 'react-native';

const light = { bg: '#f6f7f5', card: '#ffffff', ink: '#1c2421', soft: '#5b6762', line: '#dce1dd', main: '#0b6b4f', onMain: '#ffffff', tint: '#e3f0ea', warn: '#8a4b00', warnBg: '#fdf1de', bad: '#a92b2b' };
const dark: typeof light = { bg: '#141917', card: '#1d2421', ink: '#e8edea', soft: '#a0ada7', line: '#333d39', main: '#5cc7a1', onMain: '#0c1d17', tint: '#21382f', warn: '#f2c078', warnBg: '#392c17', bad: '#f08f8f' };
export const useTheme = () => (useColorScheme() === 'dark' ? dark : light);

export type Ask = { title: string; body: string; yes: string; run: () => Promise<unknown> };
/** Shared by every screen: messages, confirmation, moving around, and fresh badge numbers. */
export const App = createContext<{ say: (m: string) => void; confirm: (a: Ask) => void; open: (s: Screen) => void; back: () => void; refresh: () => Promise<boolean>; version: number }>(null as never);
export type Tab = 'jobs' | 'review' | 'tracker' | 'settings';
export type Screen = { at: 'job'; id: number } | { at: 'draft'; id: number } | { at: 'add'; text?: string };

type TP = { children: ReactNode; kind?: 'title' | 'head' | 'body' | 'soft' | 'bad'; style?: StyleProp<TextStyle>; lines?: number };
export function T({ children, kind = 'body', style, lines }: TP) {
  const c = useTheme();
  const k: Record<string, TextStyle> = { title: { fontSize: 24, fontWeight: '700', lineHeight: 30 }, head: { fontSize: 17, fontWeight: '600', lineHeight: 23 }, body: { fontSize: 16, lineHeight: 23 }, soft: { fontSize: 14, lineHeight: 20, color: c.soft }, bad: { fontSize: 14, lineHeight: 20, color: c.bad } };
  return <Text accessibilityRole={kind === 'title' || kind === 'head' ? 'header' : undefined} numberOfLines={lines} selectable={kind === 'body'} style={[{ color: c.ink }, k[kind], style]}>{children}</Text>;
}

export function Card({ children, style, onPress, label }: { children: ReactNode; style?: StyleProp<ViewStyle>; onPress?: () => void; label?: string }) {
  const c = useTheme(), box: ViewStyle = { backgroundColor: c.card, borderColor: c.line, borderWidth: 1, borderRadius: 14, padding: 16, gap: 8 };
  return onPress ? <Pressable accessibilityRole="button" accessibilityLabel={label} onPress={onPress} android_ripple={{ color: c.tint }} style={({ pressed }) => [box, pressed && { borderColor: c.main }, style]}>{children}</Pressable> : <View style={[box, style]}>{children}</View>;
}

export const Row = ({ children, style }: { children: ReactNode; style?: StyleProp<ViewStyle> }) => <View style={[{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, alignItems: 'center' }, style]}>{children}</View>;

export function Btn({ label, onPress, kind = 'plain', disabled, busyLabel }: { label: string; onPress: () => unknown; kind?: 'main' | 'plain' | 'quiet'; disabled?: boolean; busyLabel?: string }) {
  const c = useTheme(), { say } = useContext(App), [busy, setBusy] = useState(false), main = kind === 'main';
  const go = async () => { setBusy(true); try { await onPress(); } catch (e) { say(e instanceof Error ? e.message : 'Something went wrong.'); } finally { setBusy(false); } };
  return (
    <Pressable accessibilityRole="button" accessibilityState={{ disabled: disabled || busy, busy }} disabled={disabled || busy} onPress={go} android_ripple={{ color: c.line }}
      style={{ minHeight: 48, paddingHorizontal: kind === 'quiet' ? 10 : 18, borderRadius: 10, borderWidth: 1, borderColor: main ? c.main : kind === 'quiet' ? 'transparent' : c.line, backgroundColor: main ? c.main : 'transparent', opacity: disabled ? 0.5 : 1, flexDirection: 'row', gap: 8, alignItems: 'center', justifyContent: 'center' }}>
      {busy && <ActivityIndicator size="small" color={main ? c.onMain : c.main} />}
      <Text style={{ color: main ? c.onMain : kind === 'quiet' ? c.soft : c.ink, fontSize: 16, fontWeight: main ? '600' : '500' }}>{busy && busyLabel ? busyLabel : label}</Text>
    </Pressable>
  );
}

export function Field({ label, value, onChange, lines = 1, hint, type, note, onDone }: { label: string; value: string; onChange: (v: string) => void; lines?: number; hint?: string; type?: KeyboardTypeOptions; note?: ReactNode; onDone?: () => void }) {
  const c = useTheme(), [on, setOn] = useState(false);
  return (
    <View style={{ gap: 4 }}>
      <Text style={{ color: c.ink, fontSize: 14, fontWeight: '600' }}>{label}</Text>
      <TextInput accessibilityLabel={label} value={value} onChangeText={onChange} placeholder={hint} placeholderTextColor={c.soft} multiline={lines > 1} keyboardType={type} autoCapitalize={type ? 'none' : 'sentences'} autoCorrect={!type}
        onFocus={() => setOn(true)} onBlur={() => { setOn(false); onDone?.(); }} textAlignVertical={lines > 1 ? 'top' : 'center'}
        style={{ color: c.ink, backgroundColor: c.bg, borderWidth: on ? 2 : 1, borderColor: on ? c.main : c.line, borderRadius: 10, padding: on ? 11 : 12, fontSize: 16, lineHeight: 22, minHeight: lines > 1 ? lines * 22 + 26 : 48 }} />
      {note}
    </View>
  );
}

export function Chip({ label, on, onPress }: { label: string; on: boolean; onPress: () => void }) {
  const c = useTheme();
  return <Pressable accessibilityRole="button" accessibilityState={{ selected: on }} onPress={onPress} hitSlop={4} style={{ minHeight: 40, justifyContent: 'center', paddingHorizontal: 14, borderRadius: 20, borderWidth: 1, borderColor: on ? c.main : c.line, backgroundColor: on ? c.tint : 'transparent' }}><Text style={{ color: c.ink, fontSize: 14, fontWeight: on ? '600' : '400' }}>{label}</Text></Pressable>;
}

export function Notice({ children }: { children: ReactNode }) {
  const c = useTheme();
  return <View style={{ backgroundColor: c.warnBg, borderRadius: 12, padding: 14, gap: 8 }}>{typeof children === 'string' ? <Text style={{ color: c.warn, fontSize: 15, lineHeight: 21 }}>{children}</Text> : children}</View>;
}

export function Score({ n }: { n: number }) {
  const c = useTheme();
  return <View accessible accessibilityLabel={`Match score ${n} out of 100`} style={{ width: 48, height: 48, borderRadius: 10, backgroundColor: n >= 50 ? c.tint : c.bg, alignItems: 'center', justifyContent: 'center' }}><Text style={{ color: n >= 50 ? c.main : c.soft, fontSize: 18, fontWeight: '700' }}>{n}</Text></View>;
}

export const Empty = ({ children }: { children: ReactNode }) => <View style={{ padding: 32, alignItems: 'center', gap: 14 }}><T kind="soft" style={{ textAlign: 'center', fontSize: 16, lineHeight: 23 }}>{children}</T></View>;

/** Text with a Copy button beside it. */
export function CopyLine({ label, text }: { label: string; text: string }) {
  const c = useTheme(), { say } = useContext(App);
  return <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10, borderTopWidth: 1, borderColor: c.line, paddingTop: 8 }}><View style={{ flex: 1 }}><T kind="soft">{label}</T><T>{text}</T></View><Btn label="Copy" onPress={async () => { await Clipboard.setStringAsync(text); say('Copied.'); }} /></View>;
}
export const copy = (text: string) => Clipboard.setStringAsync(text);

export async function openLink(url: string) {
  if (!/^https?:\/\//i.test(url)) throw new Error('This job has no web link.');
  await Linking.openURL(url);
}

export async function write(to: string, subject: string, body: string) {
  try { await Linking.openURL(`mailto:${to}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`); } catch { throw new Error(`Write to ${to}.`); }
}

export function Confirm({ ask, close }: { ask: Ask | null; close: () => void }) {
  const c = useTheme();
  return (
    <Modal visible={!!ask} transparent animationType="fade" onRequestClose={close}>
      <View style={{ flex: 1, backgroundColor: 'rgba(0,0,0,0.5)', justifyContent: 'center', padding: 24 }}>
        {ask && <View accessibilityViewIsModal style={{ backgroundColor: c.card, borderRadius: 18, padding: 22, gap: 12 }}>
          <T kind="head" style={{ fontSize: 20, lineHeight: 26 }}>{ask.title}</T><T>{ask.body}</T>
          <Row style={{ justifyContent: 'flex-end', marginTop: 6 }}><Btn label="Cancel" kind="quiet" onPress={close} /><Btn label={ask.yes} kind="main" busyLabel="Working…" onPress={async () => { try { await ask.run(); } finally { close(); } }} /></Row>
        </View>}
      </View>
    </Modal>
  );
}

export const day = (iso?: string | null) => { if (!iso) return ''; const d = new Date(iso); return isNaN(+d) ? '' : `${d.getDate()} ${['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][d.getMonth()]}`; };
export const isoIn = (n: number) => { const d = new Date(); d.setDate(d.getDate() + n); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
