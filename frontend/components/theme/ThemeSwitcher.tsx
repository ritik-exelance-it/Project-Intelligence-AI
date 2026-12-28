'use client';

import { useEffect, useRef, useState } from 'react';
import { Check, Palette } from 'lucide-react';
import clsx from 'clsx';
import { THEMES } from '@/components/theme/themes';
import { useTheme } from '@/components/theme/ThemeProvider';

export function ThemeSwitcher() {
  const { theme, setTheme } = useTheme();
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => event.key === 'Escape' && setOpen(false);
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', close);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  return (
    <div ref={rootRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label="Change theme"
        title="Change theme"
        className="flex h-9 w-9 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
      >
        <Palette className="h-4 w-4" />
      </button>

      {open && (
        <div
          role="menu"
          aria-label="Themes"
          className="absolute right-0 top-11 z-50 flex w-56 flex-col gap-0.5 rounded-xl border border-border bg-popover p-1.5 text-popover-foreground shadow-xl"
        >
          <p className="px-2.5 pb-1 pt-1.5 text-xs font-medium text-muted-foreground">Theme</p>
          {THEMES.map((option) => {
            const active = option.id === theme;
            return (
              <button
                key={option.id}
                type="button"
                role="menuitemradio"
                aria-checked={active}
                onClick={() => {
                  setTheme(option.id);
                  setOpen(false);
                }}
                className={clsx(
                  'flex items-center gap-3 rounded-lg px-2.5 py-2 text-left text-sm transition-colors',
                  active ? 'bg-muted font-medium' : 'hover:bg-muted',
                )}
              >
                <span className="flex overflow-hidden rounded-full border border-border" aria-hidden="true">
                  {option.swatch.map((color) => (
                    <span key={color} className="h-4 w-2" style={{ backgroundColor: color }} />
                  ))}
                </span>
                <span className="flex-1">{option.name}</span>
                {active && <Check className="h-4 w-4 text-primary" />}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
