import {useState} from 'react';
import {toast} from 'sonner';
import {useAppStore} from '@/stores/appStore';
import {taskStartService} from '@/services/taskStartService';
import {fishingBusy} from '@/services/fishingService';
import {useRuns} from '@/services/fishingRun';
import {foldRoute,isFish,supportsTest} from '@/utils/fishPersonal';
import {PondPreview} from './PondPreview';
import {DiagnosticActions,Lines,selectLogSession} from './FishingLogs';
import {MobileNavTrigger} from './shell/MobileNavTrigger';
import {useShell} from './shell/ShellContext';

const choices=[
 ['inspect','仅检测','用该方案的识别逻辑读取 3 帧，结果写入调试日志。不操作角色。'],
 ['route','仅巡逻','按所选路线和标记走一个往返，检查定点与掉头；不搜索鱼影、不抛竿。'],
 ['endpoint','终点掉头','从面向终点的主路开始，转身并确认返程白线后结束。'],
 ['roundtrip','单次往返','从一端朝另一端出发，首次掉头后返回，到达另一端结束。'],
] as const;

export function FishTestPage(){
 const {navigateRootPage}=useShell();
 const instances=useAppStore(s=>s.instances),active=useAppStore(s=>s.activeInstanceId);
 const schemes=instances.filter(i=>i.selectedTasks.some(t=>isFish(t.taskName)&&t.enabled));
 const inst=schemes.find(i=>i.id===active)??schemes[0];
 const task=inst?.selectedTasks.find(t=>isFish(t.taskName)&&t.enabled);
 const mode=task?.taskName||'';
 const [choice,pick]=useState<typeof choices[number][0]>('inspect');
 const test=supportsTest(mode,choice)?choice:'inspect';
 const ring=mode==='fishing_ring',canPreview=ring||foldRoute(mode)||mode==='fishing_inland_lake';
 const [preview,show]=useState(false),[starting,setStarting]=useState(false);
 const running=instances.find(i=>i.isRunning);
 const run=useRuns(s=>s.runs.find(r=>r.instance===inst?.id&&r.settings.test_mode));
 const testing=!!running&&running.id===run?.instance&&!run.end;
 async function start(){
   if(!inst||running||starting||preview)return;
   if(fishingBusy()){toast.warning('请先关闭检测预览并等待上一次任务退出');return}
   useAppStore.getState().setActiveInstance(inst.id);
   setStarting(true);
   try{if(await taskStartService.start(inst,{pondTest:test})==='failed')toast.error('测试启动失败，请检查游戏连接和方案')}
   catch(e){toast.error(String(e))}finally{setStarting(false)}
 }
 return <section className="flex-1 min-h-0 overflow-auto">
   <header className="mp-page-header"><MobileNavTrigger/><h2 className="mr-auto text-lg font-semibold">测试模式</h2></header>
   <div className="p-5 max-w-5xl space-y-4 text-sm">
    <div className="mp-card p-4 flex flex-wrap gap-4 items-center">测试方案
     <select aria-label="测试方案" className="bg-bg-panel p-2 border border-border rounded-lg" disabled={!!running||starting||preview||!inst} value={inst?.id||''}
       onChange={e=>{pick('inspect');useAppStore.getState().setActiveInstance(e.target.value)}}>
       {!inst&&<option value="">请先新建钓鱼方案</option>}
       {schemes.map(i=><option key={i.id} value={i.id}>{i.name}</option>)}
     </select>
     {canPreview&&<button className="mp-btn ml-auto" disabled={starting||!!running&&!testing} onClick={()=>show(!preview)}>
       {preview?'关闭预览':testing?'跟随预览':'检测预览'}</button>}
    </div>
    <div className="mp-card px-4">{choices.filter(([key])=>supportsTest(mode,key)).map(([key,title,desc])=><label key={key} className="flex items-center gap-3 py-3 border-b border-border last:border-0">
     <input type="radio" checked={test===key} disabled={!!running||starting||preview} onChange={()=>pick(key)}/>
     <span><b>{title}</b><span className="block text-xs mt-1 text-text-secondary">{ring&&key==='route'?'单白线顺时针，依次确认 A、B、C 站，不抛竿。':desc}</span></span></label>)}</div>
    <p className="text-text-secondary">{test!=='inspect'?'移动测试会控制角色，最长 15 分钟。':''}测试不修改正式设置、不抛竿、不写入渔获。结束时仅保存本轮游戏画面。</p>
    <div className="flex gap-3">
     <button className="mp-btn mp-btn-primary" disabled={!task||!!running||starting||preview} onClick={()=>void start()}>{test==='inspect'?'开始检测':'开始移动测试'}</button>
     <button className="mp-btn" disabled={!testing} onClick={()=>document.dispatchEvent(new CustomEvent('mxu-stop-tasks',{detail:{source:'test'}}))}>停止测试</button>
    </div>
    <section className="mp-card overflow-hidden">
      <div className="p-3 flex flex-wrap gap-2 items-center">
        <b className="mr-auto">测试调试日志</b>
        <button className="mp-btn mp-btn-sm" disabled={!run} onClick={()=>{if(run){selectLogSession(run.session);navigateRootPage('fishLog')}}}>完整日志</button>
        <DiagnosticActions run={run}/>
      </div>
      <div className="px-4 py-1 text-xs text-text-muted">{run?run.name+' · '+new Date(run.start).toLocaleString('zh-CN')+' · '+(run.finish||(run.end?'未取得结束信息':'测试中')):'当前方案暂无测试记录'}</div>
      <div className="h-48"><Lines rows={run?.debug.slice(-400)??[]} follow/></div>
    </section>
   </div>
   {preview&&task&&<PondPreview mode={task.taskName} id={task.id} live={!!running} close={()=>show(false)}/>}
 </section>
}
