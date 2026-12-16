/** Direct fish resale estimates, from the local fish-only price table. */
import i18n from '@/i18n';
import { getFishRarity, normalizeFishLookupName, type FishRarity } from './fishRarity';
import { MATERIAL_PRICES, type MaterialPriceEntry } from './materialPrices';

export interface StarWeights {
  star1: number;
  star2: number;
  star3: number;
}

export type RadiantPolicy = 'keep' | 'sell_star3';

export interface FishingProfitSettings {
  starWeights: StarWeights;
  radiantPolicy: RadiantPolicy;
}

export const FISHING_PROFIT_STORAGE_KEY = 'maapetit-fishing-profit-settings-v1';

export const DEFAULT_STAR_WEIGHTS: Readonly<StarWeights> = {
  star1: 65,
  star2: 30,
  star3: 5,
};

export const STAR_WEIGHT_PRESETS: readonly {
  id: string;
  label: string;
  weights: Readonly<StarWeights>;
}[] = [
  {
    id: 'default',
    get label() {
      return i18n.t('stats.fishing.profit.presets.default');
    },
    weights: { star1: 65, star2: 30, star3: 5 },
  },
  {
    id: 'floor',
    get label() {
      return i18n.t('stats.fishing.profit.presets.floor');
    },
    weights: { star1: 100, star2: 0, star3: 0 },
  },
  {
    id: 'balanced',
    get label() {
      return i18n.t('stats.fishing.profit.presets.balanced');
    },
    weights: { star1: 50, star2: 35, star3: 15 },
  },
];

export const DEFAULT_FISHING_PROFIT_SETTINGS: Readonly<FishingProfitSettings> = {
  starWeights: { ...DEFAULT_STAR_WEIGHTS },
  radiantPolicy: 'keep',
};

const EXTRA_FISH_PRICE_ALIASES: Record<string, string> = {
  黄金突额隆头鱼: '金黄突额隆头鱼',
  云果的草鱼: '草鱼',
};

const AQUATIC_PRICE_BY_NAME = new Map<string, MaterialPriceEntry>(
  MATERIAL_PRICES.filter((entry) => entry.category === 'aquatic').map((entry) => [entry.name, entry]),
);

export interface FishPriceInfo {
  canonicalName: string;
  entry: MaterialPriceEntry;
  sellPrices: readonly [number, number, number];
  rarity: FishRarity;
}

export interface FishValuationRow {
  name: string;
  canonicalName: string;
  rarity: FishRarity;
  count: number;
  radiantCount: number;
  billableCount: number;
  unitWeighted: number;
  unitMin: number;
  unitMax: number;
  directWeighted: number;
  directMin: number;
  directMax: number;
}

export interface RarityProfitBreakdown {
  count: number;
  directWeighted: number;
}

export interface FishingProfitEstimate {
  directWeighted: number;
  directMin: number;
  directMax: number;
  directCoinsPerHour: number;
  pricedCount: number;
  unpricedCount: number;
  excludedRadiantCount: number;
  byRarity: Record<FishRarity, RarityProfitBreakdown>;
  rows: FishValuationRow[];
}

export function clampNumber(value: number, min: number, max: number): number {
  if (!Number.isFinite(value)) return min;
  return Math.min(max, Math.max(min, value));
}

export function normalizeStarWeights(weights: StarWeights): { p1: number; p2: number; p3: number } {
  const s1 = Math.max(0, Number.isFinite(weights.star1) ? weights.star1 : 0);
  const s2 = Math.max(0, Number.isFinite(weights.star2) ? weights.star2 : 0);
  const s3 = Math.max(0, Number.isFinite(weights.star3) ? weights.star3 : 0);
  const total = s1 + s2 + s3;
  if (total <= 0) {
    return { p1: 0.65, p2: 0.3, p3: 0.05 };
  }
  return { p1: s1 / total, p2: s2 / total, p3: s3 / total };
}

export function lookupFishPriceInfo(name: string, recordedRarity?: string | null): FishPriceInfo | null {
  const normalized = normalizeFishLookupName(name);
  if (!normalized) return null;
  const canonicalName = EXTRA_FISH_PRICE_ALIASES[normalized] ?? normalized;
  const entry = AQUATIC_PRICE_BY_NAME.get(canonicalName);
  if (!entry) return null;

  const sellPrices: readonly [number, number, number] =
    entry.sellPrices.length === 3
      ? entry.sellPrices
      : [entry.sellPrices[0], entry.sellPrices[0], entry.sellPrices[0]];

  return {
    canonicalName,
    entry,
    sellPrices,
    rarity: getFishRarity(name, recordedRarity),
  };
}

export function calcWeightedUnitPrice(
  sellPrices: readonly [number, number, number],
  weights: StarWeights,
): number {
  const { p1, p2, p3 } = normalizeStarWeights(weights);
  return sellPrices[0] * p1 + sellPrices[1] * p2 + sellPrices[2] * p3;
}

