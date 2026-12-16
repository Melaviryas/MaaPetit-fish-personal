import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useRef,
  useState,
  type ReactNode,
  type RefObject,
} from 'react';
import { useAppStore } from '@/stores/appStore';
import type { PageView } from '@/stores/types';

export interface ShellContextValue {
  /** Per-instance transient focused task id for the desktop right detail pane. */
  selectedTaskByInstance: Record<string, string | null>;
  getSelectedTaskId: (instanceId: string | undefined) => string | null;
  setSelectedTaskId: (instanceId: string, taskId: string | null) => void;

  /** Collapsible bottom logs drawer on the desktop main workspace. */
  logsOpen: boolean;
  setLogsOpen: (open: boolean) => void;
  toggleLogs: () => void;

  /** Desktop connection popover visibility (lifecycle stays mounted persistently). */
  connectPopoverOpen: boolean;
  setConnectPopoverOpen: (open: boolean) => void;
  toggleConnectPopover: (anchor?: HTMLElement | null) => void;
  connectAnchorRef: RefObject<HTMLButtonElement | null>;
  activeConnectAnchorEl: HTMLElement | null;

  /** Narrow desktop temporary expanded sidebar overlay. */
  sidebarExpandedOverlay: boolean;
  setSidebarExpandedOverlay: (open: boolean) => void;

  /** Desktop navigation rail collapsed state (shared by sidebar and status bar). */
  sidebarCollapsed: boolean;
  toggleSidebarCollapsed: () => void;

  /** Mobile (<768px) slide-out navigation drawer state. */
  mobileDrawerOpen: boolean;
  setMobileDrawerOpen: (open: boolean) => void;
  toggleMobileDrawer: () => void;

  /** Add-task panel open state shared between Toolbar host and main workspace. */
  showAddTaskPanel: boolean;
  setShowAddTaskPanel: (open: boolean) => void;
  toggleAddTaskPanel: () => void;

  navigateRootPage: (page: PageView) => void;
  toolbarSlotEl: HTMLDivElement | null;
  setToolbarSlotEl: (el: HTMLDivElement | null) => void;
  connectionSlotEl: HTMLDivElement | null;
  setConnectionSlotEl: (el: HTMLDivElement | null) => void;
}

const ShellContext = createContext<ShellContextValue | null>(null);

export interface ShellProviderProps {
  showAddTaskPanel: boolean;
  setShowAddTaskPanel: (open: boolean) => void;
  children: ReactNode;
}

export function ShellProvider({
  showAddTaskPanel,
  setShowAddTaskPanel,
  children,
}: ShellProviderProps) {
  const setCurrentPage = useAppStore((s) => s.setCurrentPage);

  const [selectedTaskByInstance, setSelectedTaskByInstance] = useState<
    Record<string, string | null>
  >({});
  const [logsOpen, setLogsOpen] = useState(false);
  const [connectPopoverOpen, setConnectPopoverOpen] = useState(false);
  const [activeConnectAnchorEl, setActiveConnectAnchorEl] = useState<HTMLElement | null>(null);
  const [sidebarExpandedOverlay, setSidebarExpandedOverlay] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);

  const connectPopoverOpenRef = useRef(connectPopoverOpen);
  connectPopoverOpenRef.current = connectPopoverOpen;

  const [toolbarSlotEl, setToolbarSlotEl] = useState<HTMLDivElement | null>(null);
  const [connectionSlotEl, setConnectionSlotEl] = useState<HTMLDivElement | null>(null);
  const connectAnchorRef = useRef<HTMLButtonElement | null>(null);

  const getSelectedTaskId = useCallback(
    (instanceId: string | undefined) => {
      if (!instanceId) return null;
      return selectedTaskByInstance[instanceId] ?? null;
    },
    [selectedTaskByInstance],
  );

  const setSelectedTaskId = useCallback((instanceId: string, taskId: string | null) => {
    setSelectedTaskByInstance((prev) =>
      prev[instanceId] === taskId ? prev : { ...prev, [instanceId]: taskId },
    );
  }, []);

  const toggleLogs = useCallback(() => setLogsOpen((prev) => !prev), []);
  const toggleSidebarCollapsed = useCallback(() => setSidebarCollapsed((prev) => !prev), []);
  const toggleMobileDrawer = useCallback(() => setMobileDrawerOpen((prev) => !prev), []);
  const toggleConnectPopover = useCallback((anchor?: HTMLElement | null) => {
    const next = !connectPopoverOpenRef.current;
    connectPopoverOpenRef.current = next;
    setConnectPopoverOpen(next);
    if (next && anchor) {
      setActiveConnectAnchorEl(anchor);
    } else if (next) {
      setActiveConnectAnchorEl(null);
    }
  }, []);
  const toggleAddTaskPanel = useCallback(
    () => setShowAddTaskPanel(!showAddTaskPanel),
    [showAddTaskPanel, setShowAddTaskPanel],
  );

  const navigateRootPage = useCallback(
    (page: PageView) => { setMobileDrawerOpen(false); setCurrentPage(page); },
    [setCurrentPage],
  );

  const value = useMemo<ShellContextValue>(
    () => ({
      selectedTaskByInstance,
      getSelectedTaskId,
      setSelectedTaskId,
      logsOpen,
      setLogsOpen,
      toggleLogs,
      connectPopoverOpen,
      setConnectPopoverOpen,
      toggleConnectPopover,
      connectAnchorRef,
      activeConnectAnchorEl,
      sidebarExpandedOverlay,
      setSidebarExpandedOverlay,
      sidebarCollapsed,
      toggleSidebarCollapsed,
      mobileDrawerOpen,
      setMobileDrawerOpen,
      toggleMobileDrawer,
      showAddTaskPanel,
      setShowAddTaskPanel,
      toggleAddTaskPanel,
      navigateRootPage,
      toolbarSlotEl,
      setToolbarSlotEl,
      connectionSlotEl,
      setConnectionSlotEl,
    }),
    [
      selectedTaskByInstance,
      getSelectedTaskId,
      setSelectedTaskId,
      logsOpen,
      toggleLogs,
      connectPopoverOpen,
      toggleConnectPopover,
      activeConnectAnchorEl,
      sidebarExpandedOverlay,
      sidebarCollapsed,
      toggleSidebarCollapsed,
      mobileDrawerOpen,
      toggleMobileDrawer,
      showAddTaskPanel,
      setShowAddTaskPanel,
      toggleAddTaskPanel,
      navigateRootPage,
      toolbarSlotEl,
      connectionSlotEl,
    ],
  );

  return <ShellContext.Provider value={value}>{children}</ShellContext.Provider>;
}

export function useShell(): ShellContextValue {
  const ctx = useContext(ShellContext);
  if (!ctx) {
    throw new Error('useShell must be used inside ShellProvider');
  }
  return ctx;
}

export function useOptionalShell(): ShellContextValue | null {
  return useContext(ShellContext);
}
