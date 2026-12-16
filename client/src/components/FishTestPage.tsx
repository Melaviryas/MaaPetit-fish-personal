import {useState} from 'react';
import {toast} from 'sonner';
import {useAppStore} from '@/stores/appStore';
import {taskStartService} from '@/services/taskStartService';
import {fishingBusy} from '@/services/fishingService';
import {PondPreview} from './PondPreview';
import {MobileNavTrigger} from './shell/MobileNavTrigger';

const choices=[
 ['inspect','仅检测','只看识别画面，不操作角色。需要调参时请从自动流打开检测预览。'],
 ['route','仅巡逻','按所选单／双白线走完整路线，在＋停稳，在＝掉头；不抛竿。'],
 ['shore','单次靠岸与回中','寻找同排可用鱼影，尝试横移靠岸、返回双线中心后结束。'],
 ['endpoint','终点掉头','建议从面向终点的主路开始，转身并沿反向双线走出终点后结束。'],
 ['roundtrip','单次往返','从一端朝另一端出发，首次掉头后返回，到达另一端结束。'],
] as const;
export function FishTestPage(){
 const instances=useAppStore(s=>s.instances),active=useAppStore(s=>s.activeInstanceId);
 const schemes=instances.filter(i=>i.selectedTasks.some(t=>['fishing_summit','fishing_summit_right','fishing_ring'].includes(t.taskName)&&t.enabled));
 const inst=schemes.find(i=>i.id===active)??schemes[0];
 const task=inst?.selectedTasks.find(t=>['fishing_summit','fishing_summit_right','fishing_ring'].includes(t.taskName)&&t.enabled);
 const [test,pick]=useState<typeof choices[number][0]>('inspect');
 const ring=task?.taskName==='fishing_ring';
 const [preview,show]=useState(false),[starting,setStarting]=useState(false);
 const running=instances.find(i=>i.isRunning);
 async function start(){
   if(!inst||running||starting||preview)return;
   if(fishingBusy()){toast.warning('请先关闭检测预览并等待上一次任务退出');return}
   useAppStore.getState().setActiveInstance(inst.id);
   if(test==='inspect'){show(true);return}
   setStarting(true);
   try{if(await taskStartService.start(inst,{pondTest:test})==='failed')toast.error('测试启动失败，请检查游戏连接和方案')}
   catch(e){toast.error(String(e))}finally{setStarting(false)}
 }
 return <section className="flex-1 overflow-auto">
   <header className="mp-page-header"><MobileNavTrigger/><h2 className="mr-auto text-lg font-semibold">测试模式</h2></header>
   <div className="p-6 max-w-4xl space-y-4 text-sm">
    <div className="mp-card p-4 flex gap-4 items-center">巡逻方案
     <select className="bg-bg-panel p-2 border border-border rounded-lg" disabled={!!running||starting||preview||!inst} value={inst?.id||''}
       onChange={e=>{pick("inspect");useAppStore.getState().setActiveInstance(e.target.value)}}>
       {!inst&&<option value="">请先新建直线折返或环岛循环</option>}
       {schemes.map(i=><option key={i.id} value={i.id}>{i.name}</option>)}
     </select>
    </div>
    <div className="mp-card px-4">{choices.filter(([key])=>ring?key==="inspect"||key==="route":key!=="shore").map(([key,title,desc])=><label key={key} className="flex items-center gap-3 py-4 border-b border-border last:border-0">
     <input type="radio" checked={test===key} disabled={!!running||starting||preview} onChange={()=>pick(key)}/>
     <span><b>{title}</b><span className="block text-xs mt-1 text-text-secondary">{ring&&key==='route'?'单白线顺时针，依次确认 A、B、C 站，不抛竿。':desc}</span></span></label>)}</div>
    <p className="text-text-secondary">移动测试会控制角色，最长 15 分钟。测试流程不抛竿、不写入渔获统计。可在调试日志查看移动过程。</p>
    <div className="flex gap-3"><button className="mp-btn mp-btn-primary" disabled={(ring&&test!=="inspect"&&test!=="route")||!task||!!running||starting||preview} onClick={()=>void start()}>{test==='inspect'?'打开检测预览':'开始移动测试'}</button>
     <button className="mp-btn" disabled={!running&&!preview} onClick={()=>preview?show(false):document.dispatchEvent(new CustomEvent('mxu-stop-tasks',{detail:{source:'test'}}))}>{preview?'关闭预览':'停止当前任务'}</button>
     {running?.id===inst?.id&&running&&!preview&&<button className="mp-btn" onClick={()=>show(true)}>跟随预览</button>}
    </div>
   </div>
   {preview&&task&&<PondPreview mode={task.taskName} id={task.id} live={!!running} close={()=>show(false)}/>}
 </section>
}
