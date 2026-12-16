import {create} from 'zustand';
import {params, read, type Values} from '@/utils/fishPersonal';
import {calcWeightedUnitPrice, loadFishingProfitSettings, lookupFishPriceInfo} from '@/utils/fishingProfit';
import {getDebugDir, isTauri, joinPath} from '@/utils/paths';

export type Stream = 'log'|'debug';
export interface Summary {
  name:string;
  start:number;
  end:number;
  paused:number;
  excluded:number;
  count:number;
  priced:number;
  revenue:number;
}
export interface Run extends Summary {
  instance:string;
  session:string;
  settings:Values;
  log:string[];
  debug:string[];
  images:string[];
  finish?:string;
  final?:string;
  outcome?:string;
}
export const overlayKey='fish.personal.overlay.041';
export const useRuns=create<{runs:Run[],error:string}>(()=>({runs:[],error:''}));
export const settings=()=>read('diagnostics');
const nextLine = (message:string)=> new Date().toLocaleTimeString('zh-CN',{hour12:false})+'  '+message;

export function duration(run:Summary, now=Date.now()){
  const seconds=Math.max(0,Math.floor(((run.end||run.paused||now)-run.start-run.excluded)/1000));
  return [Math.floor(seconds/3600),Math.floor(seconds/60)%60,seconds%60].map(n=>String(n).padStart(2,'0')).join(':');
}
function display(run:Summary) {
  const {name,start,end,paused,excluded,count,priced,revenue}=run;
  try{localStorage.setItem(overlayKey,JSON.stringify({name,start,end,paused,excluded,count,priced,revenue}))}
  catch{useRuns.setState({error:'无法保存悬浮窗数据，请检查本地存储空间。'})}
}
let database:IDBDatabase|undefined;
let timer:number|undefined;
function diskError(){useRuns.setState({error:'本地日志保存失败，请手动导出。'})}
function persist(){
  window.clearTimeout(timer);
  timer=undefined;
  if(!database)return;
  const prefs=settings();
  const runs=useRuns.getState().runs.map(r=>({...r, end:r.end||r.paused||Date.now(),
    log:prefs.saveLog===false?[]:r.log,
    debug:prefs.saveDebug===false?[]:r.debug,
  }));
  try{
    const tx=database.transaction('history','readwrite');
    tx.onerror=diskError;
    tx.objectStore('history').put(runs,1);
  }catch{diskError()}
}
let restoring=false;
export function restoreRuns(){
  if(restoring)return;
  restoring=true;
  if(typeof indexedDB==='undefined')return;
  const request=indexedDB.open('personal-fishing-runs',1);
  request.onupgradeneeded=()=>request.result.createObjectStore('history');
  request.onerror=diskError;
  request.onsuccess=()=>{
    database=request.result;
    const saved=database.transaction('history').objectStore('history').get(1);
    saved.onsuccess=()=>{
      const prev:Run[]=saved.result||[];
      for(const run of prev)if(!run.end)run.end=run.paused||run.start;
      const runs=[...useRuns.getState().runs,...prev].slice(0,2);
      useRuns.setState({runs});
      const ordinary=runs.find(r=>!r.settings.test_mode);
      if(ordinary)display(ordinary);
      persist();
    };
  };
  window.addEventListener('pagehide',persist);
}
function update(run:Run,summary=false){
  const runs=useRuns.getState().runs;
  useRuns.setState({runs:[{...run},...runs.slice(1)]});
  if(summary&&!run.settings.test_mode)display(run);
  if(run.end)persist();
  else timer??=window.setTimeout(persist,2500);
}
export function basicLine(text:string){
  return /开始|启动|停止|暂停|继续|结束|完成|失败|中断|连接|成功|警告|错误|异常|超时|钓获|渔获|保护|掉头|返回/.test(text)
}
export function beginRun(instance:string,name:string,mode:string,id:string,test?:string,snapshot?:Values){
  if(test) name='[测试] '+name;
  const runs=useRuns.getState().runs;
  const retired=runs[1];
  if(retired?.images.length && isTauri())void removeImages(retired.images);
  const run:Run={instance,name,start:Date.now(),end:0,paused:0,excluded:0,count:0,priced:0,revenue:0,
    log:[],debug:[],images:[],session:String(snapshot?.run_id||''),settings:snapshot??{mode,...params(mode,id),...(test?{test_mode:test}:{})}};
  useRuns.setState({runs:[run,...runs.slice(0,1)]});
  if(!test)display(run);
  appendRunLog(instance,'启动方案 '+name);
  persist();
}
export async function imagePath(file:string){
  if(!/^[a-f0-9]{32}-[0-3]\.jpg$/.test(file))throw Error('截图名称无效');
  return joinPath(await getDebugDir(),'fish-personal',file);
}
async function removeImages(files:string[]){
  const {remove}=await import('@tauri-apps/plugin-fs');
  for(const file of files){
    try{await remove(await imagePath(file))}catch{/* Files may already have been cleared. */}
  }
}
export function pauseRun(paused:boolean){
  const run=useRuns.getState().runs[0];
  if(!run||run.end||!!run.paused===paused)return;
  if(paused)run.paused=Date.now();
  else{run.excluded+=Date.now()-run.paused;run.paused=0}
  update(run,true);
  appendRunLog(run.instance,paused?'已暂停':'继续运行');
}
export function endRun(instance:string){
  const run=useRuns.getState().runs[0];
  if(!run||run.end||run.instance!==instance)return;
  run.end=run.paused||Date.now();
  run.paused=0;
  update(run,true);
}
export function clearStream(index:number,stream:Stream){
  const runs=[...useRuns.getState().runs];
  if(!runs[index])return;
  runs[index]={...runs[index],[stream]:[]};
  useRuns.setState({runs});
  persist();
}
export function appendRunLog(instance:string,message:string){
  const run=useRuns.getState().runs[0];
  if(!run||instance!==run.instance||run.end)return;
  if(settings().log!==false&&(settings().detail!==false||basicLine(message))){
    run.log.push(nextLine(message));
    update(run);
  }
}
export function receiveAgentLine(instance:string,line:string){
  if(!line.startsWith('MP041 '))return false;
  try{
    const {kind,session,text,file,images,final,outcome}=JSON.parse(line.slice(6));
    if(typeof text!=='string'||typeof session!=='string'||!/^[a-f0-9]{32}$/.test(session))return false;
    const runs=useRuns.getState().runs;
    const index=runs.findIndex((r,i)=>r.instance===instance&&(r.session===session||
      (!i&&!r.session&&!r.end&&kind==='start')));
    if(index<0)return true;
    const run=runs[index];
    if(run.finish)return true;
    run.session=session;
    const validFile=(name:unknown):name is string=>typeof name==='string'&&name.startsWith(session+'-')&&/^[a-f0-9]{32}-[0-3]\.jpg$/.test(name);
    if(kind==='navigation_pause'&&!run.end&&!index){
      pauseRun(true);
      window.dispatchEvent(new CustomEvent('fish-navigation-pause',{detail:instance}));
    }
    if(kind==='catch'){
      if(run.settings.test_mode||run.end||index)return true;
      run.count++;
      const info=lookupFishPriceInfo(text);
      if(info){
        run.priced++;
        run.revenue+=calcWeightedUnitPrice(info.sellPrices,loadFishingProfitSettings().starWeights);
      }
    }
    if(kind==='image'){
      if(!validFile(file))return true;
      if(!run.images.includes(file))run.images.push(file);
    }
    if(kind==='finish'){
      if(Array.isArray(images))run.images=Array.from(new Set(images.filter(validFile)));
      run.final=validFile(final)&&run.images.includes(final)?final:'';
      run.finish=text;
      run.outcome=String(outcome||'unknown');
    }
    const prefs=settings();
    if((kind==='message'||kind==='finish')&&prefs.log!==false&&(prefs.detail!==false||basicLine(text)||kind==='finish')){
      run.log.push(nextLine(text));
    }
    if(prefs.debug!==false){
      const entry=kind==='catch'?'钓获 '+(text||'鱼名未识别'):kind==='image'?'已保存截图 '+file+' · '+text:text;
      run.debug.push(nextLine(entry));
    }
    if(index){
      const updated=[...runs];
      updated[index]={...run};
      useRuns.setState({runs:updated});
      persist();
    }else update(run,kind==='catch');
    return true;
  }catch{return false}
}
