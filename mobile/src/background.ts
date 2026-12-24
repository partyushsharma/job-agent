// While the app is closed, Android wakes this now and then (15 minutes at best, often less frequent).
import * as BackgroundTask from 'expo-background-task';
import * as Notifications from 'expo-notifications';
import * as TaskManager from 'expo-task-manager';
import { Platform } from 'react-native';
import { call, current, flush } from './link.ts';
import { decide, type Digest, type Seen } from './notices.ts';
import { read, write } from './store.ts';

const TASK = 'check-jobs';
const phone = Platform.OS === 'android';
const today = () => { const d = new Date(); return `${d.getFullYear()}-${d.getMonth() + 1}-${d.getDate()}`; };

/** Asks the computer what is new. `quiet` means the person is looking at the app already. */
export async function check(quiet: boolean): Promise<Digest | null> {
  if (!(await current())) return null;
  await flush();
  const seen = await read<Seen | null>('seen', null);
  const d = await call<Digest>('GET', '/api/digest?since=' + encodeURIComponent(seen?.at ?? '9999'));
  const r = decide(d, seen, today());
  await write('seen', r.seen);
  if (!quiet && phone) for (const n of r.notices)
    await Notifications.scheduleNotificationAsync({ identifier: n.go, content: { title: n.title, body: n.body, data: { go: n.go } }, trigger: { channelId: 'jobs' } });
  return d;
}

if (phone) {
  Notifications.setNotificationHandler({ handleNotification: async () => ({ shouldShowBanner: true, shouldShowList: true, shouldPlaySound: false, shouldSetBadge: false }) });
  TaskManager.defineTask(TASK, async () => {
    // Out of the house is normal, not a failure: try again next time.
    try { await check(false); } catch { /* computer not reachable */ }
    return BackgroundTask.BackgroundTaskResult.Success;
  });
}

export async function alertsOn(): Promise<boolean> {
  return phone && (await TaskManager.isTaskRegisteredAsync(TASK)) && (await Notifications.getPermissionsAsync()).granted;
}

export async function setAlerts(on: boolean): Promise<boolean> {
  if (!phone) return false;
  if (!on) { if (await TaskManager.isTaskRegisteredAsync(TASK)) await BackgroundTask.unregisterTaskAsync(TASK); return false; }
  await Notifications.setNotificationChannelAsync('jobs', { name: 'Jobs and reminders', importance: Notifications.AndroidImportance.DEFAULT });
  if (!(await Notifications.requestPermissionsAsync()).granted) return false;
  await BackgroundTask.registerTaskAsync(TASK, { minimumInterval: 15 });
  return true;
}
