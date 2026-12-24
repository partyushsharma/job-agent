import AsyncStorage from '@react-native-async-storage/async-storage';
import * as SecureStore from 'expo-secure-store';
import { Platform } from 'react-native';

// The key lives in Android's encrypted storage. The browser version exists only for testing the screens.
export const secret = Platform.OS === 'web'
  ? { get: async (k: string) => globalThis.sessionStorage.getItem(k), set: async (k: string, v: string) => globalThis.sessionStorage.setItem(k, v), drop: async (k: string) => globalThis.sessionStorage.removeItem(k) }
  : { get: (k: string) => SecureStore.getItemAsync(k), set: (k: string, v: string) => SecureStore.setItemAsync(k, v), drop: (k: string) => SecureStore.deleteItemAsync(k) };

export async function read<T>(key: string, fallback: T): Promise<T> {
  try { const v = await AsyncStorage.getItem(key); return v ? JSON.parse(v) : fallback; } catch { return fallback; }
}
export const write = (key: string, value: unknown) => AsyncStorage.setItem(key, JSON.stringify(value));
export const wipe = () => AsyncStorage.clear();
