'use client';

import { useEffect, useRef, useState } from 'react';
import { X } from 'lucide-react';
import { documentsApi } from '@/lib/api/documents';
import {
  CurrentUser,
  Document,
  DocumentPreview,
  DocumentValidation,
} from '@/types/document';
import { StatusBadge } from './StatusBadge';

interface DocumentDetailsPanelProps {
  document: Document;
  currentUser: CurrentUser | null;
  onClose: () => void;
  onChanged: () => Promise<void>;
}

type Details = {
  status: string;
  validation: DocumentValidation;
  preview: DocumentPreview;
};

const CHECK_CLASSES: Record<string, string> = {
  passed: 'bg-green-100 text-green-800',
  warning: 'bg-yellow-100 text-yellow-800',
  review_required: 'bg-red-100 text-red-800',
  failed: 'bg-red-100 text-red-800',
};

const humanize = (value: string) => {
  const text = value.replace(/_/g, ' ');
  return text.charAt(0).toUpperCase() + text.slice(1);
};

const errorMessage = (error: unknown, fallback: string) =>
  error instanceof Error && error.message ? error.message : fallback;

export function DocumentDetailsPanel({
  document,
  currentUser,
  onClose,
  onChanged,
}: DocumentDetailsPanelProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [details, setDetails] = useState<Details | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [notes, setNotes] = useState('');
  const [busy, setBusy] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (dialog && !dialog.open) dialog.showModal();
  }, []);

  // Reload whenever the status moves, e.g. when the worker finishes.
  useEffect(() => {
    let active = true;
    Promise.all([documentsApi.validation(document.id), documentsApi.preview(document.id)])
      .then(([validation, preview]) => {
        if (active) {
          setDetails({ status: document.status, validation, preview });
          setLoadError(null);
        }
      })
      .catch((error: unknown) => {
        if (active) setLoadError(errorMessage(error, 'Failed to load document details'));
      });
    return () => {
      active = false;
    };
  }, [document.id, document.status]);

  // Never offer decisions on details that belong to an earlier status.
  const current = details?.status === document.status ? details : null;
  const versionId = current?.validation.document_version_id;
  const flagged = document.status === 'review_required';
  const isAdmin = currentUser?.role === 'admin';
  const canReview = isAdmin && (flagged || document.status === 'pending_review') && Boolean(versionId);
  const canRetry =
    document.status === 'failed' &&
    currentUser !== null &&
    (isAdmin || document.uploaded_by === currentUser.id);
  const notesMissing = flagged && !notes.trim();

  const runAction = async (action: () => Promise<unknown>, fallback: string) => {
    setBusy(true);
    setActionError(null);
    try {
      await action();
      setNotes('');
    } catch (error) {
      setActionError(errorMessage(error, fallback));
    }
    // Refresh after failures too: a conflict means the status has moved.
    try {
      await onChanged();
    } catch {
      setActionError((previous) => previous ?? 'Could not refresh the document list');
    } finally {
      setBusy(false);
    }
  };

  const review = (decision: 'approve' | 'reject') => {
    if (!versionId) return;
    void runAction(
      () => documentsApi.review(document.id, decision, versionId, notes.trim()),
      `Failed to ${decision} the document`,
    );
  };

  const loadMore = async () => {
    if (!current) return;
    setLoadingMore(true);
    try {
      const next = await documentsApi.preview(document.id, loadedChars);
      if (next) {
        setDetails((previous) =>
          previous && previous.preview.document_version_id === next.document_version_id
            ? { ...previous, preview: { ...next, offset: 0, text: previous.preview.text + next.text } }
            : previous,
        );
      }
    } catch (error) {
      setActionError(errorMessage(error, 'Failed to load more content'));
    } finally {
      setLoadingMore(false);
    }
  };

  const jobError = current?.validation.job?.error_message;
  // The API counts code points; String.length counts UTF-16 units and differs on emoji.
  const loadedChars = current ? Array.from(current.preview.text).length : 0;

  return (
    <dialog
      ref={dialogRef}
      onClose={onClose}
      onClick={(event) => event.target === dialogRef.current && onClose()}
      aria-labelledby="document-details-title"
      className="ml-auto mr-0 my-0 h-full max-h-full w-full max-w-xl p-0 bg-white dark:bg-gray-800 text-gray-900 dark:text-white border-l border-gray-200 dark:border-gray-700 backdrop:bg-black/50"
    >
      <div className="flex h-full flex-col">
        <div className="flex justify-between items-start gap-4 px-6 py-4 border-b border-gray-200 dark:border-gray-700">
          <div className="min-w-0">
            <h2 id="document-details-title" className="text-xl font-bold break-words">
              {document.title}
            </h2>
            <div className="mt-2">
              <StatusBadge status={document.status} />
            </div>
          </div>
          <button
            type="button"
            aria-label="Close document details"
            onClick={onClose}
            className="text-gray-500 hover:text-gray-700 dark:text-gray-400 dark:hover:text-gray-200"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto px-6 py-4 space-y-6">
          {loadError && (
            <div role="alert" className="p-3 bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 text-red-800 dark:text-red-200 rounded text-sm">
              {loadError}
            </div>
          )}
          {!current && !loadError && <p className="text-sm text-gray-500">Loading details...</p>}

          {current && (
            <>
              <section>
                <h3 className="text-sm font-medium text-gray-700 dark:text-gray-300 mb-2">
                  Validation report
                  {current.validation.report?.risk_level &&
                    ` · ${current.validation.report.risk_level} risk`}
                </h3>
                {jobError && (
                  <p className="mb-2 text-sm text-red-700 dark:text-red-300 break-words">{jobError}</p>
                )}
                {current.validation.checks.length === 0 ? (
                  <p className="text-sm text-gray-500">No validation results yet.</p>
                ) : (
                  <ul className="divide-y divide-gray-200 dark:divide-gray-700 border border-gray-200 dark:border-gray-700 rounded-lg">
                    {current.validation.checks.map((check, index) => (
                      <li key={`${check.check_name}-${index}`} className="p-3">
                        <div className="flex justify-between items-center gap-2">
                          <span className="text-sm font-medium">{humanize(check.check_name)}</span>
                          <span
                            className={`px-2 inline-flex text-xs leading-5 font-semibold rounded-full ${
                              CHECK_CLASSES[check.status] ?? 'bg-gray-100 text-gray-800'
                            }`}
                          >
                            {humanize(check.status)}
                          </span>
                        </div>
                        {check.details && (
                          <p className="mt-1 text-sm text-gray-600 dark:text-gray-400 break-words">
                            {check.details}
                          </p>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section>
                <h3 className="text-sm font-medium text-gray-700 dark:text-gray-300 mb-2">
                  Extracted content
                </h3>
                {current.preview.text ? (
                  // Plain text on purpose: uploaded content is untrusted.
                  <pre className="whitespace-pre-wrap break-words text-sm font-sans p-3 bg-gray-50 dark:bg-gray-900 border border-gray-200 dark:border-gray-700 rounded-lg">
                    {current.preview.text}
                  </pre>
                ) : (
                  <p className="text-sm text-gray-500">No extracted content yet.</p>
                )}
                {loadedChars < current.preview.total_chars && (
                  <button
                    type="button"
                    onClick={() => void loadMore()}
                    disabled={loadingMore}
                    className="mt-2 text-sm text-primary hover:underline disabled:opacity-50"
                  >
                    {loadingMore ? 'Loading...' : 'Show more'}
                  </button>
                )}
              </section>
            </>
          )}
        </div>

        {(canReview || canRetry || actionError) && (
          <div className="px-6 py-4 border-t border-gray-200 dark:border-gray-700 space-y-3">
            {actionError && (
              <div role="alert" className="p-3 bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 text-red-800 dark:text-red-200 rounded text-sm">
                {actionError}
              </div>
            )}
            {canReview && (
              <>
                <div>
                  <label htmlFor="review-notes" className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-2">
                    Reviewer notes{flagged ? ' *' : ''}
                  </label>
                  <textarea
                    id="review-notes"
                    rows={3}
                    maxLength={2000}
                    required={flagged}
                    value={notes}
                    onChange={(event) => setNotes(event.target.value)}
                    className="w-full px-3 py-2 border border-gray-300 dark:border-gray-600 rounded-md focus:outline-none focus:ring-2 focus:ring-primary dark:bg-gray-700 dark:text-white resize-none"
                    placeholder={flagged ? 'Required for flagged documents' : 'Optional'}
                  />
                </div>
                <div className="flex justify-end space-x-3">
                  <button
                    type="button"
                    onClick={() => review('reject')}
                    disabled={busy || notesMissing}
                    className="px-4 py-2 border border-gray-300 dark:border-gray-600 rounded-md text-gray-700 dark:text-gray-300 hover:bg-gray-50 dark:hover:bg-gray-700 disabled:opacity-50 disabled:cursor-not-allowed"
                  >
                    Reject
                  </button>
                  <button
                    type="button"
                    onClick={() => review('approve')}
                    disabled={busy || notesMissing}
                    className="px-4 py-2 bg-primary text-white rounded-md hover:bg-primary/90 disabled:opacity-50 disabled:cursor-not-allowed"
                  >
                    Approve
                  </button>
                </div>
              </>
            )}
            {canRetry && (
              <div className="flex justify-end">
                <button
                  type="button"
                  onClick={() =>
                    void runAction(() => documentsApi.retry(document.id), 'Failed to retry processing')
                  }
                  disabled={busy}
                  className="px-4 py-2 bg-primary text-white rounded-md hover:bg-primary/90 disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  {busy ? 'Retrying...' : 'Retry'}
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </dialog>
  );
}
