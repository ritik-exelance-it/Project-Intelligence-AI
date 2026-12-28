import { statusInfo } from './status';

export function StatusBadge({ status }: { status: string }) {
  const { label, className } = statusInfo(status);
  return (
    <span className={`px-2 inline-flex text-xs leading-5 font-semibold rounded-full ${className}`}>
      {label}
    </span>
  );
}
