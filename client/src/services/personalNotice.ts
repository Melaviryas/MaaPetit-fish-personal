import { invoke } from '@tauri-apps/api/core';
import { listen, type UnlistenFn } from '@tauri-apps/api/event';
import { useEffect, useSyncExternalStore } from 'react';
import { apiGet } from '@/utils/backendApi';
import { isTauri } from '@/utils/paths';

export interface PersonalNotices {
  local: boolean;
  external: boolean;
  automaticChannels: string[];
  weixinAutomatic: boolean;
}
const off: PersonalNotices = { local: false, external: false, automaticChannels: [], weixinAutomatic: false };
let settings = off;
const listeners = new Set<() => void>();
const subscribe = (listener: () => void) => { listeners.add(listener); return () => { listeners.delete(listener); }; };
const read = () => settings;
let listening: Promise<UnlistenFn> | undefined;
let current = 0;

function publish(next: PersonalNotices) {
  settings = next;
  for (const listener of listeners) listener();
}

export async function loadLocalNotice() {
  const seq = ++current;
  try {
    const source = isTauri()
      ? await invoke<{local: boolean}>('get_personal_local_notice')
      : await apiGet<{local: boolean}>('/notices/local');
    if (seq === current) publish({ ...settings, local: source?.local === true });
  } catch {
    if (seq === current) publish({ ...settings, local: false });
  }
}

export function usePersonalNotices() {
  useEffect(() => {
    if (isTauri() && !listening) {
      listening = listen<{local: boolean}>('personal-local-notice-changed', ({ payload }) => {
        ++current;
        publish({ ...settings, local: payload?.local === true });
      }).catch(() => { listening = undefined; return () => undefined; });
    }
    void loadLocalNotice();
  }, []);
  return useSyncExternalStore(subscribe, read, () => off);
}

export function localNoticeAllowed() { return settings.local === true; }

export async function loadPersonalNoticeSettings() {
  if (!isTauri()) { await loadLocalNotice(); return; }
  const seq = ++current;
  try {
    const next = await invoke<PersonalNotices>('get_personal_notice_settings');
    if (seq === current) publish(next ?? off);
  } catch {
    if (seq === current) publish(off);
  }
}

export async function setPersonalNotice(scope: 'local' | 'external', enabled: boolean) {
  const next = await invoke<PersonalNotices>('set_personal_notice_master', { scope, enabled, confirmed: true });
  ++current;
  publish(next);
}

export async function setApprovedNoticeChannel(id: string, enabled: boolean) {
  const next = await invoke<PersonalNotices>('set_personal_notice_channel', { id, enabled });
  ++current;
  publish(next);
}
