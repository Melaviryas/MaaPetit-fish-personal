import { describe, expect, it } from 'vitest';

import { buildTaskFailureHint, resolveTaskFailureReason } from '@/utils/taskFailureHints';

describe('buildTaskFailureHint', () => {
  it('只给保留的游戏启动前置返回固定提示', () => {
    expect(
      buildTaskFailureHint({ entryName: '__MXU_PRETASK__start_game', taskLabel: '启动游戏' }),
    ).toBe('taskRuntime.failureHints.start_game');
    for (const entryName of ['daily_routine', 'crop_market_check', 'galactic_bazaar_daily']) {
      expect(buildTaskFailureHint({ entryName, taskLabel: '已退役任务' })).toBeNull();
    }
  });

  it('未识别或缺失入口返回 null', () => {
    expect(buildTaskFailureHint({ entryName: 'unknown_entry', taskLabel: '未知任务' })).toBeNull();
    expect(buildTaskFailureHint({ entryName: '', taskLabel: '' })).toBeNull();
  });

  it('提示只取决于入口，与动态任务名无关', () => {
    const withSecret = buildTaskFailureHint({
      entryName: '__MXU_PRETASK__start_game',
      taskLabel: 'ERROR raw stack token=secret',
    });
    const plain = buildTaskFailureHint({ entryName: '__MXU_PRETASK__start_game', taskLabel: '启动游戏' });
    expect(withSecret).toBe(plain);
  });
});

describe('resolveTaskFailureReason', () => {
  it('命中白名单时返回固定提示', () => {
    expect(resolveTaskFailureReason({ entryName: '__MXU_PRETASK__start_game', taskLabel: '启动游戏' })).toBe(
      'taskRuntime.failureHints.start_game',
    );
  });

  it('未命中时使用固定兜底，绝不使用动态内容', () => {
    const reason = resolveTaskFailureReason({
      entryName: 'unknown_entry',
      taskLabel: 'Error: connect ECONNREFUSED 127.0.0.1:8080',
    });
    expect(reason).toBe('taskRuntime.notifyFailureGenericReason');
    expect(reason).not.toContain('ECONNREFUSED');
  });
});
