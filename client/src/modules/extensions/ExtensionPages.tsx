import { useEffect, useRef, useState } from 'react';
import { FileArchive, FolderPlus, Puzzle, RefreshCcw, Sprout, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { DialogFrame } from '@/components/ui/DialogFrame';
import { MobileNavTrigger } from '@/components/shell/MobileNavTrigger';
import { useAppStore } from '@/stores/appStore';
import { useExplorationStore } from '@/services/explorationService';
import { CURRENT_VERSION } from '@/services/personalReleases';
import { cancelReview, desktop, loadExtensions, previewFile, selectExtension, useExtensions,
  type Entry, type Preview } from './client';
import { emptyBlend, evaluate, materials } from './fertilizer';

const btn = 'mp-btn mp-btn-sm';
const primary = btn + ' mp-btn-primary';
const danger = btn + ' mp-btn-danger';
const blocked = '请先停止钓鱼、做菜、常驻辅助和测试，并等待更新完成。';
const field = 'rounded-lg border border-border bg-bg-panel px-2 py-1 text-center';
const qualities = ['普通', '良', '特优', '特等'];

function useRunning() {
  const task = useAppStore(s => s.instances.some(i => i.isRunning));
  const assist = useExplorationStore(s => s.enabled);
  return task || assist;
}

type Decision =
  | { kind:'preview'; preview:Preview }
  | { kind:'uninstall' | 'erase'; entry:Entry; revision:string };

export function ExtensionManager() {
  const { items, revision, error, busy, submit } = useExtensions();
  const running = useRunning();
  const navigate = useAppStore(s => s.setCurrentPage);
  const file = useRef<HTMLInputElement>(null);
  const [reading, setReading] = useState(false);
  const [decision, setDecision] = useState<Decision | null>(null);
  const [erase, setErase] = useState(false);
  const [notice, setNotice] = useState('');
  const [canErase, setCanErase] = useState(false);
  const keepData = useRef<HTMLButtonElement>(null);
  const locked = busy || reading;

  // The second dialog must not accept a double-click or key repeat from "Uninstall".
  useEffect(() => {
    if (decision?.kind !== 'erase') {
      setCanErase(false);
      return;
    }
    keepData.current?.focus();
    const timer = window.setTimeout(() => setCanErase(true), 900);
    return () => window.clearTimeout(timer);
  }, [decision]);

  if (!desktop()) return null;

  async function read(file:File) {
    setReading(true);
    setNotice('');
    try {
      setDecision({ kind:'preview', preview: await previewFile(file) });
    } catch (err) { setNotice(String(err)); }
    finally { setReading(false); }
  }

  function close() {
    if (locked) return;
    if (decision?.kind === 'erase') toast.success('已卸载，配比数据已保留');
    setDecision(null);
    setErase(false);
    void cancelReview().catch(() => { /* confirmation is also one-time and expires */ });
  }

  async function approve() {
    if (!decision || locked || running || (decision.kind === 'erase' && !canErase)) return;
    try {
      if (decision.kind === 'preview') {
        if (decision.preview.reason) return;
        await submit({type:'install', token:decision.preview.token});
        toast.success(decision.preview.enabled ? '已添加左侧入口，未启动任务' : '已更新，保留停用状态');
      } else {
        const {entry, revision} = decision;
        const id = entry.manifest.id;
        if (decision.kind === 'uninstall') {
          const result = await submit({type:'uninstall', id, revision, erase});
          if (erase && entry.data) {
            setDecision({kind:'erase', entry, revision:result.revision});
            return;
          }
          toast.success(entry.data ? '已卸载，配比数据已保留' : '已卸载扩展');
        } else {
          await submit({type:'erase', id, revision});
          toast.success('已清除此扩展的配比数据');
        }
      }
    } catch {
      // Storage returned a detailed error. Stale or unsuccessful approvals are never retried.
      if (decision.kind === 'erase') setNotice('扩展已卸载，未能清除数据。');
    }
    setDecision(null);
    setErase(false);
  }

  const preview = decision?.kind === 'preview' ? decision.preview : null;
  const removal = decision && decision.kind !== 'preview' ? decision.entry : null;
  const deleting = decision?.kind === 'erase';
  const verb = preview?.kind === 'upgrade' ? '更新' : preview?.kind === 'restore' ? '重新安装' : '安装';
  const title = preview ? verb+'扩展' : deleting ? '确认清除扩展数据？' : '卸载扩展？';

  return <main className="flex-1 min-w-0 overflow-y-auto p-5 space-y-5 text-sm">
    <header className="flex items-center flex-wrap gap-3">
      <MobileNavTrigger/>
      <span className="rounded-full bg-accent/10 p-3 text-accent"><Puzzle size={20}/></span>
      <div className="flex-1 min-w-44"><h2 className="text-lg font-semibold">扩展功能</h2>
        <p className="text-text-secondary">仅在本机加载，启用后显示在左侧菜单。</p></div>
      <button className={btn} disabled={locked} onClick={() => {setNotice(''); loadExtensions();}}>
        <RefreshCcw size={15}/>刷新</button>
      <input ref={file} hidden type="file" accept=".zip" aria-label="扩展 ZIP"
        onChange={e => {
          const chosen = e.target.files?.[0];
          e.target.value = '';
          if (chosen && !locked) void read(chosen);
        }}/>
      <button className={primary} disabled={locked || !revision || running} onClick={() => file.current?.click()}>
        <FolderPlus size={16}/>导入扩展 ZIP</button>
    </header>
    {running && <p role="status">{blocked}</p>}
    {(error || notice) && <p role="alert" className="rounded-xl border border-border p-3 text-red-500">
      {notice} {error}</p>}
    <section className="mp-card p-4 flex flex-wrap gap-3 items-start">
      <FileArchive size={20} className="text-accent"/>
      <div className="space-y-1 min-w-0 flex-1">
        <h3 className="font-medium">试用「肥料配比」</h3>
        <p>点击导入，选择便携目录内的 <code className="select-text">resource\extensions\npk.zip</code>。</p>
        <p className="text-text-secondary text-xs leading-5">只接受声明式 ZIP（≤ 16 KB）。仅调用内置离线计算，不加载脚本、联网或操作游戏。更新扩展时导入同 ID 的更高版本。</p>
      </div>
    </section>
    <section className="space-y-3">
      <h3 className="font-semibold">已安装 · {items.length}</h3>
      {!items.length && !error && <p className="text-text-muted">{locked ? '正在读取扩展…' : '尚未添加扩展。'}</p>}
      {items.map(({manifest:m, ...entry}) =>
        <article className="mp-card p-4 flex items-center gap-3 flex-wrap" key={m.id}>
          <Sprout size={19} className={entry.enabled ? 'text-accent' : 'text-text-muted'}/>
          <div className="min-w-48 flex-1 break-words">
            <p><b>{m.name}</b> · v{m.version} · {entry.enabled ? '已启用' : '已停用'}</p>
            <span className="text-xs text-text-secondary">{m.id} · {m.source}</span>
            {entry.reason && <p className="text-amber-600">{entry.reason}</p>}
          </div>
          {entry.enabled && <button className={btn} onClick={() => {
            if (selectExtension(m.id)) navigate('extensionTool');
          }}>打开</button>}
          <button className={btn} disabled={locked || running || !!entry.reason} onClick={() =>
            void submit({type:'enable', id:m.id, enabled:!entry.enabled, revision}).catch(() => {})}>
            {entry.enabled ? '停用' : '启用'}</button>
          <button className={btn} disabled={locked || running}
            onClick={() => {
              setErase(false);
              setNotice('');
              setDecision({kind:'uninstall', entry:{...entry, manifest:m}, revision});
            }}><Trash2 size={14}/>卸载</button>
        </article>)}
    </section>

    <DialogFrame key={decision?.kind} open={!!decision} onClose={close} busy={locked} title={title}
      closeLabel={deleting ? '关闭并保留数据' : '取消'} footer={deleting ? <>
        <button className={danger+' mr-auto'} disabled={locked || running || !canErase}
          onClick={() => void approve()}>永久删除数据</button>
        <button ref={keepData} className={primary} disabled={locked} onClick={close}>保留数据</button>
      </> : <>
        <button className={btn} disabled={locked} onClick={close}>取消</button>
        <button className={preview ? primary : danger} onClick={() => void approve()}
          disabled={locked || running || !!preview?.reason}>
          {preview ? '确认'+verb : '确认卸载'}</button>
      </>}>
      <div className="text-sm leading-6 space-y-3 break-words">
        {preview && <>
          <p><b>{preview.manifest.name}</b> · {preview.manifest.id}<br/>
            版本：{preview.previous && 'v'+preview.previous+' → '}v{preview.manifest.version}<br/>
            来源（包内声明，未经认证）：{preview.manifest.source}<br/>
            适用个人版：v{preview.manifest.minHost} 至 v{preview.manifest.maxHost}（当前 v{CURRENT_VERSION}）</p>
          <p>左侧入口：{preview.manifest.name} · {preview.enabled ? '安装后启用' : '保持停用'}<br/>
            权限：仅使用本地肥料计算器，读写本 ID 的种植等级和投料数量。</p>
          <p className="text-text-secondary">不运行任务，不覆盖程序或统计。{preview.restoreData && '将恢复该扩展已保存的配比。'}</p>
          {preview.reason && <p role="alert" className="text-red-500">{preview.reason}</p>}
        </>}
        {removal && <>
          <p><b>{removal.manifest.name}</b> · {removal.manifest.id}</p>
          {deleting ? <>
            <p>已卸载。仅清除此扩展保存的种植等级（{removal.data?.level} 级）和 10 类材料的 40 格投料数量。此操作不可撤销。</p>
            <p>保留卸载记录、其他扩展数据和全部钓鱼统计。关闭本窗口或取消均保留配比。</p>
          </> : <>
            <p>移除扩展及其左侧入口，重启后不会自动装回。默认保留本地数据，重新安装可恢复。</p>
            {removal.data && <label className="flex gap-2 items-center">
              <input type="checkbox" checked={erase} onChange={e => setErase(e.target.checked)}/>
              同时删除扩展数据（卸载后再次确认）</label>}
          </>}
        </>}
        {running && <p role="status">{blocked}</p>}
      </div>
    </DialogFrame>
  </main>;
}

export function ExtensionTool() {
  const {items, selected} = useExtensions();
  const entry = items.find(i => i.manifest.id === selected && i.enabled && !i.reason);
  if (!desktop() || !entry || entry.manifest.action !== 'npk-v1') return <ExtensionManager/>;
  return <Fertilizer key={entry.manifest.id} entry={entry}/>;
}

function Fertilizer({entry}:{entry:Entry}) {
  const {submit, revision, busy, error} = useExtensions();
  const running = useRunning();
  const navigate = useAppStore(s => s.setCurrentPage);
  const [blend, setBlend] = useState(() => entry.data ?? emptyBlend());
  const result = evaluate(blend);
  const dirty = !entry.data || entry.data.level !== blend.level ||
    entry.data.counts.some((n,i) => n !== blend.counts[i]);
  const names = ['硕果累累肥', '精品提质肥', '速生促根肥'];
  return <main className="flex-1 min-w-0 overflow-y-auto p-5 space-y-4 text-sm">
    <header className="flex items-center gap-3 flex-wrap">
      <MobileNavTrigger/>
      <span className="rounded-full bg-accent/10 p-3 text-accent"><Sprout size={20}/></span>
      <div className="flex-1"><h2 className="font-semibold text-lg">{entry.manifest.name}</h2>
        <p className="text-text-secondary text-xs">原版 beta.8 肥料桶配比估算，结果仅供参考。</p></div>
      <button className={btn} onClick={() => navigate('extensions')}>扩展管理</button>
    </header>
    <div className="mp-card p-4 space-y-3">
      <div className="flex items-center gap-3 flex-wrap">
        <label>种植等级 <select className={field} value={blend.level}
          onChange={e => setBlend({...blend,level:Number(e.target.value)})}>
          {Array.from({length:12},(_,i) => <option key={i} value={i+1}>{i+1}</option>)}
        </select></label>
        <span className="flex-1 tabular-nums">已投 {result.total} / 50</span>
        <button className={btn} onClick={() => setBlend(emptyBlend())}>重置输入</button>
        <button className={primary} disabled={busy || running || !dirty} onClick={() =>
          void submit({type:'save', id:entry.manifest.id, revision, data:blend})
            .then(() => toast.success('已保存此扩展的配比')).catch(() => {})}>保存配比</button>
      </div>
      {running && <p>{blocked}</p>}
      {error && <p role="alert" className="text-red-500">{error}</p>}
      <p className="text-xs text-text-secondary">{dirty ? '离开此页前请保存配比，未保存的输入将丢失。' : '已保存，下次打开自动恢复。'}</p>
      <div className="rounded-lg bg-accent/5 p-3 space-y-1 tabular-nums" role="status">
        <p>氮 {result.nitrogen} · 磷 {result.phosphorus} · 钾 {result.potassium} · 数量分 {result.score}</p>
        {result.total > 0 ? <>
          <p className="font-semibold">预计 {result.bags} 袋 · 发酵 {result.minutes} 分钟</p>
          <p>{names.map((name,i) => name+' '+(result.probabilities[i]*100).toFixed(1)+'%').join(' ｜ ')}</p>
        </> : <p>在下方填写各品质的数量，查看预计产量和概率。</p>}
      </div>
    </div>
    <div className="mp-card p-3 overflow-x-auto"><table className="w-full text-center">
      <thead><tr><th className="text-left">材料</th>{qualities.map(q => <th key={q}>{q}</th>)}</tr></thead>
      <tbody>{materials.map(([name], row) => <tr key={name} className="border-t border-border">
        <th scope="row" className="py-2 font-normal text-left">{name}</th>
        {qualities.map((q,col) => {
          const i = row * 4 + col;
          const n = blend.counts[i];
          const max = 50 - result.total + n;
          return <td className="py-1" key={q}>
            <input type="number" className={field+' w-16'} min={0} max={max} aria-label={name+' '+q}
              value={n || ''} placeholder="0" onChange={e => {
                const value = Number(e.target.value);
                if (!Number.isInteger(value) || value < 0 || value > max) return;
                const counts = blend.counts.slice();
                counts[i] = value;
                setBlend({...blend,counts});
              }}/>
          </td>;
        })}
      </tr>)}</tbody>
    </table></div>
  </main>;
}
