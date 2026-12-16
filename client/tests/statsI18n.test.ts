import { describe, expect, it } from 'vitest';
import { vietnameseName } from '@/utils/fishingNames';
import { localizedCreatureName } from '@/utils/fishingSpecies';

describe('localizedCreatureName', () => {
  it('uses official Vietnamese names, English otherwise and keeps Chinese UIs untouched', () => {
    expect(localizedCreatureName('红纹刺鳅', 'vi-VN')).toBe('Cá Chạch Lửa');
    expect(localizedCreatureName('红纹刺鳅', 'en-US')).toBe('Fire Eel');
    expect(localizedCreatureName('红纹刺鳅', 'zh-CN')).toBe('红纹刺鳅');
    expect(localizedCreatureName('红纹刺鳅', 'zh-TW')).toBe('红纹刺鳅');
  });

  it('normalizes OCR / traditional fish variants and keeps unknown names', () => {
    expect(localizedCreatureName('虎河豚', 'en-US')).toBe('Tiger Puffer');
    expect(localizedCreatureName('虎河豚', 'vi-VN')).toBe(vietnameseName('虎河鲀') ?? 'Tiger Puffer');
    expect(localizedCreatureName('不存在的神秘鱼', 'vi-VN')).toBe('不存在的神秘鱼');
  });
});
