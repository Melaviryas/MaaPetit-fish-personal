import {useState,useEffect} from 'react';
import {Plus,Download,Upload,RotateCcw,ArrowUp,ArrowDown,Pencil,Copy,Trash2,Map as MapIcon,X} from 'lucide-react';
import {toast} from 'sonner';
import {useAppStore} from '@/stores/appStore';
import {generateId,initializeAllOptionValues} from '@/stores/helpers';
import {GAME_ICONS} from '@/assets/gameIcons';
import diagram from '@/assets/summit.webp';
import {PondPreview} from '@/components/PondPreview';
import {FishingLogs} from '@/components/FishingLogs';
import {hourLabel,validSun,sunHours} from '@/utils/fishPersonal';
import {SwitchTrack} from '@/components/ui/SwitchTrack';
import {useShell} from './ShellContext';
import {MobileNavTrigger} from './MobileNavTrigger';
import {modes,isFish,limits,fields,read,save,shared,specific,type Field,type Value,type Values} from '@/utils/fishPersonal';
import {importTabConfigFromFile,importTabConfigFromClipboard,exportWithToast,exportFileWithToast} from '@/utils/tabExportImport';
import type {SavedTask} from '@/types/config';

const help:Record<string,string>={
 fishing_spot:'站在水边面向鱼塘，准备好鱼竿。固定蓄力时关闭动态瞄准，短抛建议 0.20 秒，中抛 0.35 秒，远抛 0.65 秒。',
 fishing_coastal:'在开阔的海岸启动，尽量避开建筑物。启用自动复位后，寻岸失败或无鱼获超时时先尝试复位。',
 fishing_inland_lake:'站在单条白线上，面向巡逻方向。根据游戏日照时间设置日出、日落，在白线尽头掉头或停止。',
 fishing_bazaar_bridge:'在星空街市的桥角附近启动。按 H 形路线依次巡逻，开启避让后会跳过其他玩家正在垂钓的区域。',
 fishing_ring:'实验方案。站在入口单白线上，面向区域中心启动。只在行进路线铺白线，中心铺向右的直角，禁行支路不铺。A 先左后右，B 只看左前方，最多尝试两次，右转后 C 先左后右。请全程看护。',
 fishing_summit_right:'保留双白线。平地走右线、只钓同侧鱼塘，见鱼就停；楼梯和双 T 前回到中轴，掉头对齐后沿返程右线继续。首次请步行看护。',
 fishing_summit:'道路铺设要求\n路面：耕种土路\n印花：绿茵场\n道路宽度：3 格\n正常道路：双纵向白线\n道路终点：2×2 双排 T 形，竖脚朝向道路内部\n楼梯及斜坡：无需铺设印花\n具体铺设方式请点击「示意图」查看。\n\n站在两条白线之间，面向道路启动。每排中点先左后右，同侧不重复转向。短按 W 后确认双线，双 T 处转镜头 180°。首次运行请步行测试并观察楼梯和两端掉头。'
};
function SectionTitle({label}:{label:string}){
 return <h3 className="font-semibold text-left flex items-center gap-3 pt-5 pb-1 text-accent">{label}<span className="h-px bg-border flex-1"/></h3>
}
const btn='mp-btn mp-btn-sm shrink-0 disabled:opacity-40';
const input='px-2 h-8 text-[13px] rounded-lg border border-border bg-bg-panel text-text-primary disabled:opacity-45';
const row='flex items-center gap-3 min-h-12 border-b border-border py-2 justify-between';
const descriptions:Record<string,string>={fishing_ring:'单白线 · 顺时针右转 · 三站钓鱼',fishing_summit_right:'右白线 · 右岸找鱼 · 双 T 折返',fishing_summit:'双白线居中 · 断线直行 · 双排 T 形终点',fishing_inland_lake:'原版单白线 · 自动靠岸 · 白线终点动作',fishing_coastal:'沿岸巡逻 · 绕过码头 · 自动复位',fishing_spot:'原地抛竿 · 手动接管 · 自动收竿',fishing_bazaar_bridge:'H 形巡逻 · 桥角定位 · 玩家避让'};
function legacy(task:SavedTask){
 const v:Values={};
 for(const [k,o] of Object.entries(task.optionValues||{})){
  if(o.type==='select'){
   if(k.endsWith('_RouteEndMode'))v.route_end_mode=o.caseName;
   if(k.endsWith('_PierBypassMode'))v.pier_bypass_mode=o.caseName;
   if(k.endsWith('_CastHold'))v.cast_hold=({short:.2,normal:.35,long:.65} as Record<string,number>)[o.caseName]??Number(o.caseName);
  }
  if(o.type==='input'&&k.endsWith('_SunHours'))Object.assign(v,o.values);
  if(o.type==='switch'&&k.endsWith('_AvoidCompetition'))v.avoid_competition=o.value;
  if(o.type==='switch'&&k.endsWith('_AutoRecover'))v.auto_recover=o.value;
 }
 return v;
}
function Numeric({value,min,max,step=1,disabled,onChange}:{value:number,min:number,max:number,step?:number,disabled?:boolean,onChange:(n:number)=>void}){
 const [draft,setDraft]=useState(String(value));
 useEffect(()=>setDraft(String(value)),[value]);
 return <input className={input+' w-24'} disabled={disabled} type="number" min={min} max={max} step={step} value={draft}
 onChange={e=>{setDraft(e.target.value);if(e.target.value!==''&&e.target.validity.valid)onChange(e.target.valueAsNumber)}}
 onBlur={()=>setDraft(String(value))}/>;
}
export function FishWorkspace(){
 const {setToolbarSlotEl,logsOpen,toggleLogs}=useShell();
 const all=useAppStore(s=>s.instances),active=useAppStore(s=>s.activeInstanceId),pi=useAppStore(s=>s.projectInterface);
 const store=useAppStore.getState;
 const list=all.filter(i=>!i.selectedTasks.length||i.selectedTasks.some(t=>isFish(t.taskName)));
 const running=all.find(i=>i.isRunning);
 const inst=running||list.find(i=>i.id===active)||list[0];
 const task=inst?.selectedTasks.find(t=>isFish(t.taskName)),mode=task?.taskName||'',id=task?.id||'';
 const [preview,setPreview]=useState('');
 const [page,setPage]=useState(1),[modal,open]=useState(''),[title,setTitle]=useState(''),[paused,pause]=useState(()=>running && sessionStorage.getItem('fish-paused')===running.id);
 const [,refresh]=useState(0);
 useEffect(()=>{
   if (!task || Object.keys(read(task.id)).length) return;
   save(task.id,specific(task.taskName,legacy(task)));
 },[task]);
 useEffect(()=>{if(inst&&inst.id!==active)store().setActiveInstance(inst.id)},[inst?.id,active,store]);
 useEffect(()=>{setPage(1);open('');setPreview('')},[inst?.id]);
 useEffect(()=>{const listener=(e:Event)=>pause((e as CustomEvent).detail);window.addEventListener('fish-pause',listener);return()=>window.removeEventListener('fish-pause',listener)},[]);
 const overlay=useAppStore(state=>state.fishingOverlay);
 useEffect(()=>{
   if(!list.length || read('common').sunrise)return;
   const ordered=[inst,...list];
   for(const item of ordered){
     const pond=item?.selectedTasks.find(t=>['fishing_summit','fishing_summit_right','fishing_ring','fishing_inland_lake'].includes(t.taskName));
     if(!pond)continue;
     const raw={...legacy(pond),...read(pond.id)};
     if(raw.sunrise && raw.sunset){
       save('common',{...shared(),...sunHours(raw)});
       refresh(n=>n+1);
       break;
     }
   }
 },[all,inst]);
 const g=shared(),s=specific(mode,{...(task?legacy(task):{}),...read(id)});
 const summit=mode==='fishing_summit'||mode==='fishing_summit_right',spot=mode==='fishing_spot',bridge=mode==='fishing_bazaar_bridge';
 const position=list.indexOf(inst);
 function move(delta:number){
   const target=list[position+delta];
   if(inst&&target)store().reorderInstances(all.indexOf(inst),all.indexOf(target));
 }
 const status=running?(paused?'已暂停':'正在运行'):'停止';
 const fixed=spot&&(g.cast_strategy==='fixed'||!g.auto_aim);
 function write(key:string,obj:Values){save(key,obj);refresh(n=>n+1)}
 function set(k:string,v:Value){if(!page)write('common',{...g,[k]:v});else write(id,{...s,[k]:v})}
 function add(m:string,name:string,values:Values={},blankId?:string){
   if(store().instances.some(x=>x.isRunning))return;
   const def=pi?.task.find(t=>t.name===m);
   if(m&&!def){toast.error('当前资源中没有该钓鱼任务');return}
   const key=blankId||store().createInstance(name,true,{blank:true});
   if(def){
     const taskId=generateId();
     save(taskId,specific(m,values));
     const optionValues=initializeAllOptionValues(def.option||[],pi?.option||{});
     store().updateInstance(key,{selectedTasks:[{id:taskId,taskName:m,enabled:true,optionValues,expanded:true}]});
   }
   store().setActiveInstance(key);open('');
 }
 async function load(file:boolean){
  open('');
  try{
   const result=await (file?importTabConfigFromFile:importTabConfigFromClipboard)('MaaPetit');
   if(!result)return;
   const {selectedTasks,preActions,personal}=result.payload;
   const tasks=selectedTasks.filter(t=>t.enabled);
   if(preActions?.length||tasks.length!==1||!isFish(tasks[0].taskName)||selectedTasks.some(t=>!isFish(t.taskName)&&t.taskName!=='close_game'))
    throw Error('仅支持单个钓鱼任务，不能导入其他任务或前置程序。');
   const item=tasks[0];
   add(item.taskName,result.tabName||modes[item.taskName],personal||legacy(item));
   toast.success('已导入独立方案，通用设置保持不变。实际模式：'+modes[item.taskName]);
  }catch(e){toast.error(e instanceof Error&&e.message.includes('仅支持')?e.message:'导入失败，请检查项目名、版本和文件格式。')}
 }
 function output(file:boolean){
   if(!inst||!task)return;
   save(id,s);
   (file?exportFileWithToast:exportWithToast)({...inst,selectedTasks:[task],preActions:[]},'MaaPetit','MaaPetit · '+inst.name,'',{success:'方案已导出',failed:'导出失败'},pi?.option);
   open('');
 }
 const group:Field[]=[];
 {
   group.push(['target_quality','鱼影目标策略','all',{all:'全部鱼影',gold_priority:'金边优先',gold_only:'仅金边'}]);
   const styles:Record<string,string>={flick_cast:'甩狙',center_recheck:'落点复核微调'};
   if(spot)styles.fixed='固定蓄力';
   group.push(['cast_strategy','抛竿策略','center_recheck',styles]);
   if(spot&&g.cast_strategy!=='fixed')group.push(['auto_aim','自动瞄准鱼影',true]);
   if(!fixed)group.push(['verify','松手前落点复核',true]);
   if(!spot)group.push(['speed','巡逻奔跑模式','smart',bridge?{walk:'步行',smart:'智能控速'}:{walk:'步行',smart:'智能控速',fast:'全程加速'}]);
 }
 group.push(['auto_eat','饥饿值为 0 时自动吃食物',true],['record_harvest','统计钓获鱼类名称',true],['auto_radiant_screenshot','焕彩鱼获自动截图（实验功能）',false]);
 group.push(['auto_claim_footprints','自动领取络米足迹',false]);
 const current=page?fields(mode,page===2):group;
 function toggle(k:string,v:boolean,label:string){return <button type="button" role="switch" aria-label={label} aria-checked={v} onClick={()=>set(k,!v)} className="inline-flex items-center gap-2"><SwitchTrack checked={v}/></button>}
 function reset(full:boolean){
   const out={...s};for(const [k,,v] of current)out[k]=v;
   write(id,full?specific(mode):out);open('');
 }
 const newOptions=(blankId?:string)=><div className="grid gap-2">{Object.entries(modes).map(([m,n])=><button key={m} className={btn} onClick={()=>add(m,n,{},blankId)}>{n}</button>)}</div>;
 return <div className="flex-1 min-h-0 flex flex-col overflow-hidden bg-bg-canvas text-text-primary text-[13px]">
 {preview && preview===id && <PondPreview id={id} mode={mode} live={!!running} close={()=>setPreview('')}/>}
 <header className="mp-page-header flex items-center !justify-start !gap-2 overflow-x-auto"><MobileNavTrigger/>
 <button disabled={!!running} className={btn} onClick={()=>open('新建方案')}><Plus size={15}/>新建方案</button>
 <button disabled={!!running} className={btn} onClick={()=>open('导入')}><Download size={15}/>导入</button>
 <button disabled={!task} className={btn} onClick={()=>open('导出')}><Upload size={15}/>导出</button>
 <div className="border-l border-border pl-3 flex" ref={setToolbarSlotEl}/>
 <button className={btn+(overlay.enabled?' text-accent':'')} aria-pressed={overlay.enabled}
  title="Ctrl+Shift+H · 置顶显示本次钓鱼统计，拖动悬浮窗可移动位置"
  onClick={()=>store().setFishingOverlay({enabled:!overlay.enabled,...(read('hud').keepMode?{}:{showMode:'always' as const})})}>
  {overlay.enabled?'隐藏悬浮窗':'悬浮窗'}</button><button className={btn} onClick={()=>open('悬浮窗设置')}>悬浮窗设置</button></header>
 <div className="min-h-0 flex-1 flex overflow-hidden">
 <aside className="w-[28%] min-w-44 max-w-80 border-r border-border p-3 overflow-auto space-y-2">
 {list.map(i=>{
  const active=i.id===inst?.id,m=i.selectedTasks.find(t=>isFish(t.taskName))?.taskName||'';

  return <div key={i.id} className={'relative rounded-xl border p-3 hover:border-accent '+(active?'bg-[var(--mp-accent-soft)] border-[var(--mp-selected-border)]':'border-border bg-bg-panel')}>
   <button aria-pressed={active} disabled={!!running} className="w-full text-left cursor-pointer disabled:cursor-default after:absolute after:inset-0 after:rounded-xl" onClick={()=>{if(!active)store().setActiveInstance(i.id)}}>
    <span className="flex gap-2 items-center">
    <img src={GAME_ICONS.fish} className="w-6 h-6"/><span className="min-w-0 flex-1 truncate font-semibold">{i.name}</span>{active&&<span className="text-xs text-accent">{status}</span>}</span>
   <span className="block mt-1 text-xs text-text-muted">{modes[m]||'未选择模式'}</span></button>
  </div>})}
   {inst&&!running&&<div className="sticky bottom-0 z-10 flex flex-wrap gap-1 py-2 bg-bg-panel border-t border-border">
    <button title="重命名" className="mp-icon-btn" onClick={()=>{setTitle(inst.name);open('重命名')}}><Pencil size={14}/></button>
    <button title="复制" className="mp-icon-btn" onClick={()=>add(mode,inst.name+' 副本',s)}><Copy size={14}/></button>
    <button title="上移" className="mp-icon-btn" disabled={position<=0} onClick={()=>move(-1)}><ArrowUp size={14}/></button>
    <button title="下移" className="mp-icon-btn" disabled={position===list.length-1} onClick={()=>move(1)}><ArrowDown size={14}/></button>
    <button title="删除" className="mp-icon-btn" onClick={()=>open('删除方案')}><Trash2 size={14}/></button>
   </div>}
 </aside>
 <section data-pond-settings className="flex-1 min-w-0 flex flex-col bg-bg-panel">
 {!task?<div className="m-auto space-y-4"><b>选择钓鱼模式</b>{newOptions(inst?.id)}</div>:<>
 <div className="px-5 pt-4 border-b border-border" style={{paddingLeft:'var(--pond-inset,1.25rem)'}}>
 <div className="flex items-center gap-2"><img src={GAME_ICONS.fish} className="w-8 h-8"/><b className="text-base truncate">{inst.name}</b><span className="text-accent">{status}</span>
 <button className={btn+' ml-auto'} onClick={()=>open('使用说明')}>使用说明</button>
 {(summit||mode==='fishing_ring'||mode==='fishing_inland_lake')&&<button className={btn} aria-pressed={preview===id}
  onClick={()=>setPreview(preview===id?'':id)}>{preview===id?'关闭预览':'检测预览'}</button>}
 {summit&&<button className={btn} onClick={()=>open('示意图')}><MapIcon size={14}/>示意图</button>}</div>
 <p className="text-text-secondary py-2">{descriptions[mode]}</p>
 <div className="flex gap-5">{['通用设置','方案设置','高级参数'].map((t,i)=><button key={t} className={'py-2 border-b-2 '+(i===page?'text-accent border-accent font-semibold':'border-transparent text-text-secondary')} onClick={()=>setPage(i)}>{t}</button>)}</div></div>
 <div key={id+page} style={{paddingLeft:'var(--pond-inset,1.25rem)'}} className="overflow-y-auto flex-1 min-h-0 p-5 pt-3">
 <fieldset disabled={!!running} className="min-w-0">
 {!page&&<><SectionTitle label="任务停止条件与通知 · 全部方案共享"/>
 {limits.map(([key,label,,word])=><div className={row} key={key}><span className="flex-1">{label}</span><Numeric value={Number(g[key])} min={1} max={key==='idle'?999:9999} disabled={!!g[key+'Off']} onChange={n=>set(key,n)}/>{word}{toggle(key+'Off',!!g[key+'Off'],label+word)}</div>)}
 <SectionTitle label="异常恢复"/>
 <div className={row}><span className="flex-1">异常暂停后自动重启巡逻</span>{toggle('retry_navigation',!!g.retry_navigation,'异常暂停后自动重启巡逻')}</div>
 <div className={row}><span className="flex-1">每次异常最多重启次数</span><Numeric value={Number(g.restart_limit)} min={1} max={5} disabled={!g.retry_navigation} onChange={n=>set('restart_limit',n)}/></div>
 <p className="text-xs text-text-muted pt-2">直线折返与环岛循环共用。丢线、卡住或回中失败时停车，重新确认路线。关闭或次数用完后保持暂停，请调好站位再继续。手动暂停不会自动恢复。</p>
 <SectionTitle label="钓鱼策略"/></>}
 {current.filter(([k])=>!(k==='cast_hold'&&!fixed||k==='skip_empty'&&fixed||k==='recoveries'&&!s.auto_recover)).map(([k,label,v,opts,max,step])=>{
 const val=(page?s:g)[k];
 const title:Record<string,string>={bite_timeout:'咬钩与收竿',confidence:'鱼影识别与筛选',normal:'抛竿距离',max_shore:'主动靠岸与主路定位',warn_px:'终点预判与转身',gap:'断线与卡住保护',settle:'钓后回中与对侧复查'};
 return <div key={k}>{!page&&k==="auto_eat"&&<SectionTitle label="自动化与统计"/>}{page===2&&title[k]&&<h3 className="font-semibold text-left flex items-center gap-3 pt-5 pb-1 text-accent">{title[k]}<span className="h-px bg-border flex-1"/></h3>}<div className={row}><span className="flex-1">{label}</span>
 {typeof v==='boolean'?toggle(k,!!val,label):typeof v==='number'?<>
 <Numeric value={Number(val)} min={Number(opts)} max={max!} step={step} onChange={n=>set(k,n)}/>
 <span className="text-xs text-text-muted">默认值 {v}</span><button title="恢复默认值" disabled={val===v} className="text-accent disabled:text-text-muted disabled:opacity-40" onClick={()=>set(k,v)}><RotateCcw size={14}/></button></>:
 typeof opts==='object'?<select className={input} value={String(val==='fixed'&&!spot?'center_recheck':val)} onChange={e=>set(k,e.target.value)}>{Object.entries(opts).map(([x,t])=><option key={x} value={x}>{t}</option>)}</select>:
 <input className={input} type="time" value={String(val)} onChange={e=>e.target.value&&set(k,e.target.value)}/>}</div></div>})}
 {!page&&<div className="pt-5">
   <SectionTitle label="星球日照设置"/>
   {(['sunrise','sunset'] as const).map(key=>{
      const rise=Number(String(g.sunrise).slice(0,2)), sunset=Number(String(g.sunset).slice(0,2));
      return <label key={key} className={row}>{key==='sunrise'?'日出时间':'日落时间'}
        <select className={input} value={String(g[key])} onChange={e=>set(key,e.target.value)}>
          {Array.from({length:19},(_,i)=>i+5).filter(h=>key==='sunrise'?validSun(h,sunset):validSun(rise,h))
            .map(h=><option key={h}>{hourLabel(h)}</option>)}
        </select></label>
   })}
   <div className="mt-3 text-text-secondary">白昼 {Number(String(g.sunset).slice(0,2))-Number(String(g.sunrise).slice(0,2))} 小时 · 夜晚 {24-Number(String(g.sunset).slice(0,2))+Number(String(g.sunrise).slice(0,2))} 小时</div>
   <p className="text-xs mt-1 text-text-muted">请与气象钟当前生效的时间保持一致。游戏内修改于次日 06:00 后生效。</p>
 </div>}
 {page===2&&summit&&<p className="text-xs text-text-muted pt-4">按 1280 × 720 画面计算。步行距离至少比掉头距离大 15 px，预判距离不小于步行距离。预览显示实际生效值。</p>}
 {page>0&&<div className="flex gap-2 pt-5 flex-wrap"><button className={btn} onClick={()=>reset(false)}>恢复当前页默认值</button><button className={btn} onClick={()=>open('恢复当前方案默认值')}>恢复当前方案默认值</button></div>}
 </fieldset></div></>}</section></div>
 <FishingLogs open={logsOpen} toggle={toggleLogs}/>
 {modal&&<div className="fixed inset-0 bg-black/40 z-[200] flex items-center justify-center" onClick={()=>open('')}>
 <div role="dialog" aria-modal="true" onClick={e=>e.stopPropagation()} className="rounded-2xl p-5 bg-bg-panel shadow-xl max-h-[90vh] overflow-auto min-w-72 max-w-[90vw] space-y-4">
 <div className="flex items-center justify-between"><b>{modal}</b><button onClick={()=>open('')}><X size={16}/></button></div>
 {modal==='悬浮窗设置'?<HudSettings/>:modal==='示意图'?<img className="max-h-[72vh]" src={diagram} alt="直线折返终点设计"/>:
 modal==='使用说明'?<p className="whitespace-pre-wrap max-w-md leading-7">{help[mode]}</p>:
 modal==='新建方案'?<><button className={btn+' w-full'} onClick={()=>add('','空白方案')}>空白方案</button>{newOptions()}</>:
 modal==='导入'||modal==='导出'?<div className="flex gap-2">{[true,false].map(f=><button key={String(f)} className={btn} onClick={()=>modal==='导入'?void load(f):output(f)}>{f?'TXT 文件':'剪贴板'}</button>)}</div>:
 <>{modal==='重命名'?<input autoFocus className={input} value={title} onChange={e=>setTitle(e.target.value)}/>:<p>确认{modal}「{inst.name}」？</p>}
 <button className={btn+' mp-btn-primary'} disabled={modal==='重命名'&&!title.trim()} onClick={()=>{if(modal==='重命名')store().renameInstance(inst.id,title.trim());else if(modal==='删除方案')store().removeInstance(inst.id);else reset(true);open('')}}>确认</button></>}
 </div></div>}
 </div>;
}

import {HudSettings} from '../HudSettings';
