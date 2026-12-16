import {describe,it,expect} from 'vitest';
import {readFileSync} from 'node:fs';
import {defaults,cookingParams,limits} from '../src/utils/cooking';
describe('standalone cooking',()=>{
  it('keeps sidebar and isolated route out of fishing presets',()=>{
    const read=(file:string)=>readFileSync(new URL(file,import.meta.url),'utf8');
    expect(read('../src/components/shell/DesktopSidebar.tsx')).toContain("page: 'cook'");
    expect(read('../src/components/shell/DesktopAppShell.tsx')).toContain("case 'cook': return <CookingPage/>");
    expect(read('../../tasks/Presets.json')).not.toContain('auto_cook');
    expect(JSON.parse(read('../../tasks/Cooking.json')).task.map((t:{name:string})=>t.name)).toEqual(['auto_cook']);
  });
  it('uses beta.8 defaults and finite round counts',()=>{
    expect(cookingParams(defaults)).toMatchObject({max_rounds:0,max_quality:'blue',auto_max_batch:true,auto_miracle_feast_screenshot:false,miracle_feast_screenshot_mask_uid:true});
    expect(limits).toEqual(['unlimited','5','10','15','20','custom']);
    for(const limit of limits.slice(1,-1))expect(cookingParams({...defaults,limit})?.max_rounds).toBe(Number(limit));
    expect(cookingParams({...defaults,limit:'custom',custom:'50'})?.max_rounds).toBe(50);
  });
  it.each(['',' ','0','-1','1.5','5e1','2147483648','2 3','NaN'])('blocks %s',custom=>{
    expect(cookingParams({...defaults,limit:'custom',custom})).toBeNull();
  });
});
