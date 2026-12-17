import {useState,useRef,useEffect,type ReactNode} from 'react';
import {toast} from 'sonner';
import {host,type Scheme,type TestMode} from './host';
import {settings,useRuns,type Run,type Stream} from './session';
import {encodeLog,logFilename,fileStamp,diagnosticZip} from './export';

const preferences=[
  ['log','记录运行日志'],['detail','记录详细信息'],['saveLog','自动保存运行日志'],['debug','记录调试日志'],
  ['saveDebug','自动保存调试日志'],['frames','记录逐帧明细'],['images','所有方案保存最终画面及失败前帧（遮挡 UID）'],['annotate','截图叠加检测结果与轮次信息']
];
const btn='mp-btn mp-btn-sm shrink-0 disabled:opacity-40';
export function Lines({rows,follow,visible=true}:{rows:string[],follow:boolean,visible?:boolean}){
  const output=useRef<HTMLDivElement>(null);
  useEffect(()=>{if(visible&&follow&&output.current)output.current.scrollTop=output.current.scrollHeight},[visible,follow,rows.length,rows[rows.length-1]]);
  return <div ref={output} className="h-full overflow-auto px-4 pb-2 font-mono text-xs whitespace-pre-wrap break-all select-text">
    {rows.map((line,i)=><div key={i} className={'border-b border-border py-1.5 '+(/失败|超时|错误/.test(line)?'text-red-500':/成功|完成/.test(line)?'text-emerald-600':'text-text-secondary')}>{line}</div>)}
    {!rows.length&&<div className="py-4 text-text-muted">暂无记录</div>}
  </div>
}
type LogView=Stream|'both';
function LogPane({stream,run,visible,view,setView}:{stream:Stream,run?:Run,visible:boolean,view:LogView,setView:(view:LogView)=>void}){
  const [follow,setFollow]=useState(true);
  // Clear the visible pane, not the evidence retained for diagnostics.
  const [offsets,clear]=useState<Record<string,number>>({});
  const key=run?.session||String(run?.start);
  const rows=(run?.[stream]??[]).slice(offsets[key]||0);
  const title=stream==='log'?'运行日志':'调试日志';
  async function perform(kind:'copy'|'export'){
    try{
      if(kind==='copy'){
        await navigator.clipboard.writeText(rows.join('\r\n'));
        toast.success('已复制 '+title);
      }else{
        await host().download(logFilename(stream,fileStamp(new Date())),encodeLog(rows));
      }
    }catch(e){toast.error('操作失败 '+String(e))}
  }
  return <section hidden={!visible} aria-label={title} className="mp-card min-h-0 min-w-0 overflow-hidden">
    <div className="h-full flex flex-col min-h-0">
      <div className="flex flex-wrap items-center gap-2 p-2">
        <b className="mr-auto">{title}</b>
        <label className="flex gap-1 items-center text-xs"><input type="checkbox" checked={follow} onChange={()=>setFollow(!follow)}/>自动滚动</label>
        <button className={btn} aria-label={view==='both'?'单栏显示'+title:undefined} onClick={()=>setView(view==='both'?stream:'both')}>{view==='both'?'单栏显示':'恢复并排'}</button>
        <button className={btn} disabled={!rows.length} onClick={()=>void perform('copy')}>复制</button>
        <button className={btn} disabled={!rows.length} onClick={()=>{clear({...offsets,[key]:run?.[stream].length||0})}}>清空</button>
        <button className={btn} disabled={!rows.length} onClick={()=>void perform('export')}>导出 TXT</button>
      </div>
      <div className="flex-1 min-h-0"><Lines rows={rows.slice(-1500)} follow={follow} visible={visible}/></div>
      <small className="text-text-muted px-3 py-1">共 {rows.length} 条{rows.length>1500?' · 仅展示最近 1500 条，导出包含全部记录':''}</small>
    </div>
  </section>
}

export function DiagnosticActions({run}:{run?:Run}){
  async function exportDiagnostic(){
    if(!run)return;
    const stamp=fileStamp(new Date());
    try{await host().download('diagnostic_'+stamp+'.zip',await diagnosticZip(run,stamp))}
    catch(e){toast.error('导出诊断包失败 '+String(e))}
  }
  return <>
    <button className={btn} disabled={!run} onClick={()=>void exportDiagnostic()}>导出诊断包</button>
    <button className={btn} disabled={!host().open} title={host().open?undefined:'请在桌面客户端打开日志文件夹'} onClick={()=>void host().open?.()}>打开日志文件夹</button>
  </>;
}

