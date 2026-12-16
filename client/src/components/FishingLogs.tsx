import {useEffect, useRef, useState} from 'react';
import {toast} from 'sonner';
import {strToU8, zipSync} from 'fflate';
import {useAppStore} from '@/stores/appStore';
import {save} from '@/utils/fishPersonal';
import {MobileNavTrigger} from './shell/MobileNavTrigger';
import {isTauri,getDataPath,joinPath,openDirectory} from '@/utils/paths';
import {SwitchTrack} from './ui/SwitchTrack';
import {basicLine,clearStream, imagePath, settings, useRuns, type Run, type Stream} from '@/services/fishingRun';

const preferences=[
  ['log','记录运行日志'],['detail','记录详细信息'],['saveLog','自动保存运行日志'],['debug','记录调试日志'],
  ['saveDebug','自动保存调试日志'],['frames','记录逐帧明细'],['images','所有方案保存最终画面及失败前帧（遮挡 UID）'],['annotate','截图叠加检测结果与轮次信息']
];
export function LogPreferences({stream}:{stream?:Stream}){
  const [prefs,setPrefs]=useState(settings);
  return <div className="mp-card p-4">
    <h3 className="font-semibold">记录设置</h3>
    <div className="grid grid-cols-2 gap-3 mt-3">
      {preferences.filter(([key])=>!stream||(stream==="log")===["log","detail","saveLog"].includes(key)).map(([key,label])=>{
        const on=Boolean(prefs[key]??(key!=='frames'));
        return <button key={key} className="flex items-center gap-2 text-xs" role="switch" aria-checked={on}
          onClick={()=>{
            const next={...prefs,[key]:!on};
            save('diagnostics',next);
            setPrefs(next);
          }}><SwitchTrack checked={on}/>{label}</button>
      })}
    </div>
    <p className="text-xs text-text-muted mt-3">自动保存最近两次任务。识别明细和截图设置于下次启动任务时生效。</p>
  </div>
}

