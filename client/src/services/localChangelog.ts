import semver from 'semver';
import { invoke } from '@tauri-apps/api/core';
import { isTauri } from '@/utils/paths';
import { getApiBase } from '@/utils/backendApi';

export function isDebugVersion(version: string | undefined): boolean {
  if (!version) return false;
  if (version === 'DEBUG_VERSION') return true;

  const normalized = version.replace(/^v/i, '');

  // 优先尝试完整解析（保留预发布标签如 -ci.123、-beta.1）
  const parsed = semver.parse(normalized);
  if (parsed) {
    if (parsed.prerelease.length > 0) {
      const DISPLAYED_PRERELEASES = ['beta', 'rc'];
      const displayed = parsed.prerelease.some(
        (tag) => typeof tag === 'string' && DISPLAYED_PRERELEASES.includes(tag),
      );
      return !displayed;
    }
    return false;
  }

  return false;
}


export interface ChangelogEntry {
  version: string;
  date: string;
  body: string;
}

export function normalizeChangelogVersion(version: string | undefined | null): string {
  return (version ?? '').trim().replace(/^v/i, '');
}

export function parseChangelogEntries(markdown: string): ChangelogEntry[] {
  if (!markdown) return [];
  const sections = markdown.replace(/^\uFEFF/, '').replace(/\r\n/g, '\n').split(/^## /m);
  const entries: ChangelogEntry[] = [];
  for (const section of sections.slice(1)) {
    const heading = section.match(/^\[v?([^\]]+)\](?:[ \t]*-[ \t]*([^\n]+?))?[ \t]*(?:\n|$)/i);
    if (!heading) continue;
    const version = heading[1].trim();
    const date = (heading[2] ?? '').trim();
    const body = section.slice(heading[0].length).trim();
    if (!version || !body) continue;
    entries.push({ version, date, body });
  }
  return entries;
}

export function findChangelogEntryForVersion(
  entries: readonly ChangelogEntry[],
  version: string | undefined | null,
): ChangelogEntry | null {
  const target = normalizeChangelogVersion(version).toLowerCase();
  if (!target) return null;
  return entries.find((entry) => entry.version.toLowerCase() === target) ?? null;
}

export function extractChangelogForVersion(markdown: string, version: string): string {
  return findChangelogEntryForVersion(parseChangelogEntries(markdown), version)?.body ?? '';
}

export async function loadLocalChangelog(): Promise<string> {
  if (isTauri()) {
    return await invoke<string>('read_local_file', { filename: 'CHANGELOG.md' });
  }
  const response = await fetch(`${getApiBase()}/assets/project?path=CHANGELOG.md`);
  if (!response.ok) {
    throw new Error(`HTTP ${response.status}`);
  }
  return await response.text();
}
