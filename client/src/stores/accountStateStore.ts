import { create } from 'zustand';
import { invoke } from '@tauri-apps/api/core';
import { isTauri } from '@/utils/paths';
import { apiGet } from '@/utils/backendApi';
import i18n from '@/i18n';
export interface AccountView {
  account_key: string | null;
  uid: string | null;
}

const PETIT_SERVER_OFFSET_MS = 8 * 60 * 60 * 1000;
const HOUR_MS = 60 * 60 * 1000;
export const PETIT_DAILY_RESET_HOUR = 6;

export function gameDay(now = Date.now()): Date {
  // 《星布谷地》 daily server reset is 06:00 local server time (UTC+8).
  return new Date(now + PETIT_SERVER_OFFSET_MS - PETIT_DAILY_RESET_HOUR * HOUR_MS);
}

export function petitServerDayKey(now = Date.now()): string {
  return gameDay(now).toISOString().slice(0, 10);
}

/** 用 UTC 方法操作已平移到游戏服务器时区的时钟。 */
function serverTimeUntilHour(now: number, hour: number): number {
  const serverNow = now + PETIT_SERVER_OFFSET_MS;
  const next = new Date(serverNow);
  next.setUTCHours(hour, 0, 0, 0);
  if (next.getTime() <= serverNow) next.setUTCDate(next.getUTCDate() + 1);
  return next.getTime() - serverNow;
}

export function formatCountdownMs(ms: number): string {
  const totalMinutes = Math.max(0, Math.ceil(ms / 60000));
  const hours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;
  return hours > 0
    ? i18n.t('quickAssist.countdownHM', { hours, minutes: String(minutes).padStart(2, '0') })
    : i18n.t('quickAssist.countdownM', { minutes });
}

export function nextDailyResetCountdown(now = Date.now()): string {
  return formatCountdownMs(serverTimeUntilHour(now, PETIT_DAILY_RESET_HOUR));
}

let pending: Promise<AccountView> | null = null;
export const useAccountStateStore = create<{
  data: AccountView | null; error: string | null; loading: boolean;
  refresh: () => Promise<AccountView>;
}>((set) => ({
  data: null, error: null, loading: false,
  refresh: () => {
    if (pending) return pending;
    set({ loading: true });
    pending = (isTauri() ? invoke<AccountView>('get_account_state') : apiGet<AccountView>('/account-state'))
      .then(({ account_key, uid }) => {
        const data = { account_key, uid };
        set({ data, error: null });
        return data;
      })
      .catch((error: unknown) => { set({ error: String(error), data: null }); throw error; })
      .finally(() => { pending = null; set({ loading: false }); });
    return pending;
  },
}));