function Sheet({title,children,close}:{title:string;children:ReactNode;close:()=>void}){
 return <div className="fixed inset-x-0 bottom-0 top-[var(--mp-titlebar-height,0px)] z-[201] bg-black/35 flex items-center justify-end" onClick={close}>
   <div role="dialog" aria-modal="true" aria-label={title} className="h-full max-w-full w-[550px] shadow-xl flex flex-col overflow-hidden bg-bg-panel text-text-primary" onClick={e=>e.stopPropagation()}>
    <div className="shrink-0 flex items-center px-5 py-4"><h3 className="mr-auto font-semibold text-base">{title}</h3><button className={btn} onClick={close}>关闭</button></div>
    <div className="min-h-0 flex-1 overflow-y-auto px-5 pb-5 space-y-4">{children}</div>
   </div>
 </div>
}
function Evidence({name,final}:{name:string;final:boolean}){
 const [src,show]=useState('');
 useEffect(()=>{
  let active=true, url='';
  host().image(name).then(bytes=>{
    if(active){url=URL.createObjectURL(new Blob([new Uint8Array(bytes)],{type:'image/jpeg'}));show(url)}
  }).catch(()=>{if(active)show('missing')});
  return()=>{active=false;if(url)URL.revokeObjectURL(url)};
 },[name]);
 return <figure><figcaption className="py-1 text-xs">{final?'最终画面':'对比画面'} · {name}</figcaption>
 {src==='missing'?'本轮截图不可用':src&&<img className="w-full rounded-lg" src={src} alt={name}/>}</figure>
}
function Diagnostic({run}:{run:Run}){
 const names=run.images.filter(n=>n.startsWith(run.session+'-')&&/^[a-f0-9]{32}-[0-3]\.jpg$/.test(n)).slice(0,4);
 return <>
 <div className="border-t border-border pt-3 space-y-1">
  <b>{run.name} · {run.outcome||(run.end?'已结束':'运行中')}</b>
  <div>{run.finish||(run.end?'后端未返回本轮具体停止原因':'运行中快照')}</div>
  <div className="text-xs text-text-muted">{new Date(run.start).toLocaleString()} · {run.session}</div>
 </div>
 <details><summary className="cursor-pointer">生效参数</summary><pre className="select-text text-xs whitespace-pre-wrap break-all">{JSON.stringify(run.settings,null,2)}</pre></details>
 {!names.includes(run.final||'')&&<p>未取得本轮最终画面，不使用其他轮次补图。</p>}
 {names.map(name=><Evidence key={name} name={name} final={run.final===name}/>)}
 </>
}
function Live({session}:{session:string}){
 const [frame,update]=useState<string>();
 useEffect(()=>{
  let active=true, timer=0;
  async function step(){
   let value;
   try{value=await host().frame(session)}catch{/* First capture is still pending. */}
   if(active){update(value);timer=window.setTimeout(step,350)}
  }
  void step();return()=>{active=false;clearTimeout(timer)};
 },[session]);
 return frame?<img src={frame} alt="本轮实时识别画面" className="w-full rounded-lg"/>:<p>等待本轮最新识别画面…</p>
}
export interface PanelProps {
 plans:Scheme[]; selected?:string; busy:boolean; leading?:ReactNode;
 start:(id:string,test:TestMode)=>Promise<void>; stop:(session:string)=>void;
}
export function Workspace({plans,selected,busy,start,stop,leading}:PanelProps){
 const {runs,error}=useRuns();
 const [selection,pick]=useState(selected);
 const [mode,chooseMode]=useState<TestMode>('inspect');
 const [starting,prepare]=useState(false);
 const [view,setView]=useState<LogView>('both');
 const [expanded,expand]=useState(false);
 const [index,choose]=useState(0);
 const [prefs,configure]=useState(settings);
 const [sheet,open]=useState<'settings'|'diagnostics'|'live'>();
 const [snapshot,inspect]=useState<Run>();
 const plan=plans.find(p=>p.id===selection)??plans[0];
 const run=runs[index]??runs[0], curr=runs[0];
 const testing=!!curr?.settings.test_mode&&!curr.end;
 const blocked=busy||starting||testing;
 async function begin(){
   if(!plan?.[mode]||blocked)return;
   prepare(true); choose(0);
   try{await start(plan.id,mode)}catch(e){toast.error('测试启动失败：'+String(e))}
   finally{prepare(false)}
 }
 function setting(i:number){
   const [key,label]=preferences[i], on=Boolean(prefs[key]??(key!=='frames'));
   return <label key={key} className="flex items-center gap-2 cursor-pointer py-1">
    <input type="checkbox" role="switch" checked={on} onChange={()=>{
      const next={...prefs,[key]:!on};
      try{host().save(next);configure(next)}catch{toast.error('记录设置未能保存')}
    }}/>{i===6?'保存最终与失败截图':label}</label>
 }
 const stopButton=<button className={btn+' text-red-500'} disabled={!testing} onClick={()=>testing&&stop(curr.session)}>停止测试</button>;
 return <section className="flex flex-1 min-h-0 flex-col overflow-auto text-text-primary bg-bg-canvas text-[13px]">
 <header className="mp-page-header"><div className="flex gap-2 items-center">{leading}<h2 className="font-semibold text-lg">测试与日志</h2></div>
  <div className="flex gap-2 items-center">{testing&&<span className="text-accent">{curr.name} · {curr.settings.test_mode==='route'?'仅巡逻':'仅检测'}</span>}{expanded&&stopButton}</div>
 </header>
 <div className="flex-1 min-h-[420px] flex flex-col gap-3 p-4">
 {!expanded&&<div className="grid grid-cols-1 md:grid-cols-2 gap-3 shrink-0" style={{flexBasis:'43%'}}>
 <div className="mp-card p-4 flex flex-col gap-3">
   <div className="flex items-center gap-3"><b className="mr-auto">方案测试</b>
   {testing&&curr.settings.test_mode==='inspect'&&<button className={btn} onClick={()=>open('live')}>查看识别画面</button>}</div>
   <select aria-label="测试方案" value={plan?.id||''} disabled={blocked||!plan} className="w-full border border-border bg-bg-panel rounded-lg h-8 px-2" onChange={e=>{pick(e.target.value);chooseMode('inspect')}}>
   {!plan&&<option value="">请先在自动流添加方案</option>}{plans.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select>
   <div className="flex gap-2 flex-wrap">
    {(['inspect','route'] as const).map(m=><button key={m} className={btn+(m===mode?' mp-btn-primary':'')} aria-pressed={m===mode} disabled={!plan?.[m]||blocked} title={plan?.[m]?undefined:plan?.reason} onClick={()=>chooseMode(m)}>{m==='inspect'?'仅检测':'仅巡逻'}</button>)}
   </div>
   <p className="text-xs text-text-secondary leading-5">{mode==='inspect'?'只看识别画面，不操作角色。调参请从自动流打开检测预览。':plan?.routeHint||'会控制角色，按所选路线巡逻一轮，最长 10 分钟。可在调试日志查看移动过程。'}测试不抛竿，不写入渔获统计。</p>
   {plan?.reason&&<p className="text-xs text-text-muted">{plan.reason}</p>}
   <div className="flex gap-2 mt-auto"><button className={btn+' mp-btn-primary'} disabled={blocked||!plan?.[mode]} onClick={()=>void begin()}>{starting?'启动中…':'开始测试'}</button>{stopButton}</div>
 </div>
 <div className="mp-card p-4 flex flex-col gap-2">
  <div className="flex items-center"><b className="mr-auto">记录设置</b><button className={btn} onClick={()=>open('settings')}>⚙ 记录设置</button></div>
  {[0,3,6].map(setting)}
  <p className="text-xs text-text-muted mt-auto">保留最近两轮。识别明细与截图设置下轮生效，游戏截图遮挡 UID。</p>
 </div></div>}
 <div className="flex items-center gap-2 flex-wrap">
  {['本轮','前一轮'].map((name,i)=><button key={i} className={btn+(index===i?' mp-btn-primary':'')} aria-pressed={index===i} disabled={i>0&&!runs[i]} onClick={()=>choose(i)}>{name}</button>)}
  <button className={btn+' ml-auto'} aria-expanded={expanded} onClick={()=>expand(!expanded)}>{expanded?'折叠':'展开'}</button>
  <button className={btn} disabled={!run} onClick={()=>{inspect(structuredClone(run));open('diagnostics')}}>查看诊断</button>
  <DiagnosticActions run={run}/>
 </div>
 {error&&<p className="text-red-500">{error}</p>}
 <div className={'grid flex-1 min-h-[212px] gap-3 '+(view==='both'?'grid-cols-2':'grid-cols-1')}>
  {(['log','debug'] as const).map(stream=><LogPane key={stream} stream={stream} run={run} visible={view===stream||view==='both'} view={view} setView={setView}/>)}
 </div>
 <div className="truncate text-xs text-text-muted">{run?run.name+' · '+new Date(run.start).toLocaleString()+' · 截图 '+run.images.length+' 张 · '+(run.finish||(run.end?'已结束，未收到最终信息':'运行中')):'暂无任务记录'}</div>
 </div>
 {sheet==='settings'&&<Sheet title="记录设置" close={()=>open(undefined)}>{['运行日志','调试日志','截图与诊断'].map((title,i)=><section className="border-t border-border pt-3 space-y-2" key={title}><b>{title}</b>{[[0,1,2],[3,4,5],[6,7]][i].map(setting)}</section>)}</Sheet>}
 {sheet==='diagnostics'&&snapshot&&<Sheet title="查看诊断" close={()=>open(undefined)}><Diagnostic run={snapshot}/></Sheet>}
 {sheet==='live'&&testing&&<Sheet title="仅检测" close={()=>open(undefined)}><Live session={curr.session}/>{stopButton}</Sheet>}
 </section>
}
