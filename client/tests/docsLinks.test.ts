import { readFileSync } from 'node:fs';
import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  DOCS_SITE_ORIGIN,
  buildDocsUrl,
  getPageDocsPath,
  getTaskDocsPath,
  openDocsPage,
} from '@/utils/docsLinks';

describe('docsLinks URL builder and contextual mapping', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('builds Chinese and English documentation URLs by locale', () => {
    expect(buildDocsUrl()).toBe(`${DOCS_SITE_ORIGIN}/docs/`);
    expect(buildDocsUrl('', 'zh-CN')).toBe(`${DOCS_SITE_ORIGIN}/docs/`);
    expect(buildDocsUrl('', 'zh-TW')).toBe(`${DOCS_SITE_ORIGIN}/docs/`);
    expect(buildDocsUrl('manual/features/cooking/', 'zh-CN')).toBe(
      `${DOCS_SITE_ORIGIN}/docs/manual/features/cooking/`,
    );

    expect(buildDocsUrl('', 'en-US')).toBe(`${DOCS_SITE_ORIGIN}/en/docs/`);
    expect(buildDocsUrl('manual/faq/', 'ja-JP')).toBe(`${DOCS_SITE_ORIGIN}/en/docs/manual/faq/`);
    expect(buildDocsUrl('manual/ai-assistant/', 'ko-KR')).toBe(
      `${DOCS_SITE_ORIGIN}/en/docs/manual/ai-assistant/`,
    );
    expect(buildDocsUrl('manual/features/fishing/', 'vi-VN')).toBe(
      `${DOCS_SITE_ORIGIN}/en/docs/manual/features/fishing/`,
    );
  });

  it('maps active tasks and pages without reviving retired tutorials', () => {
    expect(getTaskDocsPath('fishing_coastal')).toBe('manual/features/fishing/');
    expect(getTaskDocsPath('fishing_inland_lake')).toBe('manual/features/fishing/');
    expect(getTaskDocsPath('fishing_bazaar_bridge')).toBe('manual/features/fishing/');
    expect(getTaskDocsPath('unsupported')).toBe('manual/features/');
    expect(getPageDocsPath('assist')).toBe('manual/features/resident-assist/');
    expect(getPageDocsPath('settings')).toBe('manual/settings/');
    expect(getPageDocsPath('main')).toBe('');
  });

  it('opens resolved docs URLs via window.open outside Tauri', async () => {
    const openSpy = vi.fn();
    vi.stubGlobal('window', { open: openSpy });

    const url = await openDocsPage('manual/features/resident-assist/', 'en-US');
    expect(url).toBe('https://maapetit.com/en/docs/manual/features/resident-assist/');
    expect(openSpy).toHaveBeenCalledWith(
      'https://maapetit.com/en/docs/manual/features/resident-assist/',
      '_blank',
      'noopener,noreferrer',
    );
  });
});

describe('in-app docs center entry points wiring', () => {
  const read = (rel: string) => readFileSync(new URL(rel, import.meta.url), 'utf8');

  it('wires global docs center entries in sidebar and About section', () => {
    const sidebar = read('../src/components/shell/DesktopSidebar.tsx');
    expect(sidebar).toContain("data-testid={mobileRow ? 'mobile-sidebar-docs-entry' : 'sidebar-docs-entry'}");
    expect(sidebar).toContain("openDocsPage('', language)");

    const about = read('../src/components/settings/AboutSection.tsx');
    expect(about).toContain('data-testid="open-docs-from-about"');
    expect(about).toContain("buildDocsUrl('', language)");
  });

  it('wires fishing and assist tutorial links to the original site', () => {
    expect(read('../src/components/shell/FishWorkspace.tsx')).toContain('原版教程文档');
    expect(read('../src/components/shell/FishWorkspace.tsx')).toContain('getTaskDocsPath(mode)');
    expect(read('../src/components/ResidentAssistModal.tsx')).toContain('manual/features/resident-assist/');
  });
});
