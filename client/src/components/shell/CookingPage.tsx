import {useState} from 'react';
import {BookOpen, ChevronDown, CookingPot, ExternalLink} from 'lucide-react';
import {useAppStore} from '@/stores/appStore';
import {getInterfaceLangKey} from '@/i18n';
import {taskStartService} from '@/services/taskStartService';
import {useRuns} from '@/services/fishingRun';
import {getTaskDocsPath,openDocsPage} from '@/utils/docsLinks';
import {cookingParams,defaults,limits,qualities,type CookingSettings} from '@/utils/cooking';
import {SwitchTrack} from '@/components/ui/SwitchTrack';
import {MobileNavTrigger} from './MobileNavTrigger';

const key='personal.cooking.1';
const field='rounded-lg border border-border bg-bg-panel px-3 py-2 w-2/5 min-w-36';
const row='flex items-center justify-between gap-3 min-h-16 py-3';
export function CookingPage(){
  const [s,change]=useState<CookingSettings>(()=>{
    try{return {...defaults,...JSON.parse(localStorage.getItem(key)||'{}')}}catch{return defaults}
  });
  const [open,toggle]=useState(true);
  const [pending,wait]=useState(false);
  const [error,setError]=useState('');
  const language=useAppStore(a=>a.language);
  const tr=useAppStore(a=>a.interfaceTranslations[getInterfaceLangKey(language)]);
  const title=tr?.['task.auto_cook.label']||'自动做菜';
  const description=tr?.['task.auto_cook.description'];
  const label=(id:string)=>tr?.['option.AutoCook_'+id+'.label']||id;
  const instances=useAppStore(a=>a.instances);
  const busy=instances.some(i=>i.isRunning);
  const run=useRuns(a=>a.runs.find(r=>r.settings.mode==='auto_cook'));
  const active=busy&&run&&!run.end&&instances.some(i=>i.id===run.instance&&i.isRunning);
  const valid=cookingParams(s);
  function set(patch:Partial<CookingSettings>){
    const next={...s,...patch};
    change(next);
    setError('');
    localStorage.setItem(key,JSON.stringify(next));
  }
  async function start(){
    const store=useAppStore.getState();
    const inst=store.instances.find(i=>i.id===store.activeInstanceId)||store.instances[0];
    if(!inst)return setError('请先连接游戏窗口');
    if(!valid||busy||pending)return;
    wait(true);
    setError('');
    try{
      if(await taskStartService.start(inst,{cooking:s})!=='started')
        setError('启动未完成，请检查游戏连接、前台模式和其他运行任务');
    }catch(e){setError(String(e))}finally{wait(false)}
  }
  function option(id:string,k:'batch'|'screenshot'|'mask'){
    return <div className={row} title={tr?.['option.AutoCook_'+id+'.description']}>
      {label(id)}<button role="switch" aria-label={label(id)} aria-checked={s[k]}
        onClick={()=>set({[k]:!s[k]})}><SwitchTrack checked={s[k]}/></button></div>
  }
  return <main className="flex-1 min-w-0 overflow-y-auto p-5 text-sm space-y-5">
    <header className="flex items-center gap-3"><MobileNavTrigger/>
      <span className="rounded-full bg-accent/10 p-3 text-accent"><CookingPot size={20}/></span>
      <div className="min-w-0 flex-1"><h2 className="text-lg font-semibold">{title}</h2>
        <p className="truncate text-text-muted">{description}</p></div>
      <button className="flex items-center gap-1" onClick={()=>void openDocsPage(getTaskDocsPath('auto_cook'),language)}>
        <BookOpen size={15}/>教程文档<ExternalLink size={12}/></button>
      <button className="flex items-center" aria-expanded={open} onClick={()=>toggle(!open)}>使用说明<ChevronDown size={16} className={open?'rotate-180':''}/></button>
    </header>
    {open&&<p className="rounded-xl border border-border p-4 bg-accent/5 leading-relaxed">{description}</p>}
    <fieldset disabled={busy||pending} className="mp-card px-4 divide-y divide-border">
      <label className={row} title={tr?.['option.AutoCook_MaxQuality.description']}>{label('MaxQuality')}
        <select className={field} value={s.quality} onChange={e=>set({quality:e.target.value})}>
          {qualities.map(q=><option key={q} value={q}>{tr?.['option.AutoCook_MaxQuality.case.'+q]}</option>)}</select></label>
      {option('MaxBatch','batch')}
      <label className={row}>{label('MaxRounds')}
        <select className={field} value={s.limit} onChange={e=>set({limit:e.target.value})}>
          {limits.map(n=><option key={n} value={n}>{tr?.['option.AutoCook_MaxRounds.case.'+n]}</option>)}</select></label>
      {s.limit==='custom'&&<label className={row}>自定义轮数<input className={field} inputMode="numeric" aria-invalid={!valid}
        value={s.custom} onChange={e=>set({custom:e.target.value})}/></label>}
      {!valid&&<p role="alert" className="py-2 text-red-500">请输入 1 到 2147483647 之间的正整数</p>}
      {option('MiracleFeastScreenshot','screenshot')}
      {s.screenshot&&<><label className={row}>{label('MiracleFeastScreenshotDir')}<input className={field}
        placeholder="config/cooking_screenshots/miracle_feast" value={s.directory} onChange={e=>set({directory:e.target.value})}/></label>
        {option('MiracleFeastScreenshotMaskUid','mask')}</>}
    </fieldset>
    <footer className="flex items-center gap-4 flex-wrap">
      <button className="rounded-lg bg-accent text-white py-2 px-5 disabled:opacity-40" disabled={busy||pending||!valid} onClick={()=>void start()}>{pending?'连接中…':'开始'}</button>
      <button className="rounded-lg border border-border py-2 px-5 disabled:opacity-40" disabled={!active}
        onClick={()=>document.dispatchEvent(new CustomEvent('mxu-stop-tasks'))}>停止</button>
      <span>已完成 {run?.rounds??0} 轮 · {error||run?.finish||(active?'烹饪中':run?.end?'任务已中止，请查看测试与日志':'等待开始')}</span>
    </footer>
  </main>
}
