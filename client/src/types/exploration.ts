import type { OptionValue } from './interface';

export type ExplorationCategory = 'explore' | 'activity' | 'claim';

export const explorationFeatures = [
  {
    key: 'AssistDialogue',
    category: 'explore' as ExplorationCategory,
    label: '自动对话',
    description: '检测到对白气泡时自动推进对白并按设置处理选项。',
    defaultValue: true,
  },
  {
    key: 'AssistAutoJump',
    category: 'explore' as ExplorationCategory,
    label: '自动跳跃',
    description: '跑图经过低矮障碍或草丛弹出右侧黄色跳跃提示时自动按空格翻越。',
    defaultValue: false,
  },
  {
    key: 'AssistAutoSprint',
    category: 'explore' as ExplorationCategory,
    label: '自动疾跑',
    description: '游戏在前台时，移动中识别右下角跑步图标，自动按 Shift 疾跑。',
    defaultValue: false,
  },
  {
    key: 'AssistAutoEat',
    category: 'explore' as ExplorationCategory,
    label: '自动吃食物',
    description: '饥饿值为 0 且已配置快捷食物时自动按 Z 吃食物，未配置食物时自动跳过。',
    defaultValue: false,
  },
  {
    key: 'AssistFishing',
    category: 'activity' as ExplorationCategory,
    label: '自动提竿',
    description: '手动抛竿后监测咬钩图标，自动按住左键收线并防红线断线，支持后台自动收线。',
    defaultValue: false,
  },
  {
    key: 'AssistHarvestStats',
    category: 'activity' as ExplorationCategory,
    label: '常驻渔获统计',
    description: '常驻监测左侧获得提示与焕彩对白，自动记录手动或辅助获得的渔获。',
    defaultValue: true,
  },
  {
    key: 'AssistFootprints',
    category: 'claim' as ExplorationCategory,
    label: '足迹手册自动领取',
    description: '手动打开足迹手册时自动领取可见常驻卡片与每日绕圈奖励，领完不强制关闭页面。',
    defaultValue: false,
  },
] as const;

export type ExplorationFeature = typeof explorationFeatures[number]['key'];
export type ExplorationSettings = Record<ExplorationFeature, boolean>;
export const EXPLORATION_INSTANCE_ID = 'maapetit-exploration';

export function normalizeExplorationSettings(
  saved?: Partial<ExplorationSettings>,
  legacy?: Record<string, OptionValue>,
): ExplorationSettings {
  return Object.fromEntries(explorationFeatures.map(({ key, defaultValue }) => {
    const old = legacy?.[key];
    const value = typeof saved?.[key] === 'boolean' ? saved[key]
      : old?.type === 'switch' ? old.value
      : old?.type === 'select' ? old.caseName === 'Yes' : defaultValue;
    return [key, value];
  })) as ExplorationSettings;
}
