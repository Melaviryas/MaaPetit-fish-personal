import { create } from 'zustand';
import { toast } from 'sonner';
import { useAppStore } from '@/stores/appStore';
import { normalizeAgentConfigs } from '@/types/interface';
import {
  connectPreferredController,
  requiresUnlockedWorkstation,
  resolvePreferredController,
} from '@/utils/controller';
import { computeResourcePaths } from '@/utils/resourcePath';
import { buildPiEnvVars } from '@/utils/piEnv';
import { getInterfaceLangKey } from '@/i18n';
import { isTauri } from '@/utils/paths';
import { startGlobalCallbackListener, waitForCtrlResult, waitForResResult, waitForTaskResult } from '@/components/connection/callbackCache';
import { maaService } from './maaService';
import { dailyWindowReserved, reserveDailyWindow } from './explorationService';
import { stopInstanceTasks } from './taskStopService';

const INSTANCE_ID = 'maapetit-fishing';
type Status = 'idle' | 'starting' | 'fishing' | 'stopping';
export const useFishingStore = create<{ status: Status }>(() => ({ status: 'idle' }));

let pending: Promise<void> | null = null;
let cancellation: AbortController | null = null;

export function fishingBusy() {
  return pending !== null;
}

export function stopFishing() {
  if (!pending) return;
  useFishingStore.setState({ status: 'stopping' });
  cancellation?.abort();
}

/**
 * One fishing session at the current spot. It takes the window like a daily run,
 * so the assist features pause and resume by themselves afterwards.
 */
let previewOwner = '';
export function stopPreview(key:string) {
  if (previewOwner === key && key) stopFishing();
}
export function startFishing(previewKey = ''): Promise<void> {
  if (pending) return pending;
  const abort = new AbortController();
  cancellation = abort;
  if(!previewKey)return Promise.reject(Error('缺少预览令牌'));
  previewOwner = previewKey;
  pending = run(abort.signal).finally(() => {
    previewOwner = '';
    pending = null;
    cancellation = null;
    useFishingStore.setState({ status: 'idle' });
  });
  return pending;
}

async function run(signal: AbortSignal) {
  let release: (() => void) | undefined;
  let created = false;
  let submitted = false;
  const check = () => { if (signal.aborted) throw new Error('钓鱼已停止'); };
  try {
    if (!isTauri()) throw new Error('请在桌面客户端钓鱼。');
    const state = useAppStore.getState();
    const busy = '请等待当前任务结束后再钓鱼。';
    if (dailyWindowReserved() || state.instances.some((instance) => instance.isRunning)) throw new Error(busy);
    const pi = state.projectInterface;
    const activeInstance = state.instances.find((item) => item.id === state.activeInstanceId);
    const preferredName = state.activeInstanceId
      ? state.selectedController[state.activeInstanceId]
      : undefined;
    const controller = resolvePreferredController(
      pi?.controller ?? [],
      preferredName || activeInstance?.controllerName,
    );
    const resource = pi?.resource[0];
    if (!pi || !controller || !resource) throw new Error('请先加载项目资源。');
    if (requiresUnlockedWorkstation(controller.type) && await maaService.isWorkstationLocked()) {
      throw new Error('请解锁桌面后再钓鱼。');
    }
    check();
    release = await reserveDailyWindow();
    check();
    const backend = await maaService.getAllStates();
    if (!backend) throw new Error('无法读取任务状态。');
    if (Object.values(backend.instances).some((item) => item.isRunning)) throw new Error(busy);
    if (!state.maaInitialized) await maaService.init();
    await startGlobalCallbackListener();
    check();
    await maaService.createInstance(INSTANCE_ID);
    created = true;
    const connection = await connectPreferredController(controller, activeInstance?.savedDevice, {
      mode: state.hdrCaptureMode,
      brightness: state.hdrBrightness,
    });
    if (!connection) throw new Error('请先打开游戏。');
    const ctrlId = await maaService.connectController(INSTANCE_ID, connection.config);
    state.registerCtrlIdName(INSTANCE_ID, ctrlId, connection.deviceName, connection.targetType);
    if (await waitForCtrlResult(ctrlId) !== 'succeeded') throw new Error('连接游戏窗口失败。');
    check();
    const resources = await maaService.loadResource(INSTANCE_ID, computeResourcePaths(resource, controller, state.basePath));
    const loaded = await Promise.all(resources.map((value) => waitForResResult(value, 60000)));
    if (!resources.length || loaded.some((result) => result !== 'succeeded')) throw new Error('钓鱼资源加载失败。');
    check();
    const envs = buildPiEnvVars({ projectInterface: pi, controllerName: controller.name, resourceName: resource.name,
      language: state.language, maaVersion: state.maaVersion,
      translations: state.interfaceTranslations[getInterfaceLangKey(state.language)] });
    const entry = 'MaaPetit_PondPreview', label = '实时检测预览';
    state.registerEntryTaskName(entry, label);
    submitted = true;
    const ids = await maaService.startTasks(INSTANCE_ID, [{ entry, task_name: 'pond_preview', selected_task_id: INSTANCE_ID,
      pipeline_override: '[]' }],
    normalizeAgentConfigs(pi.agent), state.basePath, state.tcpCompatMode, envs);
    ids.forEach((value) => state.registerTaskIdName(value, label));
    if (ids.length !== 1) throw new Error('钓鱼任务提交失败。');
    const outcome = await waitForTaskResult(ids[0], { signal });
    check();
    if (outcome !== 'succeeded') throw new Error('预览未完成，请检查游戏截图和连接。');
  } catch (error) {
    if (!signal.aborted) toast.error(String(error instanceof Error ? error.message : error));
  } finally {
    try {
      if (submitted && !await stopInstanceTasks(INSTANCE_ID)) toast.error('钓鱼尚未停止，请稍后再试。');
      if (created) await maaService.destroyInstance(INSTANCE_ID);
    } catch (error) {
      toast.error(String(error instanceof Error ? error.message : error));
    }
    release?.();
  }
}
