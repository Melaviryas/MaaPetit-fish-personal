import { useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import {
  DEFAULT_STAR_WEIGHTS, formatDough, STAR_WEIGHT_PRESETS,
  type FishingProfitEstimate, type FishingProfitSettings, type StarWeights
} from '@/utils/fishingProfit';

export interface FishingProfitCardProps {
  title: string;
  subtitle?: string;
  headerAside?: ReactNode;
  estimate: FishingProfitEstimate;
  settings: FishingProfitSettings;
  onChangeSettings: (next: FishingProfitSettings) => void;
  emptyHint?: string;
  className?: string;
}


export function FishingProfitCard({title,subtitle,headerAside,estimate,settings,onChangeSettings,emptyHint,className}: FishingProfitCardProps) {
  const {t}=useTranslation();
  const [advanced,setAdvanced]=useState(false);
  const label=(key:string,variables?:Record<string,unknown>)=>t('stats.fishing.profitCard.'+key,variables);
  return <section className={'mp-card p-4 flex flex-col gap-3 '+(className || '')}>
    <div className="flex justify-between items-center gap-2"><div><strong>{title}</strong>{subtitle&&<p className="text-xs text-text-muted">{subtitle}</p>}</div>{headerAside}</div>
    {estimate.pricedCount ? <div>
      <div className="text-sm text-text-secondary">{label('directTitle')}</div>
      <b className="text-xl">{label('directAmount',{n:formatDough(estimate.directWeighted)})}</b>
      <div className="text-xs text-text-muted">{formatDough(estimate.directMin)} – {formatDough(estimate.directMax)}
        {estimate.directCoinsPerHour>0?' · '+label('perHour',{n:formatDough(estimate.directCoinsPerHour)}):''}</div>
      </div> : <p className="text-sm text-text-muted">{emptyHint ?? label('defaultEmpty')}</p>}
    <button className="mp-btn mp-btn-sm self-start" onClick={()=>setAdvanced(!advanced)} aria-expanded={advanced}>{label('settingsTitle')}</button>
    {advanced && <div className="flex flex-wrap items-center gap-2 text-sm">
      {STAR_WEIGHT_PRESETS.map(p=><button key={p.id} className="mp-btn mp-btn-sm" onClick={()=>onChangeSettings({...settings,starWeights:{...p.weights}})}>{p.label}</button>)}
      {(['star1','star2','star3'] as const).map((key,index)=><label key={key}>{index+1}★ <input type="number" min="0" max="100" className="mp-field w-12" value={settings.starWeights[key]}
        onChange={event=>{
          const value=Math.max(0,Math.min(100,Number(event.target.value)));
          const weights:StarWeights={...settings.starWeights,[key]:value};
          onChangeSettings({...settings,starWeights:Object.values(weights).some(n=>n>0)?weights:{...DEFAULT_STAR_WEIGHTS}});
        }}/></label>)}
      <label><input type="checkbox" checked={settings.radiantPolicy==='sell_star3'} onChange={e=>onChangeSettings({...settings,radiantPolicy:e.target.checked?'sell_star3':'keep'})}/> {label('radiantSell')}</label>
    </div>}
  </section>;
}
