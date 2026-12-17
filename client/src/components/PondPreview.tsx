import {useEffect, useRef, useState} from 'react';
import {desktopAvailable,useDeskWindow} from '@/hooks/useDeskWindow';
import {createPortal} from 'react-dom';
import {mkdir, readTextFile, writeTextFile, remove} from '@tauri-apps/plugin-fs';
import {GripHorizontal, X, Pause, Play} from 'lucide-react';
import {getDebugDir, isTauri, joinPath} from '@/utils/paths';
import {params,nativeModes,usesPondBase,read} from '@/utils/fishPersonal';
import {useAppStore} from '@/stores/appStore';
import {generateTaskPipelineOverride} from '@/utils/pipelineOverride';
import {startFishing, stopPreview, fishingBusy} from '@/services/fishingService';

const colors={ready:'#54ffab',approach:'#ffce4d',skip:'#ff7373'};
const labels=['鱼框','中心点','距离与判定','找鱼范围','抛竿范围','道路方向','水域边界','人物基准','默认值对照','靠岸与隔断','终点阈值','站位与瞄准'];
interface View {
  frozen?:boolean;pondBase?:boolean;params?:{warn:number;slow:number;turn:number;margin:number;shore:number;offset:number;confidence:number};
  distance?:number|null; banks?:([number,number,number]|null)[]; stand?:number[]|null; aim?:number[]|null;
  stamp:number; key:string; image:string; phase:string; heading:number|null; offset:number|null;
  marker:boolean; end:boolean; fishBand?:[number,number]|null; sign?:string; signY?:number|null; road:number[][]; ranges:number[]; edges:number[][][];
  fish:{box:number[];x:number;y:number;score:number;distance:number;gold:boolean;reason:string;state:keyof typeof colors}[];
}
const points=(p:number[][])=>p.map(x=>x.join(',')).join(' ');

