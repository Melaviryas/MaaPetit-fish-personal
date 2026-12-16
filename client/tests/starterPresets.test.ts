import { readFileSync } from 'node:fs';
import { expect, it } from 'vitest';
import { buildInitialPresetSelection, getStarterPresets } from '@/utils/starterPresets';
import type { PresetItem } from '@/types/interface';

it('offers five fishing plans, including the experimental island, all preselected for a fresh install', () => {
  const source=readFileSync(new URL('../../tasks/Presets.json',import.meta.url),'utf8');
  const presets=getStarterPresets(JSON.parse(source).preset as PresetItem[]);
  expect(presets.map(p=>p.name)).toEqual(['CoastalFishing','BazaarBridgeFishing','InlandLakeFishing','SummitFishing','RingFishing']);
  expect(buildInitialPresetSelection(presets)).toEqual({CoastalFishing:true,BazaarBridgeFishing:true,InlandLakeFishing:true,SummitFishing:true,RingFishing:true});
  expect(presets[2].task).toEqual([{name:'fishing_inland_lake',enabled:true}]);
});
