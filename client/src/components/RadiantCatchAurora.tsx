import { usePersonalNotices } from '@/services/personalNotice';
import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';

import { subscribeRadiantCatch } from '@/services/radiantCatchEventService';

const AURORA_DURATION_MS = 8_400;

export function RadiantCatchAurora() {
  const { local } = usePersonalNotices();
  const [pulseKey, setPulseKey] = useState<number | null>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (!local) { setPulseKey(null); return; }
    const unsubscribe = subscribeRadiantCatch(() => {
      if (document.visibilityState !== 'visible') return;
      setPulseKey((current) => (current ?? 0) + 1);
      if (timerRef.current) clearTimeout(timerRef.current);
      timerRef.current = setTimeout(() => {
        setPulseKey(null);
        timerRef.current = null;
      }, AURORA_DURATION_MS);
    });

    return () => {
      unsubscribe();
      if (timerRef.current) clearTimeout(timerRef.current);
    };
  }, [local]);

  if (!local || pulseKey === null) return null;

  return createPortal(
    <div
      key={pulseKey}
      className="radiant-catch-aurora-layer"
      data-testid="radiant-catch-aurora"
      aria-hidden="true"
    />,
    document.body,
  );
}