export function PondFrame({view:v,on}:{view:View;on:boolean[]}){
  const [candidate,normal,side,lower]=v.ranges;
  const g=v.params;
  const caption='找鱼 '+candidate+'  ·  常规 '+normal+'  ·  侧方 '+side+'  ·  下方 '+lower+' px'+(g?'  ·  置信度 '+g.confidence+'%  ·  靠岸 '+g.shore+'  ·  偏离 '+g.offset+' px':'');
  return <svg viewBox="0 0 1280 720" className="w-full" role="img" aria-label="鱼影与道路检测画面">
    <image width={1280} height={720} href={'data:image/jpeg;base64,'+v.image}/>
    <defs>
      <clipPath id="search"><rect x={0} y={115} width={1280} height={605}/></clipPath>
      {([255,275,430]).map(y=><clipPath key={y} id={'band'+y}><rect x={0} y={y} width={1280} height={720-y}/></clipPath>)}
    </defs>
    <g strokeWidth={3} fill="none">
      {on[6]&&v.edges.map((e,i)=><polygon key={i} points={points(e)} stroke="#45cfff" fill="#43aeff22"/>)}
      {on[3]&&v.fishBand&&<rect x="2" y={v.fishBand[0]} width="1276" height={v.fishBand[1]-v.fishBand[0]} stroke="#ffbd56"/>}
      {on[5]&&v.signY!=null&&<line x1="430" x2="850" y1={v.signY} y2={v.signY} stroke="#75fa80" strokeWidth={5}/>}
      {on[3]&&!v.fishBand&&<g stroke="#70eaff"><circle cx={640} cy={450} r={candidate} clipPath="url(#search)"/>
        <path d="M0 115H1280"/></g>}
      {on[4]&&[normal,side,lower].map((r,i)=><g key={i} stroke={['#ffd975','#ffac59','#ff83cd'][i]}
        clipPath={'url(#band'+[255,275,430][i]+')'}><circle cx={640} cy={450} r={r}/>
        <path strokeDasharray="6 8" d={'M0 '+[255,275,430][i]+'H1280'}/></g>)}
      {on[5]&&v.road.length>0&&<g stroke="#f4fbff" strokeWidth={5}>
        <polyline points={points(v.road)}/><path d={'M640 450 L'+v.road[0].join(' ')} stroke="#ffb74d"/>
        {v.road.map(([x,y],i)=><circle key={i} cx={x} cy={y} r={6} fill="#1784ed"/>)}</g>}
      {on[8]&&[560,355,395,520].map((r,i)=>r!==v.ranges[i]&&on[i?4:3]&&<circle key={i} cx="640" cy="450" r={r}
        clipPath={'url(#'+['search','band255','band275','band430'][i]+')'} strokeDasharray="10 9" stroke="#fff" opacity={.9}/>)}
      {g&&on[9]&&<>
        <path stroke="#ffa2ff" d={'M'+(640-g.offset)+' 110v570 M'+(640+g.offset)+' 110v570'} strokeDasharray="10 8"/>
        <path stroke="#b4f8ff" d={'M'+(640-g.shore)+' 460h'+g.shore*2+'m0 -10v20 M'+(640-g.shore)+' 450v20'}/>
        {!v.pondBase&&v.banks?.map((bank,i)=>{
          const sign=i?1:-1;
          return bank?<g key={i}><path stroke="#59ff9c" d={'M640 450h'+sign*bank[2]}/>
            {[bank[0],bank[1]-g.margin].map(y=><rect key={y} x={i?640:0} y={y} width="640" height={g.margin} fill="#ff40404d" stroke="#ff6672"/>)}</g>:
            <text key={i} x={i?902:146} y={485} fontSize="23" stroke="#281f2f" strokeWidth="5" paintOrder="stroke" fill="#ff9494">此处禁止横移</text>
        })}
      </>}
      {!v.pondBase&&g&&on[10]&&(['warn','slow','turn'] as const).map((k,i)=><g key={k} transform={'translate(0 '+(450-g[k])+')'}>
        <path stroke={['#f7e965','#ffb266','#ff6578'][i]} d="M485 0H795"/>
        <text x={i===1?358:804} y="6" fontSize="21" fill="white" stroke="#1c293b" strokeWidth="4" paintOrder="stroke">{['预判','步行','转身'][i]} {g[k]}</text>
      </g>)}
      {on[10]&&v.distance!=null&&<path stroke="#ff39e5" strokeWidth="6" d={'M520 '+(450-v.distance)+'h240'}/>}
      {on[11]&&v.stand&&v.aim&&<g stroke="#ff64fa" strokeWidth="5">
        <circle cx={v.stand[0]} cy={v.stand[1]} r={14}/><path d={'M'+v.stand.join(' ')+' L'+v.aim.join(' ')}/></g>}
      {on[7]&&<path stroke="#fff" strokeWidth={4} d="M620 450h40M640 430v40"/>}
    </g>
    {v.fish.map(({box:[x,y,w,h],state,reason,score,distance,gold,x:cx,y:cy},i)=>{
      const color=colors[state], text=(gold?'金边 ':'')+distance+'px · '+score+'% · '+reason;
      return <g key={i}><title>{text}</title>
        {on[0]&&<rect x={x} y={y} width={w} height={h} fill="transparent" stroke={color} strokeWidth={4}/>}
        {on[1]&&<circle cx={cx} cy={cy} r={6} fill={color} stroke="#1a2734" strokeWidth={2}/>}
        {on[2]&&<text x={Math.max(4,Math.min(x,Math.max(5,1260-text.length*19)))} y={Math.max(32,y-9)} fontSize={19} fontWeight={600}
          fill={color} stroke="#0a1a28" strokeWidth={6} paintOrder="stroke">{text}</text>}
      </g>
    })}
    <rect width={1280} height={43} fill="#112034dc"/>
    <text x="16" y="29" fontSize="21" fill="white">{caption}</text>
    <text x="16" y="702" fontSize="21" fill="white" stroke="#101a29" strokeWidth="5" paintOrder="stroke">
      {v.phase}{v.sign?' · 标记 '+({station:'＋',end:'＝',unknown:'待复核'} as Record<string,string>)[v.sign]:''} · 偏移 {v.offset??'—'} px · 航向 {v.heading??'—'}° · 终点 {v.distance==null?'—':Math.round(v.distance)+' px'}{v.frozen?' · 冻结':''}
    </text>
  </svg>
}

export async function renderPreview(svg:SVGSVGElement){
 const node=svg.cloneNode(true) as SVGSVGElement;
 node.setAttribute('width','1280');node.setAttribute('height','720');
 const image=new Image();
 image.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(new XMLSerializer().serializeToString(node));
 await image.decode();
 const canvas=document.createElement('canvas');canvas.width=1280;canvas.height=720;
 canvas.getContext('2d')!.drawImage(image,0,0);
 return canvas.toDataURL('image/jpeg',.9).split(',')[1];
}

