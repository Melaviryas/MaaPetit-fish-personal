import { useEffect, useRef, useState } from 'react';
import { openUrl } from '@tauri-apps/plugin-opener';
import { toast } from 'sonner';
import { ChangelogModal } from '../ChangelogModal';
import { DialogFrame } from '@/components/ui/DialogFrame';
import { isTauri, openDirectory } from '@/utils/paths';
import { flushSaveConfigAsync, useAppStore } from '@/stores/appStore';
import {
  CURRENT_VERSION, PERSONAL_RELEASES, offer, request, snapshotPreferences,
  updateAvailable, usePersonalUpdate, type Installation, type Release,
} from '@/services/personalReleases';

const links = [
  ['下载个人版更新', PERSONAL_RELEASES],
  ['个人版 GitHub 项目', 'https://github.com/Melaviryas/MaaPetit-fish-personal'],
  ['原版 MaaPetit GitHub 项目', 'https://github.com/architect9331/MaaPetit'],
] as const;
const version = (v:string) => 'v' + v;
const link = (r:Release) => PERSONAL_RELEASES + '/tag/' + version(r.version);

function BrowserLink({url, label}:{url:string; label:string}) {
  return <a href={url} rel="noopener noreferrer" target="_blank" className="text-accent hover:underline"
    onClick={event => {
      if (isTauri()) {
        event.preventDefault();
        void openUrl(url).catch(() => toast.error('无法打开浏览器：' + url));
      }
    }}>{label}</a>;
}

function QuietOption() {
  const {prefs,put} = usePersonalUpdate();
  return <label className="flex items-center gap-2 text-sm">
    <input type="checkbox" checked={prefs.quiet} onChange={e => put({quiet:e.target.checked})} />
    不再弹出更新通知
  </label>;
}

/** Only mounted in the desktop main shell, after setup. No modal while a task/other dialog is open. */
export function PersonalUpdateHost({ready, running}:{ready:boolean; running:boolean}) {
  const {check, notice, closeNotice} = usePersonalUpdate();
  const [show, setShow] = useState(false);
  useEffect(() => { if (ready) void check(true); }, [check,ready]);
  useEffect(() => {
    setShow(false);
    if (!notice || !ready || running) return;
    const timer = window.setInterval(() => {
      if (document.querySelector('[data-mp-blocking-modal]')) return;
      window.clearInterval(timer);
      // A task or first-run dialog can delay delivery. Respect preferences as of *now*.
      const state = usePersonalUpdate.getState();
      const eligible = state.catalog ? offer(state.catalog, state.prefs) : null;
      if (eligible !== notice) {
        usePersonalUpdate.setState({notice:eligible});
        return;
      }
      setShow(true);
    }, 600);
    return () => window.clearInterval(timer);
  }, [notice,ready,running]);
  if (!notice || !show || !ready || running) return null;
  function dismiss() { closeNotice(true); }
  function go() {
    closeNotice(false);
    useAppStore.getState().setSettingsTargetSection('update');
    useAppStore.getState().setCurrentPage('settings');
  }
  return <DialogFrame open title="个人版有新版本" onClose={dismiss} closeLabel="关闭"
    footer={<>
      <button className="mp-btn mp-btn-sm" onClick={dismiss}>关闭</button>
      <button className="mp-btn mp-btn-sm mp-btn-primary" onClick={go}>前往更新</button>
    </>}>
    <div className="space-y-3 text-sm">
      <p>{version(CURRENT_VERSION)} → <strong>{version(notice.version)}</strong>（{notice.preview?'预发布版':'正式版'}）</p>
      <p>关闭后不再提醒此版本。前往更新只打开设置，不会开始下载。</p>
      <QuietOption />
      <p className="text-xs text-text-secondary">仍会检查更新，你可以在「设置 → 更新」中重新打开通知。</p>
    </div>
  </DialogFrame>;
}

