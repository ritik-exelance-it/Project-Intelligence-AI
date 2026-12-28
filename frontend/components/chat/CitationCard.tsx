'use client';

import { useState } from 'react';
import { ChevronDown, FileText } from 'lucide-react';
import clsx from 'clsx';
import type { ChatCitation } from '@/hooks/useChatStream';

export function CitationCard({ citation, index }: { citation: ChatCitation; index: number }) {
  const [expanded, setExpanded] = useState(false);
  const location = [
    citation.page != null ? `p. ${citation.page}` : null,
    citation.section ?? null,
  ].filter(Boolean);

  return (
    <article className="group flex flex-col gap-2 rounded-lg border border-border bg-card p-3 text-card-foreground transition-colors hover:border-primary/40">
      <header className="flex items-start gap-3">
        <span
          className="flex h-6 min-w-6 shrink-0 items-center justify-center rounded bg-accent/20 px-1.5 font-mono text-xs font-semibold text-accent-foreground"
          aria-label={`Source ${index}`}
        >
          {index}
        </span>
        <div className="flex min-w-0 flex-1 flex-col gap-0.5">
          <h4 className="flex items-center gap-1.5 text-sm font-medium">
            <FileText className="h-3.5 w-3.5 shrink-0 text-primary" aria-hidden="true" />
            <span className="truncate" title={citation.title}>
              {citation.title}
            </span>
          </h4>
          {(location.length > 0 || citation.project_name) && (
            <p className="flex flex-wrap items-center gap-x-2 font-mono text-xs text-muted-foreground">
              {citation.project_name && <span className="truncate">{citation.project_name}</span>}
              {location.map((part) => (
                <span key={part}>{part}</span>
              ))}
            </p>
          )}
        </div>
      </header>

      {citation.snippet && (
        <>
          <blockquote
            className={clsx(
              'border-l-2 border-accent pl-3 text-sm leading-relaxed text-muted-foreground',
              !expanded && 'line-clamp-2',
            )}
          >
            {citation.snippet}
          </blockquote>
          <button
            type="button"
            onClick={() => setExpanded((value) => !value)}
            aria-expanded={expanded}
            className="flex items-center gap-1 self-start text-xs font-medium text-primary hover:underline"
          >
            {expanded ? 'Show less' : 'Show passage'}
            <ChevronDown className={clsx('h-3.5 w-3.5 transition-transform', expanded && 'rotate-180')} />
          </button>
        </>
      )}
    </article>
  );
}

export function CitationList({ citations }: { citations: ChatCitation[] }) {
  return (
    <section aria-label="Sources" className="flex flex-col gap-2">
      <h3 className="font-mono text-xs font-medium uppercase tracking-wider text-muted-foreground">
        Sources ({citations.length})
      </h3>
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        {citations.map((citation, index) => (
          <CitationCard
            key={`${citation.document_id ?? citation.title}-${citation.page ?? 'none'}-${index}`}
            citation={citation}
            index={index + 1}
          />
        ))}
      </div>
    </section>
  );
}
