import {useState} from 'react';
import {useAppStore} from '@/stores/appStore';
import {basicLine,useRuns} from '@/services/fishingRun';
import {Lines} from '@/modules/test-and-logs/Workspace';
export {fileStamp,logFilename,diagnosticZip} from '@/modules/test-and-logs/export';
const btn='mp-btn mp-btn-sm shrink-0 disabled:opacity-40';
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
