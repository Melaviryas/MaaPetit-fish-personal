import {ExtensionManager, ExtensionTool} from '@/modules/extensions/ExtensionPages';
import {CookingPage} from './CookingPage';
import { Suspense, useEffect, useRef, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { useAppStore } from '@/stores/appStore';
import { BackgroundOverlay } from '@/components/BackgroundOverlay';
import { ConnectionLostOverlay } from '@/components/app/ConnectionLostOverlay';
import { WebUIBetaBanner } from '@/components/app/WebUIBetaBanner';
import { TitleBar } from '@/components/TitleBar';
import { Toolbar } from '@/components/Toolbar';
import { ConnectionPanel } from '@/components/ConnectionPanel';
import { ResidentAssistModal } from '@/components/ResidentAssistModal';
import { isTauri } from '@/utils/paths';
import { playInterfaceEntry } from '@/utils/interfaceMotion';
import { DesktopSidebar } from './DesktopSidebar';
import { StatusBar } from './StatusBar';
import { ConnectPopover } from './ConnectPopover';
import { useShell } from './ShellContext';
import {TestAndLogs} from '@/adapters/test-and-logs';

export interface DesktopAppShellProps {
  backgroundImageDataUrl?: string;
  backgroundOpacity: number;
  topBanner?: ReactNode;
  globalModals: ReactNode;
  mainWorkspace: ReactNode;
  statisticsView: ReactNode;
  settingsView: ReactNode;
  toaster: ReactNode;
}

export function DesktopAppShell({
  backgroundImageDataUrl,
  backgroundOpacity,
  topBanner,
  globalModals,
  mainWorkspace,
  statisticsView,
  settingsView,
  toaster,
}: DesktopAppShellProps) {
  const { t } = useTranslation();
  const currentPage = useAppStore((s) => s.currentPage);
  const interfaceMotionEnabled = useAppStore((s) => s.interfaceMotionEnabled);
  const setCurrentPage = useAppStore((s) => s.setCurrentPage);
  const rawDialogueHotkey = useAppStore((s) => s.hotkeys?.toggleDialogue || 'F9');

  const {
    showAddTaskPanel,
    toggleAddTaskPanel,
    toolbarSlotEl,
    connectionSlotEl,
  } = useShell();

  const dialogueHotkey =
    rawDialogueHotkey === 'MouseX1'
      ? t('mouseKey.x1')
      : rawDialogueHotkey === 'MouseX2'
        ? t('mouseKey.x2')
        : rawDialogueHotkey === 'MouseMiddle'
          ? t('mouseKey.middle')
          : rawDialogueHotkey;

  const mainRef = useRef<HTMLElement>(null);
  const previousPageRef = useRef(currentPage);

  useEffect(() => {
    if (previousPageRef.current === currentPage) return;
    previousPageRef.current = currentPage;
    const animation = playInterfaceEntry(mainRef.current, interfaceMotionEnabled);
    return () => animation?.cancel();
  }, [currentPage, interfaceMotionEnabled]);

  const returnToMain = () => {
    setCurrentPage('main');
  };

  const renderMainRoute = () => {
    switch (currentPage) {
      case 'extensions': return <ExtensionManager/>;
      case 'extensionTool': return <ExtensionTool/>;
      case 'cook': return <CookingPage/>;
      case 'testLogs':
        return <TestAndLogs/>;
      case 'statistics':
        return <Suspense fallback={null}>{statisticsView}</Suspense>;
      case 'settings':
        return <Suspense fallback={null}>{settingsView}</Suspense>;
      case 'assist':
        return isTauri() ? (
          <ResidentAssistModal
            open
            variant="page"
            onClose={returnToMain}
            hotkeyLabel={dialogueHotkey}
          />
        ) : (
          mainWorkspace
        );
      default:
        return mainWorkspace;
    }
  };

  return (
    <div
      className={`h-[100dvh] md:h-full w-full flex flex-col overflow-x-auto overflow-y-hidden md:overflow-hidden bg-bg-canvas relative ${backgroundImageDataUrl ? 'has-background-image' : ''}`}
    >
      <div className={`min-w-[375px] md:min-w-0 w-full flex-1 min-h-0 flex flex-col relative`}>
        <BackgroundOverlay imageDataUrl={backgroundImageDataUrl} opacity={backgroundOpacity} />

        <ConnectionLostOverlay />

      {/* TitleBar stays at z-[200] so window controls remain reachable above dialogs */}
      <div className="relative z-[200] shrink-0">
        <TitleBar />
      </div>

      {/* Non-blocking top banners sit below blocking modals (FirstRunSetup / DialogFrame z-[150+]) */}
      <div className="relative z-20 shrink-0">
        <WebUIBetaBanner />
        {topBanner}
      </div>

      {/*
        Single persistent desktop hosts:
        - Toolbar keeps taskStartService, global hotkeys and preflight/permission modals alive across ALL pages.
        - ConnectionPanel keeps active-instance auto-reconnect alive even while ConnectPopover is closed.
      */}
      <Toolbar
        headless
        hideCollapseAll
        desktopHeaderMode
        showAddPanel={showAddTaskPanel}
        onToggleAddPanel={toggleAddTaskPanel}
        portalTarget={currentPage === 'main' ? toolbarSlotEl : null}
      />
      <ConnectionPanel
        headless
        forceExpanded
        panelId={null}
        portalTarget={connectionSlotEl}
      />

      <div className="relative z-10 flex-1 min-h-0 w-full overflow-hidden">
        <div className="h-full min-w-0 flex flex-col min-h-0">
          <div className="flex-1 min-h-0 flex relative overflow-hidden">
            <DesktopSidebar />
            <main ref={mainRef} className="flex-1 min-w-0 flex flex-col bg-bg-canvas overflow-hidden relative">
              {renderMainRoute()}
            </main>
          </div>

          <StatusBar />
        </div>
      </div>

      <ConnectPopover />

      {/* Global blocking modals sit above ConnectPopover and z-[145] portaled connection menus, below z-[150] DialogFrame. */}
      <div className="relative z-[148]">{globalModals}</div>

      {toaster}
      </div>
    </div>
  );
}
