import viNames from '@/data/fishNamesVi.json';
import i18n from '@/i18n';
import { matchesPinyinQuery } from './pinyinSearch';

export interface HandbookNames {
  'zh-CN': string;
  'zh-TW': string;
  en: string;
}

/** Only Vietnamese fish names needed by the fishing report. */
const VI_NAMES: Readonly<Record<string, string>> = viNames;

export function isVietnameseLanguage(language: string): boolean {
  return language.toLowerCase().startsWith('vi');
}

export function vietnameseName(zhName: string | undefined | null): string | undefined {
  return zhName ? VI_NAMES[zhName] : undefined;
}

export function localizedItemName(zhName: string, enName: string | undefined | null, language: string): string {
  if (language.toLowerCase().startsWith('zh')) return zhName;
  if (isVietnameseLanguage(language)) return VI_NAMES[zhName] || enName || zhName;
  return enName || zhName;
}

export function handbookName(names: HandbookNames, language: string): string {
  if (isVietnameseLanguage(language)) return VI_NAMES[names['zh-CN']] || names.en || names['zh-CN'];
  const key = language === 'zh-TW' ? 'zh-TW' : language.startsWith('zh') ? 'zh-CN' : 'en';
  return names[key] || names['zh-CN'];
}

function stripVietnameseMarks(value: string): string {
  return value.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/g, 'd').replace(/Đ/g, 'D');
}

export function matchesHandbookQuery(query: string, ...values: (string | undefined)[]): boolean {
  if (matchesPinyinQuery(query, ...values)) return true;
  // In the Vietnamese UI, also match official Vietnamese fish names with or without diacritics.
  if (!isVietnameseLanguage(i18n.language || '')) return false;
  const localized = values.map(vietnameseName);
  const candidates = [...new Set([...values, ...localized].filter((value): value is string => !!value))];
  return matchesPinyinQuery(stripVietnameseMarks(query), ...candidates.map(stripVietnameseMarks));
}