export function fileStamp(date:Date){
  return [date.getFullYear(),date.getMonth()+1,date.getDate(),'_',date.getHours(),date.getMinutes(),date.getSeconds()]
    .map(x=>typeof x==='string'?x:String(x).padStart(2,'0')).join('');
}
export const logFilename=(stream:Stream,stamp:string)=>stream+'_'+stamp+'.txt';
const encodeLog=(rows:string[])=>strToU8('\uFEFF'+rows.join('\r\n'));
export async function diagnosticZip(source:Run,stamp=fileStamp(new Date())){
  // Snapshot one selection before the first asynchronous read. A different
  // task may start or the user may switch tabs while the dialog is open.
  const run={...source,images:source.images.filter(name=>name.startsWith(source.session+'-')&&/^[a-f0-9]{32}-[0-3]\.jpg$/.test(name))};
  const included:string[]=[];
  const files:Record<string,Uint8Array>={
    [logFilename('log',stamp)]:encodeLog(run.log),
    [logFilename('debug',stamp)]:encodeLog(run.debug),
    'config.json':strToU8(JSON.stringify(run.settings,null,2)),
    'environment.json':strToU8(JSON.stringify({
      version:useAppStore.getState().projectInterface?.version??'0.5.4',session:run.session,scheme:run.name,start:new Date(run.start),end:run.end?new Date(run.end):null,
      platform:navigator.platform,display:[screen.width,screen.height],scale:devicePixelRatio
    },null,2))
  };
  if(run.images.length){
    const {readFile}=await import('@tauri-apps/plugin-fs');
    for(const name of run.images){
      try{files['screenshots/'+name]=await readFile(await imagePath(name));included.push(name)}
      catch{toast.warning('有截图无法读取，已保留其余诊断信息')}
    }
  }
  files['run.json']=strToU8(JSON.stringify({
    session:run.session,test:run.settings.test_mode||null,scheme:run.name,start:new Date(run.start),
    outcome:run.outcome||(run.end?'未收到本轮结束信息':'运行中快照'),
    reason:run.finish||'暂无结束信息',images:included,missing:run.images.filter(i=>!included.includes(i)),
    final:run.final&&included.includes(run.final)?run.final:'本轮最终图未取得或不可用'
  },null,2));
  return zipSync(files,{level:3});
}
async function download(filename:string,bytes:Uint8Array){
  if(isTauri()){
    const {save}=await import('@tauri-apps/plugin-dialog');
    const {mkdir}=await import('@tauri-apps/plugin-fs');
    const dir=joinPath(await getDataPath(),'logs');
    let destination=filename;
    try{await mkdir(dir,{recursive:true});destination=joinPath(dir,filename)}catch{toast.warning('无法创建 logs 文件夹，请另选目录')}
    const path=await save({defaultPath:destination,filters:[{name:'钓鱼记录',extensions:[filename.split('.').pop()!]}]});
    if(!path)return;
    const {writeFile}=await import('@tauri-apps/plugin-fs');
    await writeFile(path,bytes);
  }else{
    const link=document.createElement('a');
    link.href=URL.createObjectURL(new Blob([new Uint8Array(bytes)]));
    link.download=filename;
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),3000);
  }
  toast.success('已导出 '+filename);
}
const btn='mp-btn mp-btn-sm shrink-0 disabled:opacity-40';
export function Lines({rows,follow,visible=true}:{rows:string[],follow:boolean,visible?:boolean}){
  const output=useRef<HTMLDivElement>(null);
  useEffect(()=>{if(visible&&follow&&output.current)output.current.scrollTop=output.current.scrollHeight},[visible,follow,rows.length,rows[rows.length-1]]);
  return <div ref={output} className="h-full overflow-auto px-4 pb-2 font-mono text-xs whitespace-pre-wrap break-all select-text">
    {rows.map((line,i)=><div key={i} className={'border-b border-border py-1.5 '+(/失败|超时|错误/.test(line)?'text-red-500':/成功|完成/.test(line)?'text-emerald-600':'text-text-secondary')}>{line}</div>)}
    {!rows.length&&<div className="py-4 text-text-muted">暂无记录</div>}
  </div>
}
// Only a console cursor. A clear never mutates the run or persisted history.
let cursor:{key:string;count:number;last?:string}={key:'',count:0};
export function FishingLogs({open,toggle}:{open:boolean,toggle:()=>void}){
  const run=useRuns(s=>s.runs[0]);
  const fallback=useAppStore(s=>s.instanceLogs[s.activeInstanceId||'']);
  const [expanded,expand]=useState(false);
  const [,refresh]=useState(0);
  const key=String(run?.start??'idle');
  const all=run?.log??fallback?.map(l=>new Date(l.timestamp).toLocaleTimeString()+'  '+l.message)??[];
  const start=cursor.key===key && all[cursor.count-1]===cursor.last?cursor.count:0;
  const rows=all.slice(start).filter(basicLine).slice(-400);
  return <section className="shrink-0 border-t border-border bg-bg-panel text-xs">
    <div className="flex items-center gap-2 px-4 py-1"><b className="mr-auto">运行日志 · {rows.length}</b>
      {open&&<><button className={btn} title="只清空此处显示" disabled={!rows.length} onClick={()=>{cursor={key,count:all.length,last:all[all.length-1]};refresh(n=>n+1)}}>清空</button>
      <button className={btn} onClick={()=>expand(!expanded)}>{expanded?'还原':'展开'}</button></>}
      <button className={btn} onClick={toggle}>{open?'折叠':'打开'}</button>
    </div>
    {open&&<div style={{height:expanded?'46vh':'min(175px,23vh)'}}><Lines rows={rows} follow/></div>}
  </section>
}
type LogView=Stream|'both';
const viewKey='fishPersonal.logView';
function readView(fallback:LogView):LogView{
  try{
    const saved=localStorage.getItem(viewKey);
    return saved==='log'||saved==='debug'||saved==='both'?saved:fallback;
  }catch{return fallback}
}

function LogPane({stream,run,index,visible,view,setView}:{stream:Stream,run?:Run,index:number,visible:boolean,view:LogView,setView:(view:LogView)=>void}){
  const [follow,setFollow]=useState(true);
  const rows=run?.[stream]??[];
  const title=stream==='log'?'运行日志':'调试日志';
  async function perform(kind:'copy'|'export'){
    try{
      if(kind==='copy'){
        await navigator.clipboard.writeText(rows.join('\r\n'));
        toast.success('已复制 '+title);
      }else{
        await download(logFilename(stream,fileStamp(new Date())),encodeLog(rows));
      }
    }catch(e){toast.error('操作失败 '+String(e))}
  }
  return <section hidden={!visible} aria-label={title} className="mp-card min-h-0 min-w-0 overflow-hidden">
    <div className="h-full flex flex-col min-h-0">
      <div className="flex flex-wrap items-center gap-2 p-2">
        <b className="mr-auto">{title}</b>
        <button className={btn} aria-label={view==='both'?'最大化'+title:undefined} onClick={()=>setView(view==='both'?stream:'both')}>{view==='both'?'最大化 ⤢':'恢复并排'}</button>
        <label className="flex gap-1 items-center text-xs"><input type="checkbox" checked={follow} onChange={()=>setFollow(!follow)}/>自动滚动</label>
        <button className={btn} disabled={!rows.length} onClick={()=>void perform('copy')}>复制</button>
        <button className={btn} disabled={!rows.length} onClick={()=>{if(confirm('清空所选轮次的'+title+'？渔获统计将保留。'))clearStream(index,stream)}}>清空</button>
        <button className={btn} disabled={!rows.length} onClick={()=>void perform('export')}>导出 TXT</button>
      </div>
      <div className="flex-1 min-h-0"><Lines rows={rows.slice(-1500)} follow={follow} visible={visible}/></div>
      <small className="text-text-muted px-3 py-1">共 {rows.length} 条{rows.length>1500?' · 仅展示最近 1500 条，导出包含全部记录':''}</small>
    </div>
  </section>
}

