import { useCallback, useEffect, useRef, useState } from 'react';
import { invoke } from '@tauri-apps/api/core';
import { emit, listen } from '@tauri-apps/api/event';
import { getCurrentWindow } from '@tauri-apps/api/window';
import { ChevronDown, ChevronUp, Fish, GripHorizontal, Lock, Unlock, EyeOff } from 'lucide-react';

import { useOverlayWindowSync } from '@/hooks/useOverlayWindowSync';
import {duration, overlayKey, type Summary} from '@/services/fishingRun';
import { isTauri } from '@/utils/paths';

interface OverlayBackendConfig {
  enabled: boolean;
  visible: boolean;
  position: string;
  customX?: number | null;
  customY?: number | null;
  collapsed: boolean;
  clickThroughLocked: boolean;
  opacity: number;
  headerHeight?: number;
  fishingActive: boolean;
  language?: string | null;
}

const DEFAULT_CONFIG: OverlayBackendConfig = {
  enabled: true,
  visible: true,
  position: 'top-right',
  collapsed: false,
  clickThroughLocked: false,
  opacity: 0.84,
  headerHeight: 36,
  fishingActive: false,
};

function readSummary():Summary|null{
  try{return JSON.parse(localStorage.getItem(overlayKey)||'null')}catch{return null}
}

