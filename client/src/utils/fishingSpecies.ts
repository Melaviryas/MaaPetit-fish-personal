import data from '@/data/fishSpecies.json';
import { handbookName, type HandbookNames } from './fishingNames';
import { normalizeFishLookupName } from './fishRarity';


export interface Creature {
  id: string;
  kind: 'fish';
  names: HandbookNames;
  sources: string[];
  habitat: string;
  price: number | null;
  regions: string[];
}

export const creatures: readonly Creature[] = data.creatures as readonly Creature[];
export const creatureById = new Map(creatures.map((item) => [item.id, item]));
const creatureByZhName = new Map(creatures.map((item) => [item.names['zh-CN'], item]));

/**
 * Display name of a creature recorded by Chinese name (stats ledgers store OCR'd Chinese names).
 * Normalizes traditional/OCR fish variants, then follows the UI language (official Vietnamese names,
 * English fallback). Unknown names are returned unchanged.
 */
export function localizedCreatureName(zhName: string, language: string): string {
  if (language.toLowerCase().startsWith('zh')) return zhName;
  const creature = creatureByZhName.get(zhName.trim()) ?? creatureByZhName.get(normalizeFishLookupName(zhName));
  return creature ? handbookName(creature.names, language) : zhName;
}
const fishCreatureIdByCanonicalName = new Map<string, string>();
for (const creature of creatures) {
  if (creature.kind !== 'fish') continue;
  const canonical = normalizeFishLookupName(creature.names['zh-CN']);
  if (canonical) fishCreatureIdByCanonicalName.set(canonical, creature.id);
}

/** 查找统计鱼名对应的生物手册条目 id；未收录时返回 undefined。 */
export function findFishCreatureId(name: string): string | undefined {
  const trimmed = name?.trim();
  if (!trimmed) return undefined;
  return fishCreatureIdByCanonicalName.get(normalizeFishLookupName(trimmed))
    ?? fishCreatureIdByCanonicalName.get(trimmed);
}
