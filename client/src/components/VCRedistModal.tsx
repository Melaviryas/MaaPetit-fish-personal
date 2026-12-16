import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { invoke } from '@tauri-apps/api/core';
import { openUrl } from '@tauri-apps/plugin-opener';
import { loggers } from '@/utils/logger';

const prerequisites = 'https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist';

export function VCRedistModal({ show, onClose }: { show: boolean; onClose: () => void }) {
  const { t } = useTranslation();
  const [retrying, setRetrying] = useState(false);
  const [failed, setFailed] = useState(false);
  if (!show) return null;

  async function retry() {
    setRetrying(true);
    setFailed(false);
    try {
      await invoke('retry_load_maa_library');
      onClose();
    } catch (error) {
      loggers.app.warn('MaaFramework reload failed:', error);
      setFailed(true);
    } finally {
      setRetrying(false);
    }
  }

  return (
    <div data-mp-blocking-modal="true" className="fixed inset-x-0 bottom-0 top-[var(--mp-titlebar-height,0px)] z-50 flex items-center justify-center bg-bg-panel p-6">
      <div className="max-w-[480px] space-y-4">
        <h1 className="text-2xl font-semibold text-text-primary">{t('vcredist.title')}</h1>
        <p className="text-sm text-text-secondary">{t('vcredist.description')}</p>
        {failed && <p role="alert" className="text-error">{t('vcredist.stillFailed')}</p>}
        <div className="flex flex-wrap gap-2">
          <a className="mp-btn" href={prerequisites} target="_blank" rel="noopener noreferrer" onClick={event => {
            event.preventDefault();
            void openUrl(prerequisites).catch(error => loggers.app.warn('Could not open Microsoft documentation:', error));
          }}>{t('vcredist.manualDownload')}</a>
          <button type="button" className="mp-btn" disabled={retrying} onClick={() => void retry()}>{t('vcredist.retryLabel', '安装后重新检测')}</button>
          <button type="button" className="mp-btn" disabled={retrying} onClick={onClose}>{t('common.close')}</button>
        </div>
      </div>
    </div>
  );
}
