import { useRef, useState } from 'react';
import { IntroText, PageIntro } from '../components/PageIntro';
import { ApiState, NotConfigured } from '../components/IntegrationUI';
import { SkeletonCards } from '../components/Spinner';
import { formatDateTime, formatNumber, useApi } from '../lib/integrationData';
import { useProduct } from '../context/ProductContext';
import ClearCacheButton from '../components/ClearCacheButton';
import { Link } from '../lib/router';
import { getDashboard } from '../services/integrationsService';

// Every number comes from /api/integrations/dashboard (one request; the server reuses cached Jira answers).
function StatCard({ label, value, hint, tone }) {
  return (
    <div className={`stat-card stat-${tone ?? 'neutral'}`}>
      <span className="stat-label">{label}</span>
      <span className="stat-value">{formatNumber(value)}</span>
      {hint && <span className="stat-hint">{hint}</span>}
    </div>
  );
}

function doneHint(group) {
  if (!group) {
    return null;
  }
  // A figure is null when no status of that kind is configured (e.g. projects that only use Done): left out.
  const parts = [];
  if (group.resolved != null) parts.push(`${formatNumber(group.resolved)} resolved`);
  if (group.closed != null) parts.push(`${formatNumber(group.closed)} closed`);
  if (group.doneOther) {
    parts.push(`${formatNumber(group.doneOther)} other done`);
  }
  return parts.join(' · ');
}

function Section({ section, service, children }) {
  if (section?.notConfigured) {
    return <NotConfigured service={service} />;
  }
  if (section?.error) {
    return (
      <p className="form-error" role="alert">
        {section.error}
      </p>
    );
  }
  return section?.data ? children(section.data) : null;
}

const NO_COUNTS = { total: 0, open: 0, done: 0, resolved: null, closed: null, doneOther: 0 };
const branchNames = (row) => [...new Set(row.branches.map((b) => b.branch))].join(', ');

function TicketCards({ issues, bugs }) {
  return (
    <div className="stat-grid">
      <StatCard label="Total tickets" value={issues.total} tone="total" />
      <StatCard label="Open tickets" value={issues.open} tone="open" hint="Not in a Done status" />
      <StatCard label="Resolved / closed" value={issues.done} tone="done" hint={doneHint(issues)} />
      <StatCard label="Total bugs" value={bugs.total} tone="bugs" />
      <StatCard label="Resolved / closed bugs" value={bugs.done} tone="done" hint={doneHint(bugs)} />
    </div>
  );
}

// The counts of one published release: its Jira issues are the ones found in its release branch's commits. Before
// any release branch is published, every count is 0.
const STATUS_TONE = { done: 'done', indeterminate: 'progress', new: 'todo' };

