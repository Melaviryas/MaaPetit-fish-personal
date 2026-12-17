import {toast} from 'sonner';
import {attach} from '@/modules/test-and-logs/host';
import {useAppStore} from '@/stores/appStore';
import {useRuns, type Summary} from '@/modules/test-and-logs/session';
import {params,read,save as saveSettings} from '@/utils/fishPersonal';
import {calcWeightedUnitPrice, loadFishingProfitSettings, lookupFishPriceInfo} from '@/utils/fishingProfit';
import {getDebugDir, isTauri, joinPath, getDataPath, openDirectory} from '@/utils/paths';
export const overlayKey='fish.personal.overlay.041';
function display(run:Summary) {
  const {name,start,end,paused,excluded,count,priced,revenue}=run;
  try{localStorage.setItem(overlayKey,JSON.stringify({name,start,end,paused,excluded,count,priced,revenue}))}
  catch{useRuns.setState({error:'无法保存悬浮窗数据，请检查本地存储空间。'})}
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
async function download(filename:string,bytes:Uint8Array){
  if(isTauri()){
    const {save}=await import('@tauri-apps/plugin-dialog');
    const {mkdir}=await import('@tauri-apps/plugin-fs');
    const dir=joinPath(await getDataPath(),'logs');
    let destination=filename;
    try{await mkdir(dir,{recursive:true});destination=joinPath(dir,filename)}catch{toast.warning('无法创建 logs 文件夹，请另选目录')}
    const path=await save({defaultPath:destination,filters:[{name:'钓鱼记录',extensions:[filename.split('.').pop()!]}]});
    if(!path)return;
    const {writeFile}=await import('@tauri-apps/plugin-fs');
    await writeFile(path,bytes);
  }else{
    const link=document.createElement('a');
    link.href=URL.createObjectURL(new Blob([new Uint8Array(bytes)]));
    link.download=filename;
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),3000);
  }
  toast.success('已导出 '+filename);
}
  async function openLogs(){
    try{
      const {mkdir}=await import('@tauri-apps/plugin-fs');
      const base=await getDataPath();
      if(base==='.')throw new Error('无法取得软件数据目录');
      const dir=joinPath(base,'logs');
      await mkdir(dir,{recursive:true});
      await openDirectory(dir);
    }catch(e){toast.error('无法打开日志文件夹 '+String(e))}
  }

attach({
  read:()=>read('diagnostics'),
  save:settings=>saveSettings('diagnostics',settings),
  snapshot:params,
  version:()=>useAppStore.getState().projectInterface?.version??'0.6.2-pre.1',
  display, download, open:isTauri()?openLogs:undefined, remove:removeImages,
  price:name=>{
    const info=lookupFishPriceInfo(name);
    return info?calcWeightedUnitPrice(info.sellPrices,loadFishingProfitSettings().starWeights):undefined;
  },
  image:async name=>(await import('@tauri-apps/plugin-fs')).readFile(await imagePath(name)),
  frame:async session=>{
    if(!isTauri())return;
    const {readTextFile}=await import('@tauri-apps/plugin-fs');
    const frame=JSON.parse(await readTextFile(joinPath(await getDebugDir(),'fish-personal','view.json')));
    if(frame.key===session&&typeof frame.image==='string'&&Math.abs(Date.now()-frame.stamp)<5000)
      return 'data:image/jpeg;base64,'+frame.image;
  }
});