let requestedSession='';
export function selectLogSession(session:string){requestedSession=session}
export function DiagnosticActions({run}:{run?:Run}){
  async function exportDiagnostic(){
    if(!run)return;
    const stamp=fileStamp(new Date());
    try{await download('diagnostic_'+stamp+'.zip',await diagnosticZip(run,stamp))}
    catch(e){toast.error('导出诊断包失败 '+String(e))}
  }
  async function openLogs(){
    try{
      const {mkdir}=await import('@tauri-apps/plugin-fs');
      const base=await getDataPath();
      if(base==='.')throw new Error('无法取得软件数据目录');
      const dir=joinPath(base,'logs');
      await mkdir(dir,{recursive:true});
      await openDirectory(dir);
    }catch(e){toast.error('无法打开日志文件夹 '+String(e))}
  }
  return <>
    <button className={btn} disabled={!run} onClick={()=>void exportDiagnostic()}>导出诊断包</button>
    <button className={btn} disabled={!isTauri()} title={isTauri()?undefined:'请在桌面客户端打开日志文件夹'} onClick={()=>void openLogs()}>打开日志文件夹</button>
  </>;
}

export function FishingLogPage({initialView='both'}:{initialView?:LogView}={}){
  const {runs,error}=useRuns();
  const [selection,choose]=useState(()=>requestedSession?Math.max(0,runs.findIndex(r=>r.session===requestedSession)):0);
  useEffect(()=>{requestedSession=''},[]);
  const [view,setViewState]=useState<LogView>(()=>readView(initialView));
  const index=runs[selection]?selection:0;
  const run=runs[index];
  function setView(next:LogView){
    setViewState(next);
    try{localStorage.setItem(viewKey,next)}catch{/* Display still works when persistence is unavailable. */}
  }
  return <section className="flex-1 min-h-0 flex flex-col overflow-auto">
    <header className="mp-page-header"><MobileNavTrigger/><h2 className="mr-auto font-semibold text-lg">日志</h2></header>
    <div className="p-5 flex flex-col gap-4 flex-1 min-h-[430px]">
      <LogPreferences/>
      <div className="flex items-center gap-2 flex-wrap text-sm">
        {['本轮','前一轮'].map((label,i)=><button key={label} disabled={i>0&&!runs[i]} aria-pressed={i===index} className={btn+(i===index?' mp-btn-primary':'')} onClick={()=>choose(i)}>{label}</button>)}
        <span className="truncate max-w-64">{run&&run.name+' · '+new Date(run.start).toLocaleString('zh-CN')}</span>
        <div className="ml-auto flex gap-2" role="group" aria-label="日志视图">
          {(['log','debug','both'] as const).map((key,i)=><button key={key} className={btn+(view===key?' mp-btn-primary':'')} aria-pressed={view===key} onClick={()=>setView(key)}>{['运行','调试','并排'][i]}</button>)}
        </div>
        <DiagnosticActions run={run}/>
      </div>
      {error&&<p className="text-red-500">{error}</p>}
      <div className={'grid flex-1 min-h-[220px] gap-3 '+(view==='both'?'grid-cols-2':'grid-cols-1')}>
        <LogPane stream="log" run={run} index={index} visible={view!=='debug'} view={view} setView={setView}/>
        <LogPane stream="debug" run={run} index={index} visible={view!=='log'} view={view} setView={setView}/>
      </div>
      <small className="text-text-muted">导出默认位置为软件目录下的 logs 文件夹 · 本轮截图 {run?.images.length??0} 张 · {run?.finish||(run?.end?'未收到本轮最终图，未使用其他轮次截图':'结束后保存最终游戏帧')}</small>
    </div>
  </section>
}
