import clsx from 'clsx';

export function BrandMark({ className }: { className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={clsx(
        'relative flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-primary font-mono text-xs font-bold text-primary-foreground',
        className,
      )}
    >
      CO
      <span className="absolute -bottom-0.5 -right-0.5 h-2 w-2 rounded-full bg-accent" />
    </span>
  );
}
