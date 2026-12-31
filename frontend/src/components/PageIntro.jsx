import { usePanel } from '../lib/usePanel';

// The top of a page: its name on a thin line; a click opens what is about the page (its description, `stats` tiles and
// children such as search and filters) and closes it again. Closed at first, so the page's content starts at the top.
// Pass `panel` ([open, toggle] of usePanel) when the page itself needs to know. `aside` stays in view on the line,
// and `end` at its right end.
export function PageIntro({ title, panel, aside, end, children }) {
  const own = usePanel(`page-intro-${title}-open`);
  const [open, toggle] = panel ?? own;
  return (
    <section className={open ? 'page-intro open' : 'page-intro'}>
      <div className="page-intro-line">
        <h1>
          <button type="button" aria-expanded={open} title={open ? 'Click to close' : 'Click to open'} onClick={toggle}>
            <span className="page-intro-arrow" aria-hidden="true">
              ▸
            </span>
            <span className="page-intro-name">{title}</span>
          </button>
        </h1>
        {aside}
        {end && <div className="page-intro-end">{end}</div>}
      </div>
      {open && children}
    </section>
  );
}

// Description on the left, summary tiles on the right. Each tile: { label, value, sub?, text?, wide? }; `text` marks a
// word rather than a number, shown smaller.
export function IntroText({ stats, children }) {
  return (
    <div className="page-intro-text">
      <p className="page-lede">{children}</p>
      {stats && (
        <dl className="hero-stats">
          {stats.map((item) => (
            <div key={item.label} className={item.wide ? 'hero-stat hero-stat-wide' : 'hero-stat'}>
              <dt>{item.label}</dt>
              <dd className={item.text ? 'hero-stat-text' : undefined}>
                {item.value}
                {item.sub && <span className="hero-stat-sub">{item.sub}</span>}
              </dd>
            </div>
          ))}
        </dl>
      )}
    </div>
  );
}
