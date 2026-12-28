'use client';

import { useState } from 'react';
import { Check, Copy, RefreshCw, ThumbsDown, ThumbsUp } from 'lucide-react';
import clsx from 'clsx';
import type { FeedbackDetails, FeedbackValue } from '@/hooks/useChatStream';
import { useCopy } from '@/hooks/useCopy';
import { VersionPager } from '@/components/chat/VersionPager';

const REASONS = ['Inaccurate', 'Missing sources', 'Not relevant', 'Incomplete'];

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
  value,
  details,
  versionIndex,
  versionCount,
  disabled,
  onChange,
  onRegenerate,
  onSelectVersion,
}: FeedbackControlsProps) {
  const [formOpen, setFormOpen] = useState(false);
  const [reason, setReason] = useState<string | undefined>(details?.reason);
  const [comment, setComment] = useState(details?.comment ?? '');
  const { copied, copy } = useCopy();

  const toggle = (next: FeedbackValue) => {
    if (value === next) {
      onChange(undefined);
      setFormOpen(false);
      return;
    }
    onChange(next);
    setFormOpen(next === 'down');
  };

  const submitDetails = (event: React.FormEvent) => {
    event.preventDefault();
    onChange('down', { reason, comment: comment.trim() || undefined });
    setFormOpen(false);
  };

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
        <button
          type="button"
          aria-label="Good response"
          title="Good response"
          aria-pressed={value === 'up'}
          onClick={() => toggle('up')}
          className={clsx(actionButton, value === 'up' && 'bg-primary/10 text-primary hover:text-primary')}
        >
          <ThumbsUp className="h-4 w-4" fill={value === 'up' ? 'currentColor' : 'none'} />
        </button>
        <button
          type="button"
          aria-label="Bad response"
          title="Bad response"
          aria-pressed={value === 'down'}
          onClick={() => toggle('down')}
          className={clsx(
            actionButton,
            value === 'down' && 'bg-destructive/10 text-destructive hover:text-destructive',
          )}
        >
          <ThumbsDown className="h-4 w-4" fill={value === 'down' ? 'currentColor' : 'none'} />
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
        <span className="ml-2 text-xs text-muted-foreground" aria-live="polite">
          {value && !formOpen ? 'Thanks for the feedback' : ''}
        </span>
      </div>

      {formOpen && (
        <form
          onSubmit={submitDetails}
          className="animate-message-in flex flex-col gap-3 rounded-xl border border-border bg-card p-3"
        >
          <fieldset className="flex flex-col gap-2">
            <legend className="mb-2 text-sm font-medium">What went wrong?</legend>
            <div className="flex flex-wrap gap-2">
              {REASONS.map((option) => (
                <button
                  key={option}
                  type="button"
                  aria-pressed={reason === option}
                  onClick={() => setReason(reason === option ? undefined : option)}
                  className={clsx(
                    'rounded-full border px-3 py-1 text-xs font-medium transition-colors',
                    reason === option
                      ? 'border-primary bg-primary text-primary-foreground'
                      : 'border-border bg-background text-foreground hover:bg-muted',
                  )}
                >
                  {option}
                </button>
              ))}
            </div>
          </fieldset>
          <label className="flex flex-col gap-1.5 text-sm">
            <span className="sr-only">Additional comments</span>
            <textarea
              value={comment}
              onChange={(event) => setComment(event.target.value)}
              rows={2}
              maxLength={1000}
              placeholder="Add details (optional)"
              className="resize-none rounded-lg border border-input bg-background px-3 py-2 text-sm leading-relaxed outline-none placeholder:text-muted-foreground focus-visible:ring-2 focus-visible:ring-ring"
            />
          </label>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setFormOpen(false)}
              className="rounded-lg px-3 py-1.5 text-sm font-medium text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              Skip
            </button>
            <button
              type="submit"
              className="rounded-lg bg-primary px-3 py-1.5 text-sm font-medium text-primary-foreground hover:bg-primary/90"
            >
              Send feedback
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
