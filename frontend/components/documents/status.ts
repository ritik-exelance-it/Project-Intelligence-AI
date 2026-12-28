const STATUSES: Record<string, { label: string; className: string }> = {
  uploaded: { label: 'Queued', className: 'bg-gray-100 text-gray-800' },
  validating: { label: 'Validating', className: 'bg-blue-100 text-blue-800' },
  pending_review: { label: 'Pending review', className: 'bg-purple-100 text-purple-800' },
  review_required: { label: 'Flagged for review', className: 'bg-yellow-100 text-yellow-800' },
  approved_pending_index: { label: 'Approved, not indexed', className: 'bg-teal-100 text-teal-800' },
  indexing: { label: 'Indexing', className: 'bg-blue-100 text-blue-800' },
  indexed: { label: 'Indexed', className: 'bg-green-100 text-green-800' },
  rejected: { label: 'Rejected', className: 'bg-red-100 text-red-800' },
  failed: { label: 'Failed', className: 'bg-red-100 text-red-800' },
};

/** Statuses the backend will move on from without any user action. */
export const PROCESSING_STATUSES: readonly string[] = ['uploaded', 'validating', 'indexing'];

export function statusInfo(status: string) {
  return STATUSES[status] ?? { label: status, className: 'bg-gray-100 text-gray-800' };
}
