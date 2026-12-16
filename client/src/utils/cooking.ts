export const defaults = {
  quality:'blue', batch:true, limit:'unlimited', custom:'',
  screenshot:false, directory:'', mask:true,
};
export type CookingSettings = typeof defaults;
export const limits = ['unlimited','5','10','15','20','custom'];
export const qualities = ['white','blue','purple','gold'];

export function cookingParams(s:CookingSettings) {
  const custom = s.limit === 'custom';
  const raw = custom ? s.custom : s.limit;
  if (!limits.includes(s.limit) || !qualities.includes(s.quality) ||
      (s.limit !== 'unlimited' && (typeof raw !== 'string' ||
       !/^[1-9][0-9]*$/.test(raw) || Number(raw)>2147483647))) return null;
  return {max_rounds:s.limit==='unlimited'?0:Number(raw), custom_rounds:custom,
    max_quality:s.quality, auto_max_batch:s.batch,
    auto_miracle_feast_screenshot:s.screenshot,
    miracle_feast_screenshot_dir:s.directory, miracle_feast_screenshot_mask_uid:s.mask};
}