function InstallDialog({release:r, close}:{release:Release; close:()=>void}) {
  const [step,setStep] = useState<1|2>(1);
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState('');
  const lock = useRef(false);
  const [armed, setArmed] = useState(false);
  useEffect(() => {
    if (step !== 2) return;
    const timer = window.setTimeout(() => setArmed(true), 900);
    return () => window.clearTimeout(timer);
  }, [step]);
  const cancel = () => {
    if (lock.current) return;
    if (step === 2) void request({op:'cancel'}).catch(() => {});
    close();
  };
  async function proceed() {
    if (lock.current || !r.token || !r.newer || (step === 2 && !armed)) return;
    lock.current = true;
    setBusy(true);
    setError('');
    try {
      if (useAppStore.getState().instances.some(i => i.isRunning)) throw Error('请先停止所有任务和测试。');
      if (step === 1) {
        await request({op:'confirm',token:r.token});
        setStep(2);
      } else {
        await flushSaveConfigAsync();
        const installed = await request<Installation>({op:'install',token:r.token,prefs:snapshotPreferences()});
        usePersonalUpdate.setState({installed,notice:null});
        close();
      }
    } catch (err) {
      setError(String(err) + ' 请取消后重新检查更新。');
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  return <DialogFrame open title={step === 1 ? '确认更新内容 · 1/2' : '确认下载并安装 · 2/2'}
    busy={busy} onClose={cancel} closeLabel="取消" closeOnBackdrop={false} width={580}
    footer={<>
      <button className="mp-btn mp-btn-sm" disabled={busy} onClick={cancel}>取消</button>
      <button key={step} className="mp-btn mp-btn-sm mp-btn-primary" disabled={busy || !!error || (step === 2 && !armed)}
        onClick={() => void proceed()}>
        {busy ? (step === 1 ? '确认中…' : '下载、校验并安装中…') : step === 1 ? '我已阅读，继续' : '确认下载并安装'}
      </button>
    </>}>
    <div className="space-y-3 text-sm leading-6">
      <p><strong>{version(CURRENT_VERSION)} → {version(r.version)}</strong> · {r.preview ? '预发布版，供测试' : '正式版'}</p>
      <BrowserLink url={link(r)} label="在 GitHub 查看本版更新日志" />
      {step === 1
        ? <pre className="max-h-60 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-bg-panel p-3 font-sans text-sm" dir="auto">
            {r.notes || '此版本未附说明，请查看发布页。'}</pre>
        : <>
          <p>Windows x64 · {Math.ceil((r.package?.size ?? 0)/1048576)} MiB。将核对 GitHub 摘要、SHA256SUMS 与包内清单。这不是签名验证。</p>
          <p>并排安装到新文件夹，不覆盖旧版，不自动启动：</p>
          <p className="break-all rounded-lg bg-bg-panel p-2 font-mono text-xs">{r.folder}</p>
          <p>复制基本设置、钓鱼方案与统计、做菜偏好、扩展状态和已保存的配比、已导出日志。定时计划转为关闭；凭据、外部通知授权、自动启动和浏览器缓存不迁移。</p>
          <p>请先停止所有任务。安装期间请勿关闭软件或改动资料。安装后须退出旧版，再从新目录打开 MaaPetit.exe。</p>
        </>}
      {error && <p role="alert" className="text-error">{error}</p>}
    </div>
  </DialogFrame>;
}

export function UpdateSection() {
  const {prefs,put,catalog,checking,check,error,migrationError,installed} = usePersonalUpdate();
  const [show,open] = useState(false);
  const [selected,select] = useState<Release|null>(null);
  const available = updateAvailable();
  return <section className="space-y-4 text-sm text-text-primary">
    <div className="flex items-center justify-between gap-3 flex-wrap">
      <h2 className="text-base font-bold">个人版更新</h2>
      <button className="mp-btn mp-btn-sm" disabled={!available || checking || !!selected}
        onClick={() => void check(false)}>{checking ? '检查中…' : '检查更新'}</button>
    </div>
    <p>当前版本 <strong>{version(CURRENT_VERSION)}</strong>。仅查询个人版 GitHub Releases，不从原版仓库更新。</p>
    {available ? <div className="mp-card space-y-3 p-4">
      <label className="flex items-center gap-2"><input type="checkbox" checked={prefs.check}
        onChange={e=>put({check:e.target.checked})}/>启动时检查个人版更新</label>
      <label className="flex items-center gap-3">提醒范围
        <select className="rounded-lg border border-border bg-bg-panel px-2 py-1.5" value={prefs.preview?'preview':'stable'}
          onChange={e=>put({preview:e.target.value==='preview'})}>
          <option value="stable">正式版（默认）</option>
          <option value="preview">正式版和预发布版</option>
        </select>
      </label>
      <QuietOption />
      <p className="text-xs text-text-secondary">只关闭弹窗，不影响检查。两个渠道均可手动查看，仅允许安装更新的版本。</p>
    </div> : <p>请在 Windows x64 个人版桌面主窗口中检查和安装更新。</p>}
    {migrationError && <p role="alert" className="text-error break-words">{migrationError}</p>}
    {error && <p role="alert" className="text-error break-words">{error}</p>}
    {(['stable','preview'] as const).map(key => {
      const release = catalog?.[key];
      const present = installed?.version === release?.version && !!installed;
      return <div key={key} className="mp-card flex flex-wrap items-center justify-between gap-3 p-4">
        <div><strong>{key === 'stable' ? '最新正式版' : '最新预发布版'}</strong>
          {release ? '　' + version(release.version) : ''}
          <p className="mt-1 text-xs text-text-secondary">
            {!catalog ? checking ? '检查中…' : '尚未取得发布记录' : !release?.newer ? '无新版本更新' :
              present ? '已经并排安装' : release.token ? '有新版本' : '此版附件或校验信息不完整，无法安装'}
          </p>
        </div>
        {release?.newer && <div className="flex items-center gap-3">
          <BrowserLink url={link(release)} label="更新日志" />
          {release.token && !present && <button className="mp-btn mp-btn-sm mp-btn-primary"
            disabled={!available || checking || !!selected} onClick={()=>select(release)}>安装此版本</button>}
        </div>}
      </div>;
    })}
    {installed && <div role="status" className="mp-card space-y-2 break-all p-4">
      <strong>{version(installed.version)} 已安装，已复制 {installed.copied} 个资料文件。</strong>
      <p>{installed.folder}</p>
      <p>先退出当前旧版，再启动新文件夹的 MaaPetit.exe。如需回退，请打开原目录。两个版本的数据不会继续同步。</p>
      <button className="mp-btn mp-btn-sm" onClick={()=>void openDirectory(installed.folder).catch(()=>toast.error('无法打开新目录'))}>打开新目录</button>
    </div>}
    <div className="flex flex-wrap gap-3">{links.map(([label,url])=><BrowserLink key={url} label={label} url={url}/>)}</div>
    <p className="text-xs text-text-secondary">历史版本请自行前往 GitHub 下载。首次使用本版更新器需手动解压安装。</p>
    <button data-testid="open-changelog-from-update" className="mp-btn mp-btn-sm" onClick={()=>open(true)}>查看个人版更新日志</button>
    {show && <ChangelogModal onClose={()=>open(false)}/>}
    {selected && <InstallDialog release={selected} close={()=>select(null)} />}
  </section>;
}
