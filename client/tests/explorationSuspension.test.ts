import { expect, it, vi } from 'vitest';

// Mock the host, but exercise the resident-assist preference and queue transitions.
const mocks = vi.hoisted(() => ({
  setExplorationEnabledPreference: vi.fn(),
  getAllStates: vi.fn<() => Promise<{ instances: Record<string, { isRunning: boolean }> } | null>>(async () => null),
  globalOptionValues: {} as Record<string, { type: 'select'; caseName: string }>,
  startTasks: vi.fn(async () => [42]),
  stopInstanceTasks: vi.fn(async () => true),
}));

vi.mock('@/stores/appStore', () => ({
  useAppStore: {
    getState: () => ({
      instances: [],
      explorationSettings: { autoDaily: true },
      maaInitialized: true,
      projectInterface: { controller: [], resource: [{ name: 'default' }], task: [] },
      globalOptionValues: mocks.globalOptionValues,
      interfaceTranslations: {},
      registerCtrlIdName: vi.fn(),
      registerEntryTaskName: vi.fn(),
      registerTaskIdName: vi.fn(),
      activeInstanceId: '',
      selectedController: {},
      hdrCaptureMode: 'off',
      hdrBrightness: 0,
      addLog: vi.fn(),
      setExplorationEnabledPreference: mocks.setExplorationEnabledPreference,
    }),
  },
}));

vi.mock('../src/services/maaService', () => ({
  maaService: {
    getAllStates: mocks.getAllStates,
    connectController: vi.fn(async () => 1),
    loadResource: vi.fn(async () => [2]),
    beginManual: vi.fn(async () => 'assist-run'),
    startTasks: mocks.startTasks,
    init: vi.fn(async () => undefined),
    destroyInstance: vi.fn(async () => undefined),
    createInstance: vi.fn(async () => undefined),
  },
}));

vi.mock('../src/services/displayProfileService', () => ({ syncDisplayProfile: vi.fn() }));
vi.mock('../src/services/taskStopService', () => ({ stopInstanceTasks: mocks.stopInstanceTasks }));
vi.mock('../src/services/taskService', () => ({ taskService: {} }));
vi.mock('@/components/connection/callbackCache', () => ({
  startGlobalCallbackListener: vi.fn(),
  waitForCtrlResult: vi.fn(async () => 'succeeded'),
  waitForResResult: vi.fn(async () => 'succeeded'),
}));
vi.mock('@/utils/controller', () => ({
  connectPreferredController: vi.fn(async () => ({ config: {} })),
  getLinuxDiscoveryNeeds: () => null,
  requiresUnlockedWorkstation: () => false,
  resolvePreferredController: () => ({ type: 'Win32', name: 'test' }),
}));
vi.mock('@/utils/resourcePath', () => ({ computeResourcePaths: () => [] }));
vi.mock('@/utils/pipelineOverride', () => ({ generateTaskPipelineOverride: () => undefined }));
vi.mock('@/utils/piEnv', () => ({ buildPiEnvVars: () => ({}) }));
vi.mock('@/utils/paths', () => ({
  isTauri: () => false,
  detectPlatform: () => 'windows',
  isLinuxOS: () => false,
  isWindowsOS: () => true,
  isWaylandSession: () => false,
}));
vi.mock('@/i18n', () => ({
  default: { t: (key: string) => key },
  getInterfaceLangKey: () => 'zh-CN',
}));
vi.mock('@/utils/logger', () => {
  const stub = () => ({ info: vi.fn(), warn: vi.fn(), error: vi.fn(), debug: vi.fn() });
  return {
    loggers: { task: stub(), app: stub(), agent: stub() },
    createLogger: () => stub(),
  };
});
vi.mock('sonner', () => ({ toast: { error: vi.fn(), info: vi.fn(), warning: vi.fn() } }));

import {
  explorationEnabled,
  explorationOwnsWindow,
  initializeExploration,
  queueWindowWork,
  setExplorationEnabled,
  useExplorationStore,
} from '@/services/explorationService';

import { EXPLORATION_INSTANCE_ID } from '@/types/exploration';

const status = () => useExplorationStore.getState().status;

it('does not restart a running assist for queue power changes, but still applies game settings', async () => {
  mocks.getAllStates.mockResolvedValue({ instances: { [EXPLORATION_INSTANCE_ID]: { isRunning: true } } });
  const reconcile = async () => {
    initializeExploration(true);
    await queueWindowWork(async () => {});
    expect(status()).toBe('running');
  };
  try {
    await reconcile();
    for (const caseName of ['Off', 'Display', 'System']) {
      mocks.globalOptionValues.TaskKeepAwake = { type: 'select', caseName };
      await reconcile();
    }
    expect(mocks.stopInstanceTasks).not.toHaveBeenCalled();
    expect(mocks.startTasks).toHaveBeenCalledTimes(1);

    mocks.globalOptionValues.FocusLostBehavior = { type: 'select', caseName: 'Return' };
    await reconcile();
    expect(mocks.stopInstanceTasks).toHaveBeenCalledTimes(1);
    expect(mocks.startTasks).toHaveBeenCalledTimes(2);
  } finally {
    setExplorationEnabled(false);
    await queueWindowWork(async () => {});
    mocks.getAllStates.mockResolvedValue(null);
    mocks.globalOptionValues = {};
  }
});

it('the resident assist remains opted in while waiting, and the user can stop it', async () => {
  initializeExploration(true);
  await vi.waitFor(() => expect(status()).toBe('waiting'));
  expect(explorationEnabled()).toBe(true);
  expect(explorationOwnsWindow()).toBe(false);
  setExplorationEnabled(false);
  await vi.waitFor(() => expect(status()).toBe('off'));
  expect(mocks.setExplorationEnabledPreference).toHaveBeenCalledWith(false);
});
