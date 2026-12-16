import {useEffect, useRef, useState} from 'react';
import {toast} from 'sonner';
import {strToU8, zipSync} from 'fflate';
import {useAppStore} from '@/stores/appStore';
import {save} from '@/utils/fishPersonal';
import {MobileNavTrigger} from './shell/MobileNavTrigger';
import {isTauri,getDataPath,joinPath} from '@/utils/paths';
import {SwitchTrack} from './ui/SwitchTrack';
import {basicLine,clearStream, imagePath, settings, useRuns, type Run, type Stream} from '@/services/fishingRun';

const preferences=[
  ['log','记录运行日志'],['detail','记录详细信息'],['saveLog','自动保存运行日志'],['debug','记录调试日志'],
  ['saveDebug','自动保存调试日志'],['frames','记录逐帧明细'],['images','直线折返异常停止时保存截图（遮挡 UID）'],['annotate','异常截图叠加检测范围与参数']
];
export function LogPreferences({stream}:{stream:Stream}){
  const [prefs,setPrefs]=useState(settings);
  return <div className="mp-card p-4">
    <h3 className="font-semibold">记录设置</h3>
    <div className="grid grid-cols-2 gap-3 mt-3">
      {preferences.filter(([key])=>(stream==="log")===["log","detail","saveLog"].includes(key)).map(([key,label])=>{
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
export async function diagnosticZip(run:Run){
  const files:Record<string,Uint8Array>={
    'log.txt':strToU8(run.log.join('\r\n')),
    'debug.txt':strToU8(run.debug.join('\r\n')),
    'config.json':strToU8(JSON.stringify(run.settings,null,2)),
    'environment.json':strToU8(JSON.stringify({
      version:'0.5.1',scheme:run.name,start:new Date(run.start),end:run.end?new Date(run.end):null,
      platform:navigator.platform,display:[screen.width,screen.height],scale:devicePixelRatio
    },null,2))
  };
  if(run.images.length){
    const {readFile}=await import('@tauri-apps/plugin-fs');
    for(const name of run.images){
      try{files['screenshots/'+name]=await readFile(await imagePath(name))}
      catch{toast.warning('有截图无法读取，已保留其余诊断信息')}
    }
  }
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
function Lines({rows,follow}:{rows:string[],follow:boolean}){
  const output=useRef<HTMLDivElement>(null);
  useEffect(()=>{if(follow&&output.current)output.current.scrollTop=output.current.scrollHeight},[follow,rows.length,rows[rows.length-1]]);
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
export function FishingLogPage({stream}:{stream:Stream}){
  const {runs,error}=useRuns();
  const [index,choose]=useState(0);
  const [follow,setFollow]=useState(true);
  const run=runs[index],rows=run?.[stream]??[];
  const debug=stream==='debug';
  async function perform(kind:'copy'|'export'|'zip'){
    try{
      const stamp=fileStamp(new Date());
      if(kind==='copy'){
        await navigator.clipboard.writeText(rows.join('\r\n'));
        toast.success('已复制');
      }else if(kind==='zip'&&run){
        await download('diagnostic_'+stamp+'.zip',await diagnosticZip(run));
      }else await download(stream+'_'+stamp+'.txt',strToU8('\uFEFF'+rows.join('\r\n')));
    }catch(e){toast.error('操作失败 '+String(e))}
  }
  return <section className="flex-1 min-h-0 flex flex-col overflow-auto">
    <header className="mp-page-header"><MobileNavTrigger/><h2 className="mr-auto font-semibold text-lg">{debug?'调试日志':'运行日志'}</h2></header>
    <div className="p-5 flex flex-col gap-4 flex-1 min-h-[430px]">
      <LogPreferences stream={stream}/>
      <div className="flex items-center gap-2 flex-wrap text-sm">
        {['本次','前一轮'].map((label,i)=><button key={label} disabled={i>0&&!runs[i]} className={btn+(i===index?' mp-btn-primary':'')} onClick={()=>choose(i)}>{label}</button>)}
        <span className="truncate max-w-64">{run&&run.name+' · '+new Date(run.start).toLocaleString('zh-CN')}</span>
        <label className="ml-auto flex gap-1 items-center text-xs"><input type="checkbox" checked={follow} onChange={()=>setFollow(!follow)}/>自动滚动</label>
        <button className={btn} disabled={!rows.length} onClick={()=>void perform('copy')}>复制</button>
        <button className={btn} disabled={!rows.length} onClick={()=>{if(confirm('清空所选轮次的'+(debug?'调试':'运行')+'日志？渔获统计将保留。'))clearStream(index,stream)}}>清空</button>
        <button className={btn} disabled={!rows.length} onClick={()=>void perform('export')}>导出 TXT</button>
        {debug&&<button className={btn} disabled={!run} onClick={()=>void perform('zip')}>导出诊断包</button>}
      </div>
      {error&&<p className="text-red-500">{error}</p>}
      <div className="mp-card flex-1 min-h-0"><Lines rows={rows.slice(-1500)} follow={follow}/></div>
      <small className="text-text-muted">共 {rows.length} 条{rows.length>1500?' · 仅展示最近 1500 条，导出包含全部记录':''} · 导出默认位置为软件目录下的 logs 文件夹{debug?' · 异常截图 '+(run?.images.length??0)+' 张':''}</small>
    </div>
  </section>
}
