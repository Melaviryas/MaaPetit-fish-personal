import { invoke } from '@tauri-apps/api/core';
import { create } from 'zustand';
import { isTauri, isWindowsOS } from '@/utils/paths';

export interface Manifest {
  schema: 1;
  id: string;
  name: string;
  version: string;
  minHost: string;
  maxHost: string;
  source: string;
  action: 'npk-v1';
}

export interface Blend { level: number; counts: number[] }
export interface Entry {
  manifest: Manifest;
  enabled: boolean;
  reason: string;
  data: Blend | null;
}
interface Registry { revision: string; items: Entry[] }
export interface Preview {
  manifest: Manifest;
  reason: string;
  enabled: boolean;
  token: string;
  previous: string | null;
  kind: 'install' | 'upgrade' | 'restore';
  restoreData: boolean;
}

type Change =
  | { type: 'install'; token: string }
  | { type: 'enable'; id: string; enabled: boolean; revision: string }
  | { type: 'uninstall'; id: string; erase: boolean; revision: string }
  | { type: 'erase'; id: string; revision: string }
  | { type: 'save'; id: string; data: Blend; revision: string };

type Request = Change | { type: 'list' | 'cancel' } | { type: 'preview'; archive: number[] };
export const desktop = () => isTauri() && isWindowsOS();

async function call<T>(action: Request) {
  if (!desktop()) throw new Error('仅支持 Windows 个人便携版的主窗口');
  return invoke<T>('personal_release', { request: { op: 'extensions', action } });
}

export async function previewFile(file: File) {
  if (!/\.zip$/i.test(file.name) || !file.size || file.size > 16384) {
    throw new Error('请选择不超过 16 KB 的扩展 ZIP');
  }
  // Only bytes cross IPC. Never send a path or unpack into the application directory.
  return call<Preview>({ type: 'preview', archive: Array.from(new Uint8Array(await file.arrayBuffer())) });
}

export const cancelReview = () => call<null>({ type: 'cancel' });

interface ExtensionStore extends Registry {
  busy: boolean;
  error: string;
  selected: string | null;
  submit: (action: Change | {type:'list'}) => Promise<Registry>;
}

export const useExtensions = create<ExtensionStore>((set, get) => ({
  items: [], revision: '', busy: false, error: '', selected: null,
  async submit(action) {
    if (get().busy) throw new Error('请等待上次扩展操作完成');
    set({ busy: true, error: '' });
    try {
      const result = await call<Registry>(action);
      const selected = get().selected;
      set({ items: result.items, revision: result.revision,
        selected: result.items.some(i => i.enabled && i.manifest.id === selected) ? selected : null });
      return result;
    } catch (err) {
      // Never show a stale enabled entry when reloading a corrupt registry.
      if (action.type === 'list') set({ items: [], selected: null, revision: '' });
      set({ error: String(err) });
      throw err;
    } finally {
      set({ busy: false });
    }
  },
}));

export function loadExtensions() {
  if (desktop() && !useExtensions.getState().busy) {
    void useExtensions.getState().submit({ type: 'list' }).catch(() => { /* visible in manager */ });
  }
}

export function selectExtension(id: string) {
  const enabled = useExtensions.getState().items.some(i =>
    i.manifest.id === id && i.enabled && !i.reason && i.manifest.action === 'npk-v1');
  useExtensions.setState({ selected: enabled ? id : null });
  return enabled;
}