// One bar list: each name with its count and a bar as long as its share of the largest.
function BarList({ title, rows, tone }) {
  const max = Math.max(1, ...rows.map((r) => r.count));
  return (
    <div className="dash-panel">
      <h3>{title}</h3>
      {rows.length ? (
        <ul className="dash-bars">
          {rows.slice(0, 8).map((r) => (
            <li key={r.name}>
              <span className="dash-bar-name" title={r.name}>
                {r.name}
              </span>
              <span className="dash-bar-count">{formatNumber(r.count)}</span>
              <span className="dash-bar-track">
                <span className={`dash-bar-fill tone-${tone ? tone(r) : 'blue'}`} style={{ width: `${(r.count / max) * 100}%` }} />
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="cell-sub">Nothing to show.</p>
      )}
    </div>
  );
}

// Under the counts: the selected release's open tickets, and its tickets by status, type and Jira project.
function ReleaseBreakdown({ row, jiraUrl }) {
  if (!row.byStatus) return null;
  const open = row.openIssues ?? [];
  return (
    <div className="dash-panels">
      <div className="dash-panel dash-panel-open">
        <h3>
          Open tickets <span className="dash-count">{formatNumber(row.issues.open)}</span>
        </h3>
        {open.length ? (
          <ul className="dash-open">
            {open.map((i) => (
              <li key={i.key}>
                {jiraUrl ? (
                  <a className="dash-key" href={`${jiraUrl}/browse/${i.key}`} target="_blank" rel="noreferrer">
                    {i.key}
                  </a>
                ) : (
                  <span className="dash-key">{i.key}</span>
                )}
                <span className="dash-open-summary" title={i.summary}>
                  {i.summary}
                </span>
                <span className="dash-status">{i.status}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="dash-all-done">✓ Every ticket in {row.version} is done.</p>
        )}
        {row.issues.open > 0 && (
          <Link className="dash-view-all" to={`/jira?release=${encodeURIComponent(row.version)}&state=open`}>
            {row.issues.open > open.length
              ? `View all ${formatNumber(row.issues.open)} open tickets →`
              : 'Open them in Jira Tickets →'}
          </Link>
        )}
      </div>
      <BarList title="By status" rows={row.byStatus} tone={(r) => STATUS_TONE[r.category] ?? 'blue'} />
      <BarList title="By issue type" rows={row.byType} />
      <BarList title="By Jira project" rows={row.byProject} tone={() => 'violet'} />
    </div>
  );
}

// 100 only when all are done: 199 of 200 is 99%.
const donePercent = (group) => Math.floor((group.done / group.total) * 100);

function SummaryLine({ label, group, text }) {
  const percent = group.total ? donePercent(group) : 0;
  return (
    <li>
      <strong className="dash-summary-label">{label}</strong>
      <span className="dash-summary-text">{text}</span>
      <span className="dash-bar-track" aria-hidden="true">
        <span className="dash-bar-fill tone-done" style={{ width: `${percent}%` }} />
      </span>
      <span className="dash-summary-percent">{group.total ? `${percent}%` : '—'}</span>
    </li>
  );
}

// The last two lines: how far the selected release is, in words.
function ReleaseSummary({ row }) {
  const { issues, bugs } = row;
  const count = (n, one) => `${formatNumber(n)} ${n === 1 ? one : `${one}s`}`;
  const left = (n) => (n ? `${formatNumber(n)} still open` : 'none left open');
  return (
    <ul className="dash-summary" aria-label={`Summary of ${row.version}`}>
      <SummaryLine
        label="Release progress"
        group={issues}
        text={
          issues.total
            ? `${formatNumber(issues.done)} of ${count(issues.total, 'ticket')} in ${row.version} finished, ${left(issues.open)}.`
            : `No tickets in ${row.version} yet.`
        }
      />
      <SummaryLine
        label="Bug fixes"
        group={bugs}
        text={
          bugs.total
            ? `${formatNumber(bugs.done)} of ${count(bugs.total, 'bug')} in ${row.version} fixed or closed, ${left(bugs.total - bugs.done)}.`
            : `No bugs in ${row.version}.`
        }
      />
    </ul>
  );
}

function ReleasePicker({ rows, row, onPick }) {
  return (
    <label className="field dashboard-release-picker">
      <span>Release</span>
      <select className="input" value={row.version} onChange={(event) => onPick(event.target.value)}>
        {rows.map((r) => (
          <option key={r.version} value={r.version}>
            {r.version} ({branchNames(r)})
          </option>
        ))}
      </select>
    </label>
  );
}

function ReleaseTickets({ row, jiraUrl }) {
  const { product } = useProduct();

  if (!row) {
    return (
      <>
        <TicketCards issues={NO_COUNTS} bugs={NO_COUNTS} />
        <p className="cell-sub dashboard-footnote">
          No release branch is published yet. Publish a version from Import / Export → Draft from a release branch and these
          counts show its Jira issues.
        </p>
      </>
    );
  }
  return (
    <>
      <TicketCards issues={row.issues} bugs={row.bugs} />
      <p className="dash-scope-note">
        <strong>What these count:</strong> the Jira tickets named in commits on {branchNames(row)} (the {row.version}{' '}
        release branch). A ticket that is open in Jira but no commit on this branch names, e.g. work for a later version,
        isn&apos;t here, so Jira&apos;s own totals are higher.{' '}
        <Link to="/jira?release=all&state=open">See every open ticket in Jira Tickets →</Link>
      </p>
      <ReleaseBreakdown row={row} jiraUrl={jiraUrl} />
      {row.clientIssues && (
        <p className="cell-sub dashboard-footnote">Only {product?.label}&apos;s Jira issues are counted (its Jira rules).</p>
      )}
      {/* Only when Bitbucket couldn't be read: the counts are then the issues saved at publishing. */}
      {row.source === 'published' && (
        <p className="cell-sub dashboard-footnote">
          Bitbucket couldn&apos;t be read ({row.bitbucketError}), so these are the Jira issues saved when {row.version} was
          published.
        </p>
      )}
      <ReleaseSummary row={row} />
    </>
  );
}

// Every published release side by side.
function ReleaseBranchTable({ rows }) {
  return (
    <div className="review-table-wrap">
      <table className="data-table">
        <thead>
          <tr>
            <th scope="col">Release</th>
            <th scope="col">Tickets</th>
            <th scope="col">Open</th>
            <th scope="col">Resolved / closed</th>
            <th scope="col">Bugs</th>
            <th scope="col">Resolved / closed bugs</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.version}>
              <td>
                <strong>{row.version}</strong>
                <span className="cell-sub">{branchNames(row)}</span>
              </td>
              <td>{formatNumber(row.issues.total)}</td>
              <td>{formatNumber(row.issues.open)}</td>
              <td>{formatNumber(row.issues.done)}</td>
              <td>{formatNumber(row.bugs.total)}</td>
              <td>{formatNumber(row.bugs.done)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// How many releases are published, and the newest one's open work.
function dashboardStats(data) {
  const rows = data.releaseBranches?.data ?? [];
  const latest = rows[0];
  return [
    { label: 'Releases', value: formatNumber(rows.length), sub: 'published' },
    latest
      ? { label: 'Latest', value: latest.version, sub: `${formatNumber(latest.issues.open)} open tickets` }
      : { label: 'Latest', value: '—', sub: 'none published yet' },
  ];
}

// While the first answer comes: the shape of the page, shining.
function DashboardSkeleton() {
  return (
    <div className="dashboard-skeleton" role="status" aria-live="polite">
      <span className="visually-hidden">Loading live data from Jira</span>
      <section className="dashboard-section">
        <span className="skeleton skeleton-line title" />
        <SkeletonCards count={6} />
      </section>
      <section className="dashboard-section">
        <span className="skeleton skeleton-line title" />
        <SkeletonCards count={2} />
      </section>
    </div>
  );
}

function DashboardPage() {
  // The server answers with its last counts at once (refreshing them in the background); Clear cache & refresh
  // forgets every saved Jira answer and waits for new counts.
  const fresh = useRef(false);
  const dashboard = useApi(() => getDashboard({ fresh: fresh.current }).finally(() => (fresh.current = false)), []);
  const reload = () => {
    fresh.current = true;
    dashboard.reload();
  };
  const [version, setVersion] = useState(null); // null: the newest release
  const releases = dashboard.data?.releaseBranches?.data ?? [];
  const row = releases.find((r) => r.version === version) ?? releases[0];

  return (
    <div className="page dashboard-page">
      <PageIntro title="Dashboard">
        <IntroText stats={dashboard.data && dashboardStats(dashboard.data)}>
          Live Jira ticket counts of the published release branches.
          {dashboard.data?.updatedAt && ` Updated ${formatDateTime(dashboard.data.updatedAt)}.`}
        </IntroText>
      </PageIntro>
      <ApiState state={dashboard} loadingView={<DashboardSkeleton />}>
        {(data) => (
          <>
            <section className="dashboard-section">
              <div className="dashboard-toolbar">
                {row && <ReleasePicker rows={releases} row={row} onPick={setVersion} />}
                <ClearCacheButton onCleared={reload} busy={dashboard.loading} />
              </div>
              <Section section={data.releaseBranches} service="jira">
                {() => <ReleaseTickets row={row} jiraUrl={data.status?.jira?.baseUrl} />}
              </Section>
            </section>

            {releases.length > 1 && (
              <section className="dashboard-section">
                <h2>Published release branches</h2>
                <ReleaseBranchTable rows={releases} />
              </section>
            )}
          </>
        )}
      </ApiState>
    </div>
  );
}

export default DashboardPage;