export function PondPreview({id,mode,live,close}:{id:string;mode:string;live:boolean;close:()=>void}){
  const [view,show]=useState<View>();
  const [status,setStatus]=useState('正在连接游戏画面…');
  const [freeze,pause]=useState(false);
  const [on,toggle]=useState(()=>labels.map((_,i)=>['fishing_summit','fishing_summit_right'].includes(mode)||![9,10].includes(i)));
  const held=useRef(false);
  const [pos,move]=useState({x:18,y:112});
  const root=useRef<HTMLDivElement>(null);
  const drag=useRef<{x:number;y:number}|null>(null);
  const [detached,detach]=useState(false),[pin,setPin]=useState(true);
  const rendered=useRef<{stamp:number;flags:boolean[];image:string}|null>(null);
  useDeskWindow('preview',detached,async()=>{
    const svg=root.current?.querySelector<SVGSVGElement>('svg[role="img"]');
    if(!svg||!view)return null;
    if(rendered.current?.stamp!==view.stamp||rendered.current.flags!==on){
      rendered.current={stamp:view.stamp,flags:on,image:await renderPreview(svg)};
    }
    return {image:rendered.current.image,pin};
  },()=>detach(false));
  const initialLive=useRef(live);
  useEffect(()=>{
    const pane=document.querySelector<HTMLElement>('[data-pond-settings]');
    const panel=root.current;
    if(!pane||!panel)return;
    const fit=()=>{
      const box=pane.getBoundingClientRect();
      const edge=panel.getBoundingClientRect().right;
      const room=Math.max(20,box.width-435);
      pane.style.setProperty('--pond-inset',Math.max(20,Math.min(room,edge-box.left+16))+'px');
    };
    const observer=new ResizeObserver(fit);
    observer.observe(pane);observer.observe(panel);
    fit();
    return ()=>{observer.disconnect();pane.style.removeProperty('--pond-inset')};
  },[pos.x]);
  useEffect(()=>{
    if (!isTauri()){setStatus('检测预览需要 Windows 桌面客户端');return}
    if (initialLive.current!==live){setStatus('任务状态已改变，请重新打开预览');return}
    const key=Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-');
    let disposed=false, writing=false, reading=false, last=0, lastOptions='', stamp=0;
    let timer:number|undefined;
    const opened=Date.now();
    let control='',output='';
    async function clean(file:string){
      try {if(file && JSON.parse(await readTextFile(file)).key===key) await remove(file)}catch{/* already closed */}
    }
    async function sync(){
      if(disposed||writing)return;
      const app=useAppStore.getState();
      const task=app.instances.flatMap(i=>i.selectedTasks).find(t=>t.id===id);
      const entry=app.projectInterface?.task.find(t=>t.name===mode)?.entry;
      const options=(nativeModes.has(mode)||usesPondBase(mode,read(id)))&&app.projectInterface&&task&&entry?
        Object.assign({mode},...JSON.parse(generateTaskPipelineOverride(task,app.projectInterface)).map((p:any)=>p[entry]?.custom_action_param)):params(mode,id);
      const freeze=held.current&&!live;
      const value=JSON.stringify({options,freeze});
      if(value===lastOptions&&Date.now()-last<1000)return;
      writing=true;
      try{
        await writeTextFile(control, JSON.stringify({key,options,freeze,live,stamp:Date.now()}));
        last=Date.now();lastOptions=value;
      }finally{writing=false;if(disposed)void clean(control)}
    }
    async function poll(){
      if(disposed||reading)return;
      reading=true;
      try{
        await sync();
        if (held.current&&live) return;
        const next:View=JSON.parse(await readTextFile(output));
        if(!disposed && (!held.current||next.frozen) && next.key===key && next.stamp>stamp){
          stamp=next.stamp;
          show(next);setStatus('');
        }
      } catch { /* file unavailable during startup or replacement */ }
      finally{
        if(!disposed&&!stamp&&Date.now()-opened>16000)setStatus('尚未收到检测画面，请检查连接及截图方式');
        if(!disposed&&!held.current&&stamp&&Date.now()-stamp>2000)setStatus('最近一帧 · 等待下一次检测');
        reading=false;
      }
    }
    async function open(){
      const dir=joinPath(await getDebugDir(),'fish-personal');
      await mkdir(dir,{recursive:true});
      if(disposed)return;
      control=joinPath(dir,'preview.json');
      output=joinPath(dir,'view.json');
      await sync();
      if(disposed)return;
      timer=window.setInterval(()=>void poll(),260);
      if(live){setStatus('等待巡逻检测帧…');return}
      if(fishingBusy())throw Error('上一次任务仍在退出，请稍后重新打开。');
      setStatus('正在载入识别模型，请保持游戏窗口可见…');
      await startFishing(key);
      if(!disposed){
        window.clearInterval(timer);
        setStatus('预览已结束，请检查游戏连接后重新打开');
        void clean(control);void clean(output);
      }
    }
    void open().catch(e=>{window.clearInterval(timer);void clean(control);if(!disposed)setStatus(String(e))});
    return ()=>{
      disposed=true;window.clearInterval(timer);
      if(!live)stopPreview(key);
      void clean(control);void clean(output);
    };
  },[id,mode,live]);
  return createPortal(<div ref={root} role="dialog" aria-label="实时检测预览"
    style={{position:'fixed',backgroundColor:'var(--color-bg-panel,#fff)',left:pos.x,top:pos.y,width:'min(46vw,680px)',minWidth:'min(390px,94vw)',
      maxWidth:'94vw',maxHeight:'calc(100vh - '+(pos.y+8)+'px)',resize:'horizontal',zIndex:90}}
    className="text-text-primary rounded-xl shadow-2xl border border-border overflow-auto text-xs">
    <header className="flex items-center gap-2 px-3 py-2 cursor-move select-none border-b border-border touch-none"
      onPointerDown={e=>{
        if((e.target as HTMLElement).closest('button'))return;
        drag.current={x:e.clientX-pos.x,y:e.clientY-pos.y};e.currentTarget.setPointerCapture(e.pointerId);
      }} onLostPointerCapture={()=>{drag.current=null}}
      onPointerMove={e=>{
        if(!drag.current||!root.current)return;
        move({x:Math.max(0,Math.min(innerWidth-root.current.offsetWidth,e.clientX-drag.current.x)),
          y:Math.max(0,Math.min(innerHeight-150,e.clientY-drag.current.y))});
      }}>
      <GripHorizontal size={16}/><b className="text-sm">实时检测预览</b>
      <span className="text-text-muted">{live?'跟随巡逻':'仅检测 · 不操作游戏'}</span>
      <button disabled={!view} className="ml-auto text-accent flex items-center gap-1 disabled:opacity-50"
        onClick={()=>{held.current=!freeze;pause(!freeze)}}>{freeze?<Play size={14}/>:<Pause size={14}/>}{freeze?'恢复':'冻结'}</button>
      <button onClick={close} className="p-1" aria-label="关闭检测预览"><X size={16}/></button>
    </header>
    <div className="flex flex-wrap gap-x-3 gap-y-2 px-3 pt-2 text-accent">
      <button disabled={!view||!desktopAvailable()} onClick={()=>detach(!detached)} className="disabled:opacity-40">{detached?'重新吸附':'脱离窗口'}</button>
      {detached&&<label><input type="checkbox" checked={pin} onChange={()=>setPin(!pin)}/> 置顶</label>}
      {on[8]&&<span className="text-text-muted">实线为当前值，白色虚线为修改前的默认范围</span>}
    </div>
    <div className="flex flex-wrap gap-x-3 gap-y-2 p-3">
      {labels.map((label,i)=><label className="flex gap-1 items-center" key={label}>
        <input type="checkbox" checked={on[i]} onChange={()=>toggle(on.map((v,j)=>j===i?!v:v))}/>{label}</label>)}
    </div>
    <div style={detached?{display:"none"}:undefined} className="bg-slate-950 text-white aspect-video relative flex items-center justify-center">
      {view&&<PondFrame view={view} on={on}/>}
      {(freeze||status)&&<span className="absolute bottom-2 bg-black/75 rounded px-2 py-1">{freeze?'画面已冻结':status}</span>}
    </div>
    <div className="flex gap-3 px-3 py-2 flex-wrap items-center">
      <span className="text-emerald-600">● 可抛</span><span className="text-amber-600">● 需靠岸</span>
      <span className="text-red-500">● 跳过</span>
      {view&&<span>{view.phase} · {view.fish.length} 个鱼影 · {view.end?'终点候选':view.marker?'接近终点':
        view.offset===null?'未找到道路':'偏移 '+view.offset+'px / '+view.heading+'°'}</span>}
    </div>
    <div className="px-3 pb-3 text-text-muted">{view&&on[4]&&'常规 / 侧方 / 下方 '+view.ranges.slice(1).join(' / ')+' px · '}
      {live?'收竿或暂停时保留最近画面，关闭预览不影响任务。':'冻结后仍可调参，按同一帧重新计算。关闭预览后再开始任务。'}</div>
  </div>,document.body);
}