export function calcCoinsPerHour(coins: number, durationSecs: number): number {
  if (coins <= 0 || durationSecs < 30) return 0;
  return Math.round(coins / (durationSecs / 3600));
}

export function formatDough(amount: number): string {
  return Math.round(amount).toLocaleString(i18n.language || 'zh-CN');
}

export function formatUnitDough(amount: number): string {
  const rounded = Math.round(amount * 10) / 10;
  return Number.isInteger(rounded) ? `${rounded}` : rounded.toFixed(1);
}

export interface FishProfitInput {
  fish?: Record<string, number> | null;
  fishRarity?: Record<string, string> | null;
  radiantFish?: Record<string, number> | null;
  unidentifiedCatches?: number;
  durationSecs?: number;
}

export function estimateFishingProfit(
  input: FishProfitInput,
  settings: FishingProfitSettings = DEFAULT_FISHING_PROFIT_SETTINGS,
): FishingProfitEstimate {
  const byRarity: Record<FishRarity, RarityProfitBreakdown> = {
    normal: { count: 0, directWeighted: 0 },
    purple: { count: 0, directWeighted: 0 },
    gold: { count: 0, directWeighted: 0 },
  };

  let directWeighted = 0;
  let directMin = 0;
  let directMax = 0;
  let pricedCount = 0;
  let unpricedCount = Math.max(0, Math.floor(input.unidentifiedCatches ?? 0));
  let excludedRadiantCount = 0;

  const rows: FishValuationRow[] = [];

  for (const [name, rawQty] of Object.entries(input.fish ?? {})) {
    const qty = Math.floor(rawQty ?? 0);
    if (qty <= 0) continue;

    const info = lookupFishPriceInfo(name, input.fishRarity?.[name]);
    if (!info) {
      unpricedCount += qty;
      continue;
    }

    const radiantQty = Math.min(qty, Math.max(0, Math.floor(input.radiantFish?.[name] ?? 0)));
    const regularQty = qty - radiantQty;

    const unitWeighted = calcWeightedUnitPrice(info.sellPrices, settings.starWeights);
    const unitMin = info.sellPrices[0];
    const unitMax = info.sellPrices[2];

    let rowDirectWeighted = regularQty * unitWeighted;
    let rowDirectMin = regularQty * unitMin;
    let rowDirectMax = regularQty * unitMax;
    let billableCount = regularQty;

    if (radiantQty > 0) {
      if (settings.radiantPolicy === 'sell_star3') {
        rowDirectWeighted += radiantQty * unitMax;
        rowDirectMin += radiantQty * unitMax;
        rowDirectMax += radiantQty * unitMax;
        billableCount += radiantQty;
      } else {
        excludedRadiantCount += radiantQty;
      }
    }

    pricedCount += billableCount;
    directWeighted += rowDirectWeighted;
    directMin += rowDirectMin;
    directMax += rowDirectMax;

    byRarity[info.rarity].count += billableCount;
    byRarity[info.rarity].directWeighted += rowDirectWeighted;
    rows.push({
      name,
      canonicalName: info.canonicalName,
      rarity: info.rarity,
      count: qty,
      radiantCount: radiantQty,
      billableCount,
      unitWeighted,
      unitMin,
      unitMax,
      directWeighted: rowDirectWeighted,
      directMin: rowDirectMin,
      directMax: rowDirectMax,
    });
  }

  return {
    directWeighted, directMin, directMax, pricedCount, unpricedCount, excludedRadiantCount,
    directCoinsPerHour:calcCoinsPerHour(directWeighted, input.durationSecs ?? 0),
    byRarity, rows:rows.sort((a,b)=>b.directWeighted-a.directWeighted),
  };
}

export function loadFishingProfitSettings(): FishingProfitSettings {
  try {
    const value = JSON.parse(localStorage.getItem(FISHING_PROFIT_STORAGE_KEY) ?? '{}');
    const w=value.starWeights;
    return {starWeights:w && typeof w === 'object' ? {
      star1:clampNumber(Number(w.star1),0,100), star2:clampNumber(Number(w.star2),0,100), star3:clampNumber(Number(w.star3),0,100),
    } : {...DEFAULT_STAR_WEIGHTS},radiantPolicy:value.radiantPolicy === 'sell_star3' ? 'sell_star3' : 'keep'};
  } catch {
    return {starWeights:{...DEFAULT_STAR_WEIGHTS},radiantPolicy:'keep'};
  }
}

export function saveFishingProfitSettings(settings: FishingProfitSettings) {
  try { localStorage.setItem(FISHING_PROFIT_STORAGE_KEY, JSON.stringify(settings)); }
  catch { /* The report can still be used without persistence. */ }
}
