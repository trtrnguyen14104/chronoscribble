import { useId } from 'react';

// Magic UI effects adapted to Chronoscribble's shared SVG viewport and plain CSS.
export function AnimatedBeam({ path }: { path: string }) {
  return (
    <g aria-hidden="true" className="graph-beam-trail">
      <use href={path} className="graph-beam" />
      <use href={path} className="graph-beam graph-beam-tip" />
    </g>
  );
}

export function DotPattern() {
  const pattern = useId();
  return (
    <svg className="graph-dots" aria-hidden="true">
      <defs>
        <pattern id={pattern} width="22" height="22" patternUnits="userSpaceOnUse">
          <circle cx="1" cy="1" r="1" fill="currentColor" />
        </pattern>
      </defs>
      <rect width="100%" height="100%" fill={`url(#${pattern})`} />
    </svg>
  );
}

export function AnimatedCircularProgressBar({
  completed,
  total,
  label,
}: {
  completed: number;
  total: number;
  label: string;
}) {
  const percent = total > 0 ? Math.max(0, Math.min(100, (completed / total) * 100)) : undefined;
  return (
    <div
      className="analysis-ring"
      data-indeterminate={percent === undefined}
      role="progressbar"
      aria-label={label}
      aria-valuenow={percent}
    >
      <svg viewBox="0 0 52 52" aria-hidden="true">
        <circle cx="26" cy="26" r="22" />
        <circle
          className="analysis-ring-value"
          cx="26"
          cy="26"
          r="22"
          pathLength={100}
          strokeDasharray="100"
          strokeDashoffset={100 - (percent ?? 27)}
        />
      </svg>
      <span aria-hidden="true">{percent === undefined ? '…' : `${Math.floor(percent)}%`}</span>
    </div>
  );
}
