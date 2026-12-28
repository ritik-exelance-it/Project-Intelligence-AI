'use client';

import { useRef } from 'react';
import { Check, Copy } from 'lucide-react';
import { useCopy } from '@/hooks/useCopy';

export function CodeBlock({ children, language }: { children: React.ReactNode; language?: string }) {
  const preRef = useRef<HTMLPreElement>(null);
  const { copied, copy } = useCopy();

  return (
    <div className="overflow-hidden rounded-xl border border-border bg-muted/60">
      <div className="flex items-center justify-between border-b border-border px-3 py-1.5">
        <span className="font-mono text-xs text-muted-foreground">{language || 'code'}</span>
        <button
          type="button"
          onClick={() => copy(preRef.current?.innerText ?? '')}
          className="flex items-center gap-1.5 rounded-md px-2 py-1 text-xs font-medium text-muted-foreground transition-colors hover:bg-background hover:text-foreground"
        >
          {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
          {copied ? 'Copied' : 'Copy code'}
        </button>
      </div>
      <pre ref={preRef} className="scrollbar-thin overflow-x-auto p-3 font-mono text-[13px] leading-relaxed">
        {children}
      </pre>
    </div>
  );
}
