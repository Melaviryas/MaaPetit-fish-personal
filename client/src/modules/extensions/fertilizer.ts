/**
 * Adapted from architect9331/MaaPetit v0.2.6-beta.8, client/src/utils/
 * cropPlanting.ts (FERTILIZER_MATERIALS, evaluateFertilizerBlend, tier lookup)
 * and cropPlantingData.ts (PLANTING_LEVELS). AGPL-3.0. See THIRD_PARTY_NOTICES.md.
 * No automation or online market data. Row order is the npk-v1 storage contract.
 */
import type { Blend } from './client';

export const materials = [
  ['枯萎苗 / 神秘菜肴', [5,5,5,5], [5,5,5,5], [5,5,5,5], [3,3,10,15]],
  ['杂草 / 野草', [0,0,0,0], [0,0,0,0], [0.5,1,2,5], [0.5,1,2,5]],
  ['灌木', [0,0,0,0], [0,0,0,0], [0.5,1,2,5], [2,3,10,20]],
  ['树木', [0,0,0,0], [0,0,0,0], [1,2,5,10], [2,3,10,20]],
  ['作物果实 / 水果', [1,2,5,10], [0,0,0,0], [0,0,0,0], [1,5,20,30]],
  ['蘑菇', [1,2,5,10], [0,0,0,0], [0,0,0,0], [1,2,10,30]],
  ['木材 / 花朵 / 矿产', [0.5,1,2,5], [0,0,0,0], [0,0,0,0], [1,2,3,5]],
  ['树胶', [0.5,1,2,5], [0,0,0,0], [0,0,0,0], [3,5,15,30]],
  ['鱼类 / 昆虫 / 海滨生物', [0,0,0,0], [2,4,10,15], [0,0,0,0], [3,5,15,30]],
  ['沙滩拾取物（贝壳等）', [0,0,0,0], [0.5,1,2,5], [0,0,0,0], [1,2,3,5]],
] as const;
const tierCaps = [15,20,25,30,35,40,45,50,55,60,65,75];
export const emptyBlend = (): Blend => ({ level: 1, counts: Array(40).fill(0) });

export function evaluate({ level, counts }: Blend) {
  if (!Number.isInteger(level) || level < 1 || level > 12 || counts.length !== 40 ||
      counts.some(n => !Number.isInteger(n) || n < 0 || n > 50)) {
    throw new RangeError('投料参数无效');
  }
  const total = counts.reduce((a, n) => a + n, 0);
  const [nitrogen, phosphorus, potassium, score] = ([1, 2, 3, 4] as const).map(
    k => counts.reduce((sum, n, i) => sum + materials[Math.floor(i / 4)][k][i % 4] * n, 0));
  const threshold = level >= 3 ? 7 : 10;
  const bags = total === 0 ? 0 : score < threshold ? 2 : score < 15 ? 10 :
    Math.min(tierCaps[level - 1], Math.floor(score / 5) * 5);
  const minutes = bags === 0 ? 0 : bags < 15 ? 160 : bags * 16;
  const superior = nitrogen >= 8 && potassium >= 2;
  const faster = !superior && phosphorus >= 6 && potassium >= 2;
  const weights = [5000, superior ? 4500 : 2500, faster ? 4500 : 2500];
  const probabilities = weights.map(w => w / weights.reduce((a, b) => a + b, 0));
  return { total, nitrogen, phosphorus, potassium, score, bags, minutes, probabilities, superior, faster };
}
