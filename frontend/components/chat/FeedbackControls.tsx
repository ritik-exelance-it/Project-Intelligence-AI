'use client';

import { useState } from 'react';
import { Check, Copy, ThumbsDown, ThumbsUp } from 'lucide-react';
import clsx from 'clsx';
import type { FeedbackDetails, FeedbackValue } from '@/hooks/useChatStream';

const REASONS = ['Inaccurate', 'Missing sources', 'Not relevant', 'Incomplete'];

type FeedbackControlsProps = {
  content: string;
  value?: FeedbackValue;
  details?: FeedbackDetails;
  onChange: (value: FeedbackValue | undefined, details?: FeedbackDetails) => void;
};

export function FeedbackControls({ content, value, details, onChange }: FeedbackControlsProps) {
  const [formOpen, setFormOpen] = useState(false);
  const [reason, setReason] = useState<string | undefined>(details?.reason);
  const [comment, setComment] = useState(details?.comment ?? '');
  const [copied, setCopied] = useState(false);

  const toggle = (next: FeedbackValue) => {
    if (value === next) {
      onChange(undefined);
      setFormOpen(false);
      return;
    }
    onChange(next);
    setFormOpen(next === 'down');
  };

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(content);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  };

  const submitDetails = (event: React.FormEvent) => {
    event.preventDefault();
    onChange('down', { reason, comment: comment.trim() || undefined });
    setFormOpen(false);
  };

  const iconButton =
    'rounded-md p-1.5 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring';

  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-center gap-1">
        <button
          type="button"
          aria-label="Helpful response"
          aria-pressed={value === 'up'}
          onClick={() => toggle('up')}
          className={clsx(
            iconButton,
            value === 'up' ? 'bg-primary/10 text-primary' : 'text-muted-foreground hover:bg-muted hover:text-foreground',
          )}
        >
          <ThumbsUp className="h-4 w-4" fill={value === 'up' ? 'currentColor' : 'none'} />
        </button>
        <button
          type="button"
          aria-label="Unhelpful response"
          aria-pressed={value === 'down'}
          onClick={() => toggle('down')}
          className={clsx(
            iconButton,
            value === 'down'
              ? 'bg-destructive/10 text-destructive'
              : 'text-muted-foreground hover:bg-muted hover:text-foreground',
          )}
        >
          <ThumbsDown className="h-4 w-4" fill={value === 'down' ? 'currentColor' : 'none'} />
        </button>
        <button
          type="button"
          aria-label={copied ? 'Copied' : 'Copy response'}
          onClick={handleCopy}
          className={clsx(iconButton, 'text-muted-foreground hover:bg-muted hover:text-foreground')}
        >
          {copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
        </button>
        <span role="status" aria-live="polite" className="ml-1 text-xs text-muted-foreground">
          {value && !formOpen ? 'Thanks for the feedback' : ''}
        </span>
      </div>

      {formOpen && (
        <form
          onSubmit={submitDetails}
          className="flex flex-col gap-3 rounded-lg border border-border bg-muted/50 p-3"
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
              className="resize-none rounded-md border border-input bg-background px-3 py-2 text-sm leading-relaxed outline-none placeholder:text-muted-foreground focus-visible:ring-2 focus-visible:ring-ring"
            />
          </label>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setFormOpen(false)}
              className="rounded-md px-3 py-1.5 text-sm font-medium text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              Skip
            </button>
            <button
              type="submit"
              className="rounded-md bg-primary px-3 py-1.5 text-sm font-medium text-primary-foreground hover:bg-primary/90"
            >
              Send feedback
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
