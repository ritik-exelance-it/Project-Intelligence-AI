export const THEMES = [
  { id: 'daylight', name: 'Daylight', swatch: ['#ffffff', '#145ca4', '#f5a00b'] },
  { id: 'sandstone', name: 'Sandstone', swatch: ['#faf8f5', '#d4561a', '#278673'] },
  { id: 'graphite', name: 'Graphite', swatch: ['#212121', '#10a37f', '#ececec'] },
  { id: 'midnight', name: 'Midnight', swatch: ['#0b1220', '#38bdf8', '#f5b13d'] },
  { id: 'forest', name: 'Forest', swatch: ['#101a17', '#3fd47a', '#f5d547'] },
] as const;

export type ThemeId = (typeof THEMES)[number]['id'];

export const THEME_STORAGE_KEY = 'cogpt-theme';
export const DEFAULT_THEME: ThemeId = 'daylight';

export function isThemeId(value: unknown): value is ThemeId {
  return THEMES.some((theme) => theme.id === value);
}

export const themeInitScript = `(function(){try{var t=localStorage.getItem('${THEME_STORAGE_KEY}');var ok=${JSON.stringify(
  THEMES.map((theme) => theme.id),
)};if(ok.indexOf(t)<0){t=window.matchMedia('(prefers-color-scheme: dark)').matches?'graphite':'${DEFAULT_THEME}'}document.documentElement.dataset.theme=t}catch(e){}})();`;
