'use client';

import { ArrowUpRight } from 'lucide-react';
import { BrandMark } from '@/components/layout/BrandMark';

const SUGGESTIONS = [
  { label: 'Summarize', prompt: 'Summarize the objectives and current status of this project.' },
  { label: 'Tech stack', prompt: 'What technologies and frameworks does this project use?' },
  { label: 'Decisions', prompt: 'List the key architecture decisions and why they were made.' },
  { label: 'Risks', prompt: 'What open risks or blockers are mentioned in the documents?' },
];

type ChatEmptyStateProps = {
  scopeLabel: string;
  onSelectPrompt: (prompt: string) => void;
};

export function ChatEmptyState({ scopeLabel, onSelectPrompt }: ChatEmptyStateProps) {
  return (
    <div className="mx-auto flex h-full max-w-3xl flex-col justify-center gap-8 px-4 py-10 md:px-6">
      <div className="flex flex-col gap-4">
        <BrandMark className="h-10 w-10 text-sm" />
        <div className="flex flex-col gap-2">
          <h2 className="text-balance text-2xl font-semibold tracking-tight md:text-3xl">
            What do you need to know?
          </h2>
          <p className="text-pretty leading-relaxed text-muted-foreground">
            Ask anything about <span className="font-medium text-foreground">{scopeLabel}</span>. Every answer
            links back to the documents it came from.
          </p>
        </div>
      </div>

      <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        {SUGGESTIONS.map((suggestion) => (
          <li key={suggestion.label}>
            <button
              type="button"
              onClick={() => onSelectPrompt(suggestion.prompt)}
              className="group flex h-full w-full flex-col gap-1 rounded-lg border border-border bg-card p-4 text-left transition-colors hover:border-primary/40 hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <span className="flex items-center justify-between font-mono text-xs font-medium uppercase tracking-wider text-primary">
                {suggestion.label}
                <ArrowUpRight
                  className="h-4 w-4 text-muted-foreground transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-primary"
                  aria-hidden="true"
                />
              </span>
              <span className="text-sm leading-relaxed text-foreground">{suggestion.prompt}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
