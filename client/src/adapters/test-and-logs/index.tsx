import './host';
import {Workspace} from '@/modules/test-and-logs/Workspace';
import {useAppStore} from '@/stores/appStore';
import {useRuns} from '@/modules/test-and-logs/session';
import {taskStartService} from '@/services/taskStartService';
import {fishingBusy} from '@/services/fishingService';
import {isFish,supportsTest} from '@/utils/fishPersonal';
import {MobileNavTrigger} from '@/components/shell/MobileNavTrigger';

export function TestAndLogs(){
 const instances=useAppStore(s=>s.instances), selected=useAppStore(s=>s.activeInstanceId);
 const plans=instances.flatMap(i=>{
   const t=i.selectedTasks.find(t=>isFish(t.taskName)&&t.enabled);
   return t?[{id:i.id,name:i.name,inspect:supportsTest(t.taskName,'inspect'),route:supportsTest(t.taskName,'route'),routeHint:t.taskName==='fishing_coastal'?'海岸没有可靠的起点标志，沿岸连续移动，手动停止或满 10 分钟自动停止。':undefined}]:[];
 });
 return <Workspace plans={plans} selected={selected??undefined} busy={instances.some(i=>i.isRunning)} leading={<MobileNavTrigger/>}
  start={async (id,pondTest)=>{
    const store=useAppStore.getState(), inst=store.instances.find(i=>i.id===id);
    if(!inst||store.instances.some(i=>i.isRunning)||fishingBusy())throw Error('请先停止其他任务或预览');
    store.setActiveInstance(id);
    if(await taskStartService.start(inst,{pondTest})==='failed')throw Error('请检查窗口连接和方案设置');
  }}
  stop={session=>{
    const current=useRuns.getState().runs[0];
    if(current?.session===session&&current.settings.test_mode&&!current.end)
      document.dispatchEvent(new CustomEvent('mxu-stop-tasks',{detail:{source:'test',session}}));
  }}/>;
}
