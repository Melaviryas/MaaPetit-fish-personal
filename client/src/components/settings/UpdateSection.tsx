import {useState} from 'react';
import {ChangelogModal} from '../ChangelogModal';
import {openUrl} from '@tauri-apps/plugin-opener';
import {isTauri} from '@/utils/paths';
import {toast} from 'sonner';

const links=[
  ['下载个人版更新','https://github.com/Melaviryas/MaaPetit-fish-personal/releases'],
  ['个人版 GitHub 项目','https://github.com/Melaviryas/MaaPetit-fish-personal'],
  ['原版 MaaPetit GitHub 项目','https://github.com/architect9331/MaaPetit']
] as const;

export function UpdateSection(){
  const [show,open]=useState(false);
  return <section className="space-y-4 text-sm text-text-primary">
    <h2 className="text-base font-bold">个人版分支项目</h2>
    <p>为保留个人版功能，已停用原版自动更新。请从个人版 GitHub 发布页手动下载新版本。</p>
    {links.map(([label,url])=><div key={url}><a href={url} rel="noopener noreferrer" target="_blank" className="text-accent hover:underline" onClick={e=>{
      if(isTauri()){e.preventDefault();void openUrl(url).catch(()=>toast.error('无法打开浏览器：'+url))}
    }}>{label}</a></div>)}
    <button data-testid="open-changelog-from-update" className="mp-btn mp-btn-sm" onClick={()=>open(true)}>查看个人版更新日志</button>
    {show&&<ChangelogModal onClose={()=>open(false)}/>}
  </section>
}
