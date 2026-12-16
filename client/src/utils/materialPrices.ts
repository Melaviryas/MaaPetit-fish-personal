/** Fishing report price assumptions. No purchase, recipe, or other material catalog. */
import raw from '@resource-data/material_prices.json';

export interface MaterialPriceEntry {
  readonly id: number;
  readonly name: string;
  readonly category: 'aquatic';
  readonly quality: 0 | 1 | 2 | 3;
  readonly sellPrices: readonly [number, number, number];
}

export const MATERIAL_PRICES = raw.items as unknown as readonly MaterialPriceEntry[];
