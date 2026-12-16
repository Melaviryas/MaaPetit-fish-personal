import {useEffect,useRef} from 'react';
import {invoke} from '@tauri-apps/api/core';
import {mkdir,readTextFile,writeTextFile} from '@tauri-apps/plugin-fs';
import {toast} from 'sonner';
import {detectPlatform,getDataPath,getDebugDir,isTauri,joinPath} from '@/utils/paths';

export const desktopAvailable=()=>isTauri()&&detectPlatform()==='windows';
type Packet={image:string;locked?:boolean;capture?:boolean;opacity?:number;pin?:boolean};
type Renderer=()=>Promise<Packet|null>;
export function useDeskWindow(kind:'stats'|'preview',enabled:boolean,render:Renderer,close:(error:boolean)=>void){
 const ref=useRef({render,close});
 ref.current={render,close};
 useEffect(()=>{
  if(!enabled||!desktopAvailable())return;
  const key=Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-');
  let disposed=false,busy=false,started=0,lastGood=0,control='',status='',timer=0;
  const clean=async()=>{
    if(!control)return;
    try{if(JSON.parse(await readTextFile(control)).key===key)await writeTextFile(control,JSON.stringify({key,stop:true}))}catch{/* already removed */}
  };
  async function tick(){
    if(disposed||busy)return;
    busy=true;
    try{
      const packet=await ref.current.render();
      if(disposed||!packet)return;
      if(!control){
        const folder=joinPath(await getDebugDir(),'fish-personal');
        await mkdir(folder,{recursive:true});
        control=joinPath(folder,kind+'-window.json');status=joinPath(folder,kind+'-status.json');
      }
      if(started){
        let state;
        try{state=JSON.parse(await readTextFile(status))}catch{/* during startup */}
        if(state?.key===key){
          if(state.closed){ref.current.close(false);return}
          if(state.error)throw Error(state.error);
          lastGood=state.stamp;
        }
        if(Date.now()-(lastGood||started)>12000)throw Error('独立窗口未响应');
      }
      if(disposed)return;
      await writeTextFile(control,JSON.stringify({...packet,key,stamp:Date.now()}));
      if(!started&&!disposed){
        started=Date.now();
        const cwd=await getDataPath();
        if(!disposed)await invoke('run_action',{instanceId:'fish-window-'+kind,program:joinPath(cwd,'python','pythonw.exe'),
          args:'-m maapetit.agent.fish_window '+kind+' '+key,cwd,waitForExit:false,useCmd:false});
      }
    }catch(e){
      if(!disposed){
        toast.warning((kind==='preview'?'已恢复内嵌预览':'已切回兼容悬浮窗')+' · '+String(e));
        ref.current.close(true);
      }
    }finally{busy=false;if(disposed)void clean()}
  }
  timer=window.setInterval(()=>void tick(),kind==='preview'?310:850);
  void tick();
  return ()=>{disposed=true;window.clearInterval(timer);if(!busy)void clean()};
 },[enabled,kind]);
}