export function FishingOverlayApp() {
  const [config, setConfig] = useState<OverlayBackendConfig>(DEFAULT_CONFIG);
  const [run,setRun]=useState(readSummary);
  const [nowTick, setNowTick] = useState<number>(() => Date.now());
  const rootRef = useRef<HTMLDivElement>(null);
  const headerRef = useRef<HTMLDivElement>(null);
  const draggingRef = useRef(false);

  useEffect(()=>{
    const tick=()=>{setRun(readSummary());setNowTick(Date.now())};
    const timer=window.setInterval(tick,1000);
    window.addEventListener('storage',tick);
    return ()=>{window.clearInterval(timer);window.removeEventListener('storage',tick)};
  },[]);

  // 初始化配置与实时事件监听
  useEffect(() => {
    if (!isTauri()) return;
    let disposed = false;
    const unlisteners: Array<() => void> = [];

    invoke<OverlayBackendConfig>('get_fishing_overlay_config')
      .then((cfg) => {
        if (!disposed && cfg) {
          setConfig((prev) => ({ ...prev, ...cfg }));
        }
      })
      .catch(() => {});



    void listen<OverlayBackendConfig>('fishing-overlay-config', (event) => {
      if (!disposed && event.payload) {
        setConfig((prev) => ({ ...prev, ...event.payload }));
      }
    }).then((fn) => {
      if (disposed) fn();
      else unlisteners.push(fn);
    });

    return () => {
      disposed = true;
      unlisteners.forEach((fn) => fn());
    };
  }, []);

  // 监听内容自然尺寸、DPI/文本缩放与可用区域变化，同步原生窗口物理尺寸
  const { fitTransformStyle, requestResync } = useOverlayWindowSync({
    rootRef,
    headerRef,
    sizeCommand: 'fishing_overlay_set_size',
    layoutEvent: 'fishing-overlay-layout',
    fallbackHeaderHeight: 36,
    layoutKey: `${config.collapsed ? 'c' : 'e'}:${run?.name}`,
  });

  const toggleCollapsed = useCallback(() => {
    setConfig((prev) => {
      const next = !prev.collapsed;
      void emit('fishing-overlay-collapsed-changed', { collapsed: next });
      return { ...prev, collapsed: next };
    });
    window.setTimeout(() => {
      void invoke('fishing_overlay_focus_game').catch(() => {});
    }, 30);
  }, []);

  const toggleClickThroughLock = useCallback(() => {
    setConfig((prev) => {
      const next = !prev.clickThroughLocked;
      void emit('fishing-overlay-lock-changed', { clickThroughLocked: next });
      return { ...prev, clickThroughLocked: next };
    });
    window.setTimeout(() => {
      void invoke('fishing_overlay_focus_game').catch(() => {});
    }, 30);
  }, []);

  const handleHeaderPointerDown = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      if (e.button !== 0) return;
      const target = e.target as HTMLElement | null;
      if (target?.closest('[data-no-drag="true"]')) return;

      const startX = e.clientX;
      const startY = e.clientY;
      let moved = false;

      const onMove = (moveEv: PointerEvent) => {
        if (moved) return;
        const dx = moveEv.clientX - startX;
        const dy = moveEv.clientY - startY;
        if (dx * dx + dy * dy >= 16) {
          moved = true;
          cleanup();
          draggingRef.current = true;
          void (async () => {
            try {
              await invoke('fishing_overlay_begin_drag');
              await getCurrentWindow().startDragging();
            } catch {
              // 忽略取消拖动异常
            } finally {
              draggingRef.current = false;
              await invoke('fishing_overlay_finish_drag').catch(() => {});
              requestResync({ resetCalibration: false });
            }
          })();
        }
      };

      const onUp = () => {
        cleanup();
        if (!moved && !draggingRef.current) {
          toggleCollapsed();
        }
      };

      const cleanup = () => {
        window.removeEventListener('pointermove', onMove);
        window.removeEventListener('pointerup', onUp);
        window.removeEventListener('pointercancel', onUp);
      };

      window.addEventListener('pointermove', onMove);
      window.addEventListener('pointerup', onUp);
      window.addEventListener('pointercancel', onUp);
    },
    [requestResync, toggleCollapsed],
  );

  const bgAlpha = Math.max(0.45, Math.min(0.95, config.opacity > 1 ? config.opacity / 100 : config.opacity));
  const isLive = !!run && !run.end && !run.paused;
  const status = !run?'待机':run.end?'已结束':run.paused?'已暂停':'运行中';
  const coins = run?.priced ? '≈ '+Math.round(run.revenue).toLocaleString('zh-CN')+' 碎钱' : '—';
  const elapsed = run ? duration(run,nowTick):'00:00:00';

  return (
    <div
      ref={rootRef}
      style={{
        backgroundColor: `rgba(14, 24, 34, ${bgAlpha.toFixed(2)})`,
        width: config.collapsed ? '420px' : '310px',
        ...fitTransformStyle,
      }}
      className="select-none rounded-xl border border-sky-200/20 text-slate-100 shadow-2xl backdrop-blur-md"
    >
      {/* 顶部抬头栏：单击展开/收起，按住拖动位置 */}
      <div
        ref={headerRef}
        onPointerDown={handleHeaderPointerDown}
        title="单击抬头展开/收起，按住拖动位置"
        className="flex items-center justify-between gap-2 px-3 py-2 cursor-grab active:cursor-grabbing border-b border-white/10"
      >
        <div className="flex items-center gap-2 min-w-0">
          <div className="flex h-5 w-5 shrink-0 items-center justify-center rounded-md bg-emerald-400/15 text-emerald-300">
            <Fish className="h-3.5 w-3.5" />
          </div>
          <span className="text-xs font-bold truncate">{run?.name||'钓鱼统计'}</span>
          {config.collapsed&&<span className="text-[11px] tabular-nums shrink-0">{elapsed} · {run?.count||0} 条 · {coins}</span>}
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          <span className="inline-flex items-center gap-1 rounded-full bg-white/8 px-2 py-0.5 text-[10px] font-medium text-slate-200">
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                isLive ? 'bg-emerald-400 animate-pulse' : 'bg-slate-400'
              }`}
            />
            {status}
          </span>

          <button
            type="button"
            data-no-drag="true"
            onClick={toggleClickThroughLock}
            title={
              config.clickThroughLocked
                ? '已锁定全窗穿透（按住 Alt 悬停抬头可解锁）'
                : '智能穿透中（主体穿透，点击锁定全窗穿透）'
            }
            className={`flex h-5 w-5 items-center justify-center rounded transition-colors ${
              config.clickThroughLocked
                ? 'bg-amber-400/20 text-amber-300 hover:bg-amber-400/30'
                : 'text-slate-300/80 hover:bg-white/10 hover:text-white'
            }`}
          >
            {config.clickThroughLocked ? (
              <Lock className="h-3 w-3" />
            ) : (
              <Unlock className="h-3 w-3" />
            )}
          </button>

          <button
            type="button"
            data-no-drag="true"
            onClick={toggleCollapsed}
            title={config.collapsed ? '展开详情' : '收起为紧凑条'}
            className="flex h-5 w-5 items-center justify-center rounded text-slate-300/80 hover:bg-white/10 hover:text-white transition-colors"
          >
            {config.collapsed ? (
              <ChevronDown className="h-3.5 w-3.5" />
            ) : (
              <ChevronUp className="h-3.5 w-3.5" />
            )}
          </button>

          <button type="button" data-no-drag="true" title="隐藏悬浮窗" aria-label="隐藏悬浮窗"
            onClick={() => {
              void emit('fishing-overlay-hide');
              void invoke('fishing_overlay_focus_game').catch(() => {});
            }}
            className="flex h-5 w-5 items-center justify-center rounded text-slate-300 hover:bg-white/15 hover:text-white">
            <EyeOff className="h-3.5 w-3.5" />
          </button>
          <GripHorizontal className="h-3.5 w-3.5 text-slate-400/70" />
        </div>
      </div>

      {!config.collapsed&&<div className="px-4 py-3 text-xs tabular-nums space-y-2">
        <div className="flex justify-between">有效时长<strong>{elapsed}</strong></div>
        <div className="flex justify-between">本次钓获<strong className="text-emerald-300">{run?.count||0} 条</strong></div>
        <div className="flex justify-between">预计直售收益<strong className="text-amber-300">{coins}</strong></div>
        {run&&run.count>run.priced&&<p className="text-slate-400">其中 {run.count-run.priced} 条未计价</p>}
      </div>}
    </div>
  );
}
