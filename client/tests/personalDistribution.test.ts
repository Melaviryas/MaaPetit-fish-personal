import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { personalInterface } from '@/services/interfaceLoader';
import { resolveContent, resolveDescriptionContent } from '@/services/contentResolver';
import { UpdateSection } from '@/components/settings/UpdateSection';
import type { ProjectInterface } from '@/types/interface';

const invoke = vi.hoisted(() => vi.fn());
const openUrl = vi.hoisted(() => vi.fn());
vi.mock('@tauri-apps/api/core', () => ({ invoke }));
vi.mock('@tauri-apps/plugin-opener', () => ({ openUrl }));
vi.mock('@/stores/appStore', () => ({ useAppStore: { getState: () => ({}) } }));

afterEach(() => vi.unstubAllGlobals());

describe('personal distribution', () => {
  it('discards legacy controls regardless of PI identity and does not fetch an endpoint as content', async () => {
    const fetch = vi.fn();
    vi.stubGlobal('fetch', fetch);
    const retired = 'https://example.invalid/retired';
    const legacyPI = {
      interface_version: 2, name: 'MaaPetit', version: '99.1.0', controller: [], resource: [], task: [],
      github: 'https://github.com/unrelated/untrusted', mirrorchyan_rid: 'upstream',
      mirrorchyan_multiplatform: true, update: { enabled: true, url: retired },
      telemetry: { sentry: { dsn: retired, failure_upload_endpoint: retired } },
    } satisfies ProjectInterface & Record<string, unknown>;
    const pi = personalInterface(legacyPI);
    expect(pi).not.toHaveProperty('telemetry');
    expect(pi).not.toHaveProperty('update');
    expect(pi).not.toHaveProperty('mirrorchyan_rid');
    expect(pi.version).toBe('99.1.0');
    expect(await resolveContent(retired)).toBe(retired);
    expect(await resolveDescriptionContent(retired)).toEqual({ content: retired, type: 'url', loaded: false });
    expect(fetch).not.toHaveBeenCalled();
    expect(invoke).not.toHaveBeenCalled();
  });

  it('renders the three browser links in the requested order without triggering a request', () => {
    const html = renderToStaticMarkup(createElement(UpdateSection));
    const links = [...html.matchAll(/href="([^"]+)"/g)].map(match => match[1]);
    expect(links).toEqual([
      'https://github.com/Melaviryas/MaaPetit-fish-personal/releases',
      'https://github.com/Melaviryas/MaaPetit-fish-personal',
      'https://github.com/architect9331/MaaPetit',
    ]);
    expect(openUrl).not.toHaveBeenCalled();
    expect(invoke).not.toHaveBeenCalled();
  });
});
