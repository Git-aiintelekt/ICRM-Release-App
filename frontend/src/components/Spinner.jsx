// An animated loading indicator instead of "Loading…" text. `label` is read out by screen readers only.
export function Spinner({ label = 'Loading', size = 'md' }) {
  return (
    <div className={`loader loader-${size}`} role="status" aria-live="polite">
      <span className="loader-ring" aria-hidden="true" />
      <span className="visually-hidden">{label}</span>
    </div>
  );
}

// The whole page while the app starts (sign-in check, product list): the spinner in the middle of the screen.
export function PageLoader({ label = 'Loading' }) {
  return (
    <div className="page-loader">
      <Spinner label={label} size="lg" />
    </div>
  );
}

// Placeholder cards with a moving shine, in the shape of the content that is coming.
export function SkeletonCards({ count = 6 }) {
  return (
    <div className="stat-grid" aria-hidden="true">
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="stat-card skeleton-card">
          <span className="skeleton skeleton-line short" />
          <span className="skeleton skeleton-line big" />
        </div>
      ))}
    </div>
  );
}
