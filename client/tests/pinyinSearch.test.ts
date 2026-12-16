import { describe, expect, it } from 'vitest';
import { pinyin } from 'pinyin-pro';
import { matchesHandbookQuery } from '@/utils/fishingNames';
import { isPinyinSearchQuery, matchesPinyinQuery, matchesPinyinText } from '@/utils/pinyinSearch';

describe('pinyinSearch core matching', () => {
  it('supports initials, full pinyin, partial syllable prefix, spaced pinyin, and mixed Chinese+pinyin', () => {
    expect(matchesPinyinText('时鱼汤', 'syt')).toBe(true);
    expect(matchesPinyinText('时鱼汤', 'SYT')).toBe(true);
    expect(matchesPinyinText('时鱼汤', 'yt')).toBe(true);
    expect(matchesPinyinText('时鱼汤', 'shiyutang')).toBe(true);
    expect(matchesPinyinText('时鱼汤', 'shiyut')).toBe(true);
    expect(matchesPinyinText('时鱼汤', 'shi yu')).toBe(true);
    expect(matchesPinyinText('时鱼汤', '时yt')).toBe(true);
    expect(matchesPinyinText('黑绒月季', 'hryj')).toBe(true);
    expect(matchesPinyinText('黑绒月季', 'yj')).toBe(true);
    expect(matchesPinyinText('黑绒月季', 'heirong')).toBe(true);
    expect(matchesPinyinText('大花马齿苋', 'dhmcx')).toBe(true);
    expect(matchesPinyinText('大花马齿苋', 'mcx')).toBe(true);
  });

  it('supports ü via v or u, polyphones, traditional Chinese, and rare fish Hanzi', () => {
    expect(matchesPinyinText('绿向日葵', 'lxrk')).toBe(true);
    expect(matchesPinyinText('绿向日葵', 'lvxrk')).toBe(true);
    expect(matchesPinyinText('绿向日葵', 'luxrk')).toBe(true);

    // 多音字
    expect(matchesPinyinText('朝颜矮牵牛', 'zyaqn')).toBe(true);
    expect(matchesPinyinText('朝颜矮牵牛', 'cyaqn')).toBe(true);
    expect(matchesPinyinText('長吻魚', 'cwy')).toBe(true);
    expect(matchesPinyinText('長吻魚', 'zwy')).toBe(true);

    // 繁体与生僻鱼类汉字（鿕 / 䰾）
    expect(matchesPinyinText('貝殼', 'bk')).toBe(true);
    expect(matchesPinyinText('貝殼', 'beike')).toBe(true);
    expect(matchesPinyinText('玫瑰鿕', 'mgd')).toBe(true);
    expect(matchesPinyinText('玫瑰鿕', 'meiguidan')).toBe(true);
    expect(matchesPinyinText('倒刺䰾', 'dcb')).toBe(true);
    expect(matchesPinyinText('倒刺䰾', 'daociba')).toBe(true);
  });

  it('requires contiguous word-boundary matches to avoid noisy mid-word false positives', () => {
    expect(matchesPinyinText('友邻秘方、生日赠礼或活动解锁的专属食谱', 'ylsp')).toBe(false);
    expect(matchesPinyinText('友邻秘方、生日赠礼或活动解锁的专属食谱', 'ylmf')).toBe(true);
    // 防止首字母从词中间起算误命中（如 yg 不应匹配「钓[鱼高]手」，但仍可匹配「通过云果获得食谱」）
    expect(matchesPinyinText('钓鱼高手', 'yg')).toBe(false);
    expect(matchesPinyinText('钓鱼高手', 'dy')).toBe(true);
    expect(matchesPinyinText('钓鱼高手', 'dygs')).toBe(true);
    expect(matchesPinyinText('通过云果获得食谱', 'yg')).toBe(true);
    expect(matchesPinyinText('Fire Eel', 'fire')).toBe(true);
    expect(matchesPinyinText('Fire Eel', 'syt')).toBe(false);
    expect(matchesPinyinText(undefined, 'syt')).toBe(false);
    expect(matchesPinyinText('时鱼汤', '')).toBe(true);
    expect(matchesPinyinQuery('', undefined)).toBe(false);
    expect(matchesPinyinQuery('', '时鱼汤')).toBe(true);
  });

  it('uses the same search matcher for fishing names and rarity labels', () => {
    expect(matchesHandbookQuery('hzcq', '红纹刺鳅')).toBe(false);
    expect(matchesHandbookQuery('hwcq', '红纹刺鳅')).toBe(true);
  });
});
