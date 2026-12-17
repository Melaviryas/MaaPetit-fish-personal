import { invoke } from '@tauri-apps/api/core';
import { gt } from 'semver';
import { create } from 'zustand';
import { toast } from 'sonner';
import { isTauri, isWindowsOS } from '@/utils/paths';
import { version as productVersion } from '../../../interface.json';

export const PERSONAL_RELEASES = 'https://github.com/Melaviryas/MaaPetit-fish-personal/releases';
export const CURRENT_VERSION = productVersion;
export const UPDATE_PREFS = 'personal.update.prefs.v1';
const TRANSFERRED = 'personal.update.restored.v1';
export const updateAvailable = () => isTauri() && isWindowsOS();

export interface Preferences {
  check: boolean;
  preview: boolean;
  quiet: boolean;
  dismissed: string[];
}
export interface Release {
  version: string;
  newer: boolean;
  preview: boolean;
  notes: string;
  folder: string;
  token: string | null;
  package: { name: string; size: number; sha256: string } | null;
}
interface Catalog { current: string; stable: Release | null; preview: Release | null }
export interface Installation { version: string; folder: string; copied: number }
type Request = {op:'restore'|'check'|'cancel'} | {op:'confirm'; token:string}
  | {op:'install'; token:string; prefs:Record<string,string>};
export const request = <T>(params:Request) => invoke<T>('personal_release', {request:params});

export function readPrefs(): Preferences {
  try {
    const raw = JSON.parse(localStorage.getItem(UPDATE_PREFS) || '{}');
    return {
      check: raw.check !== false, preview: raw.preview === true, quiet: raw.quiet === true,
      dismissed: Array.isArray(raw.dismissed) ? raw.dismissed.filter((v:unknown) => typeof v === 'string').slice(-32) : [],
    };
  } catch { return {check: true, preview: false, quiet: false, dismissed: []}; }
}

function transferable(key:string) {
  return key.length <= 512 && (key.startsWith('fish-personal.4:') || key.startsWith('fish.collapse.053:')
    || [UPDATE_PREFS, 'personal.cooking.1', 'fish.language.userSystem', 'maapetit-fishing-profit-settings-v1'].includes(key));
}

export function snapshotPreferences(): Record<string,string> {
  const entries: Record<string,string> = {};
  for (let i = 0; i < localStorage.length; i++) {
    const key = localStorage.key(i);
    if (key && transferable(key)) entries[key] = localStorage.getItem(key) ?? '';
  }
  return entries;
}

// Seed a fresh WebView once. Do not copy WebView databases, sessions, or overwrite local edits.
export async function restorePreferences(): Promise<void> {
  if (!updateAvailable()) return;
  try {
    if (localStorage.getItem(TRANSFERRED)) return;
    const data = await request<Record<string,unknown> | null>({op:'restore'});
    if (!data) return;
    for (const [key, value] of Object.entries(data)) {
      if (transferable(key) && typeof value === 'string' && localStorage.getItem(key) === null) {
        localStorage.setItem(key, value);
      }
    }
    localStorage.setItem(TRANSFERRED, '1');
    usePersonalUpdate.setState({prefs:readPrefs()});
  } catch {
    usePersonalUpdate.setState({migrationError:'无法读取迁移设置，旧版数据仍在原目录。'});
  }
}

export function offer(catalog:Catalog, prefs:Preferences): Release | null {
  if (prefs.quiet || !prefs.check) return null;
  const options = [catalog.stable, prefs.preview ? catalog.preview : null]
    .filter((r):r is Release => !!r?.newer && !!r.token && !prefs.dismissed.includes(r.version));
  return options.sort((a,b) => gt(a.version,b.version) ? -1 : 1)[0] ?? null;
}

interface UpdateState {
  prefs: Preferences;
  started: boolean;
  checking: boolean;
  catalog: Catalog | null;
  notice: Release | null;
  error: string;
  migrationError: string;
  installed: Installation | null;
  put: (options:Partial<Preferences>) => void;
  closeNotice: (dismiss:boolean) => void;
  check: (automatic:boolean) => Promise<void>;
}

export const usePersonalUpdate = create<UpdateState>((set,get) => ({
  prefs: readPrefs(), started:false, checking:false, catalog:null, notice:null, error:'', migrationError:'', installed:null,
  put: options => {
    const prefs = {...get().prefs, ...options};
    try { localStorage.setItem(UPDATE_PREFS, JSON.stringify(prefs)); }
    catch { toast.error('更新偏好无法保存，重开后将恢复原设置'); }
    set({prefs});
  },
  closeNotice: dismiss => {
    const {notice,prefs,put} = get();
    if (notice && dismiss) put({dismissed:[...new Set([...prefs.dismissed, notice.version])].slice(-32)});
    set({notice:null});
  },
  check: async automatic => {
    if (!updateAvailable() || get().checking || (automatic && get().started)) return;
    set({started:true});
    if (automatic && !get().prefs.check) return;
    set({checking:true, error:'', catalog:null, notice:null});
    try {
      const catalog = await request<Catalog>({op:'check'});
      if (catalog.current !== CURRENT_VERSION) throw Error('版本信息不一致，请检查安装目录');
      set({catalog, notice:automatic ? offer(catalog, get().prefs) : null});
    } catch (e) {
      set({error:'检查失败：' + String(e)});
    } finally {
      set({checking:false});
    }
  },
}));
