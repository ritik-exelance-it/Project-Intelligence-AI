'use client';

import { Check, Copy, RefreshCw } from 'lucide-react';
import type { FeedbackDetails, FeedbackValue } from '@/hooks/useChatStream';
import { useCopy } from '@/hooks/useCopy';
import { VersionPager } from '@/components/chat/VersionPager';

type FeedbackControlsProps = {
  content: string;
  value?: FeedbackValue;
  details?: FeedbackDetails;
  versionIndex: number;
  versionCount: number;
  disabled?: boolean;
  onChange: (value: FeedbackValue | undefined, details?: FeedbackDetails) => void;
  onRegenerate?: () => void;
  onSelectVersion: (index: number) => void;
};

export const actionButton =
  'flex h-8 w-8 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:pointer-events-none disabled:opacity-40';

export function FeedbackControls({
  content,
  versionIndex,
  versionCount,
  disabled,
  onRegenerate,
  onSelectVersion,
}: FeedbackControlsProps) {
  const { copied, copy } = useCopy();

  return (
    <div className="flex flex-col gap-2">
      <div className="-ml-1.5 flex flex-wrap items-center gap-0.5">
        <VersionPager
          index={versionIndex}
          total={versionCount}
          label="Response version"
          disabled={disabled}
          onChange={onSelectVersion}
        />
        <button
          type="button"
          aria-label={copied ? 'Copied' : 'Copy response'}
          title={copied ? 'Copied' : 'Copy response'}
          onClick={() => copy(content)}
          className={actionButton}
        >
          {copied ? <Check className="h-4 w-4 text-primary" /> : <Copy className="h-4 w-4" />}
        </button>
        {onRegenerate && (
          <button
            type="button"
            aria-label="Regenerate response"
            title="Regenerate"
            disabled={disabled}
            onClick={onRegenerate}
            className={actionButton}
          >
            <RefreshCw className="h-4 w-4" />
          </button>
        )}
      </div>
    </div>
  );
}
