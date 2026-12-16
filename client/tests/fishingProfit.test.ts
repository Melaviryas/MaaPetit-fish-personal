import { describe,expect,it,vi } from 'vitest';
import {
  DEFAULT_FISHING_PROFIT_SETTINGS as defaults, calcCoinsPerHour, calcWeightedUnitPrice,
  estimateFishingProfit, loadFishingProfitSettings, lookupFishPriceInfo, normalizeStarWeights,
  saveFishingProfitSettings,
} from '@/utils/fishingProfit';

describe('direct fishing resale',()=>{
  it('retains original weights and fish OCR alias behavior',()=>{
    expect(normalizeStarWeights(defaults.starWeights)).toEqual({p1:0.65,p2:0.3,p3:0.05});
    expect(lookupFishPriceInfo('紅紋刺鰍')?.canonicalName).toBe('红纹刺鳅');
    expect(lookupFishPriceInfo('not a fish')).toBeNull();
    expect(calcWeightedUnitPrice([100,200,300],{star1:100,star2:0,star3:0})).toBe(100);
  });
  it('preserves price range, priced and unknown counts; does not sell radiant by default',()=>{
    const name='虹鳟';
    const info=lookupFishPriceInfo(name)!;
    const input={fish:{[name]:3,unknown:1},radiantFish:{[name]:1},unidentifiedCatches:2,durationSecs:7200};
    const kept=estimateFishingProfit(input,defaults);
    expect(kept).toMatchObject({directMin:info.sellPrices[0]*2,directMax:info.sellPrices[2]*2,
      pricedCount:2,unpricedCount:3,excludedRadiantCount:1});
    const sold=estimateFishingProfit(input,{...defaults,radiantPolicy:'sell_star3'});
    expect(sold.directWeighted-kept.directWeighted).toBeCloseTo(info.sellPrices[2]);
    expect(sold.pricedCount).toBe(3);
    expect(sold.directCoinsPerHour).toBe(Math.round(sold.directWeighted/2));
    expect(calcCoinsPerHour(100,29)).toBe(0);
  });
  it('round trips supported settings without carrying unrelated preferences',()=>{
    const storage=new Map<string,string>();
    vi.stubGlobal('localStorage',{setItem:(k:string,v:string)=>storage.set(k,v),getItem:(k:string)=>storage.get(k)});
    try {
      const prefs={starWeights:{star1:20,star2:30,star3:50},radiantPolicy:'sell_star3' as const};
      saveFishingProfitSettings(prefs);
      expect(loadFishingProfitSettings()).toEqual(prefs);
    } finally {vi.unstubAllGlobals();}
  });
});
