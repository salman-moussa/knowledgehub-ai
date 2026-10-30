interface SpinnerProps {
  /** Read by screen readers instead of the animation. */
  label?: string;
}

/** Three pulsing dots, used as the typing indicator. */
export function Spinner({ label = "Loading" }: SpinnerProps) {
  return (
    <span role="status" aria-label={label} className="inline-flex items-center gap-1 py-1.5">
      <span className="size-1.5 animate-pulse rounded-full bg-slate-400" />
      <span className="size-1.5 animate-pulse rounded-full bg-slate-400 [animation-delay:150ms]" />
      <span className="size-1.5 animate-pulse rounded-full bg-slate-400 [animation-delay:300ms]" />
    </span>
  );
}
