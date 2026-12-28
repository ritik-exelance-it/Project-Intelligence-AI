'use client';

import { ChevronLeft, ChevronRight } from 'lucide-react';

type VersionPagerProps = {
  index: number;
  total: number;
  label: string;
  disabled?: boolean;
  onChange: (index: number) => void;
};

export function VersionPager({ index, total, label, disabled, onChange }: VersionPagerProps) {
  if (total < 2) return null;
  const button =
    'rounded-md p-1 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground disabled:pointer-events-none disabled:opacity-30';

  return (
    <div className="flex items-center gap-0.5 text-xs tabular-nums text-muted-foreground" role="group" aria-label={label}>
      <button
        type="button"
        className={button}
        disabled={disabled || index === 0}
        onClick={() => onChange(index - 1)}
        aria-label={`Previous ${label.toLowerCase()}`}
      >
        <ChevronLeft className="h-4 w-4" />
      </button>
      <span aria-live="polite">
        {index + 1} / {total}
      </span>
      <button
        type="button"
        className={button}
        disabled={disabled || index === total - 1}
        onClick={() => onChange(index + 1)}
        aria-label={`Next ${label.toLowerCase()}`}
      >
        <ChevronRight className="h-4 w-4" />
      </button>
    </div>
  );
}
