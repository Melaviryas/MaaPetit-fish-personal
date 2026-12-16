import type { PresetItem } from '@/types/interface';

export function getStarterPresets(all: readonly PresetItem[]) {
  return all;

}

export function buildInitialPresetSelection(presets: readonly PresetItem[]): Record<string, boolean> {
  const selection: Record<string, boolean> = {};
  for (const preset of presets) {
    selection[preset.name] = true;
  }
  return selection;
}
