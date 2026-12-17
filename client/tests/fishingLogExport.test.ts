import { afterEach, expect, it, vi } from 'vitest';
import { unzipSync, strFromU8 } from 'fflate';
import { diagnosticZip, fileStamp, logFilename } from '@/components/FishingLogs';
import type { Run } from '@/services/fishingRun';

afterEach(() => vi.unstubAllGlobals());

it('names both diagnostics streams with the single TXT export timestamp', async () => {
  vi.stubGlobal('navigator', { platform: 'test' });
  vi.stubGlobal('screen', { width: 1280, height: 720 });
  vi.stubGlobal('devicePixelRatio', 1);
  const date = new Date(2026, 11, 16, 16, 59, 38);
  const stamp = fileStamp(date);
  const run: Run = { name: '钓鱼', start: date.getTime(), end: 0, paused: 0, excluded: 0,
    count: 0, priced: 0, revenue: 0, instance: 'test', session: 'test',
    settings: { radiant_screenshot_dir: 'local/shots', radiant_screenshot_mask_uid: true }, log: ['运行一', '运行二'], debug: ['调试'], images: [] };
  const files = unzipSync(await diagnosticZip(run, stamp));
  expect(JSON.parse(strFromU8(files['config.json']))).toEqual({ radiant_screenshot_mask_uid: true });
  expect(run.settings.radiant_screenshot_dir).toBe('local/shots');
  expect(Object.keys(files).sort()).toEqual([
    'config.json', 'debug_20261216_165938.txt', 'environment.json', 'log_20261216_165938.txt', 'run.json',
  ]);
  expect(strFromU8(files[logFilename('log', stamp)]).replace(/^\uFEFF/, '')).toBe('运行一\r\n运行二');
  expect(strFromU8(files[logFilename('debug', stamp)]).replace(/^\uFEFF/, '')).toBe('调试');
  expect(Array.from(files[logFilename('debug', stamp)].slice(0,3))).toEqual([239,187,191]);
});
