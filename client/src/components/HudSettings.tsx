import {useState} from 'react';
import {useAppStore} from '@/stores/appStore';
import {duration,type Summary,useRuns} from '@/services/fishingRun';
import {save,read,type Values} from '@/utils/fishPersonal';

export function drawHud(style:number,width:number,run?:Summary){
 const canvas=document.createElement('canvas');
 const height=[132,80,46][style]||132;
 canvas.width=width;canvas.height=Math.round(height*width/350);
 const c=canvas.getContext('2d')!;
 c.scale(width/350,width/350);
 c.fillStyle='#122338';c.fillRect(0,0,350,height);
 const text=(value:string,x:number,y:number,size:number,color='#f4f8ff',maxWidth=340)=>{
  c.fillStyle=color;c.font='600 '+size+'px "Microsoft YaHei UI",sans-serif';c.fillText(value,x,y,maxWidth);
 };
 const name=run?.name||'钓鱼统计',count=(run?.count||0)+' 条',coins=Math.round(run?.revenue||0).toLocaleString('zh-CN'),time=run?duration(run):'00:00:00';
 const action=!run||run.end?'已停止':run.paused?'已暂停':'运行中';
 text('×',320,29,22,'#dae7fa');
 if(style===2){
   text(name,10,28,14,'#9fcdff',88);text(time,105,28,14);text(count,175,28,14,'#75e2b9',50);text('≈ '+coins,232,28,14,'#ffda8e',74);
 }else{
   text(name,16,27,16,'#f3f6ff',206);text(action,248,26,13,run?.end?'#adbed3':'#75e2b9');
   c.fillStyle='#30435b';c.fillRect(14,39,320,1);
   if(style===1){
     text(time,16,65,16);text(count,118,65,16,'#75e2b9',62);text('直售 ≈ '+coins,190,65,16,'#ffda8e',140);
   }else{
     text('持续时间',16,63,13,'#a9c0dc');text('本次钓获',132,63,13,'#a9c0dc');text('预计直售',230,63,13,'#a9c0dc');
     text(time,16,91,21);text(count,132,91,21,'#75e2b9',88);text(coins,230,91,21,'#ffda8e',108);
     text('已计价 '+(run?.priced||0)+' 条 · 按直售价格估算',16,117,12,'#a9c0dc');
   }
 }
 return canvas.toDataURL('image/png');
}
export async function hudFrame(){
 const hud=read('hud'), options=useAppStore.getState().fishingOverlay;
 const image=drawHud(Number(hud.style)||0,Number(hud.size)||350,useRuns.getState().runs.find(r=>!r.settings.test_mode)).split(',')[1];
 return {image,opacity:options.opacity/100,locked:options.clickThroughLocked,capture:!options.antiCapture,pin:true};
}
export function HudSettings(){
 const [hud,refresh]=useState(()=>read('hud'));
 const pref=useAppStore(s=>s.fishingOverlay),update=useAppStore(s=>s.setFishingOverlay);
 const set=(patch:Values)=>{const next={...hud,...patch};save('hud',next);refresh(next);window.dispatchEvent(new Event('fish-hud-style'))};
 const sample={name:'直线折返',count:12,priced:12,revenue:3260,start:Date.now()-732000,end:0,paused:0,excluded:0};
 return <div className="space-y-4 text-sm max-w-[650px]">
  <label className="block"><input type="checkbox" checked={hud.personal!==false} onChange={e=>set({personal:e.target.checked})}/> 使用个人版样式（关闭后使用设置中的原版悬浮窗）</label>
  <div className="flex flex-wrap gap-3">{['标准','紧凑','极简'].map((item,i)=><button key={item} aria-pressed={i===Number(hud.style||0)}
    className="p-2 rounded-lg border border-border aria-pressed:border-accent aria-pressed:bg-accent/10 w-48" onClick={()=>set({style:i})}>
     <img src={drawHud(i,350,sample)} className="w-full rounded mb-2" alt={item+'预览'}/>{item}</button>)}</div>
  <label className="flex gap-4">尺寸 <input type="range" min="290" max="530" step="10" value={Number(hud.size)||350} onChange={e=>set({size:+e.target.value})}/>{Number(hud.size)||350} px</label>
  <label className="flex gap-4">透明度 <input type="range" min="35" max="100" value={pref.opacity} onChange={e=>update({opacity:+e.target.value})}/>{pref.opacity}% 不透明</label>
  <label className="block"><input type="checkbox" checked={hud.autoStart===true} onChange={e=>set({autoStart:e.target.checked})}/> 启动任务时自动打开悬浮窗</label>
  <label className="block"><input type="checkbox" checked={pref.showMode==='fishing'} onChange={e=>{update({showMode:e.target.checked?'fishing':'always'});set({keepMode:true})}}/> 仅钓鱼时显示</label>
  <label className="block"><input type="checkbox" checked={!pref.antiCapture} onChange={e=>update({antiCapture:!e.target.checked})}/> 允许截图软件捕获悬浮窗</label>
  <label className="block"><input type="checkbox" checked={pref.clickThroughLocked} onChange={e=>update({clickThroughLocked:e.target.checked})}/> 鼠标穿透（开启后请从主界面隐藏或解锁）</label>
  <p className="text-xs text-text-muted">拖动窗口任意非按钮区域可移动，点击右上角 × 隐藏。使用屏幕截图识别游戏时请避免遮挡游戏内容。</p>
 </div>
}
