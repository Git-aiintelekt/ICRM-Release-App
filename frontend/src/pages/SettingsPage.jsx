import { Fragment, useCallback, useEffect, useState } from 'react';
import { useAuth } from '../context/AuthContext';
import { downloadAuditLogCsv, getAuditLog, getUsers, updateUserAccess } from '../services/adminSettingsService';
import { IntroText, PageIntro } from '../components/PageIntro';
import ArchiveVersions from '../components/ArchiveVersions';
import EmailLogosTab from '../components/EmailLogos';
import IntegrationsTab from '../components/IntegrationsTab';
import MenuTab from '../components/MenuTab';
import ProductsTab from '../components/ProductsTab';
import ServerSettings from '../components/ServerSettings';
import { Spinner } from '../components/Spinner';
import { AccessEditor, AccessSummary } from '../components/UserAccess';
import { useLocation } from '../lib/router';
import { getIntegrationStatus } from '../services/integrationsService';
import { canOpen } from '../lib/areas';
import { AdminAreasEditor } from '../components/AdminAreas';

const ACTION_LABELS = {
  LOGIN: 'Signed in',
  LOGIN_FAILED: 'Failed sign-in',
  REGISTER: 'Created account',
  PASSWORD_RESET_REQUEST: 'Asked for password reset',
  PASSWORD_RESET: 'Reset password',
  JIRA_LIST_VIEW: 'Opened Jira list',
  JIRA_ISSUE_VIEW: 'Viewed Jira issue',
  JIRA_ACCESS_DENIED: 'Jira access denied',
  RELEASE_PUBLISH: 'Published release',
  RELEASE_EDIT: 'Edited release',
  RELEASE_DELETE: 'Deleted release',
  ACCESS_CHANGE: 'Changed access',
  OFBIZ_PACKAGE: 'Generated OFBiz package',
  INTEGRATION_REFRESH: 'Refreshed integrations',
  INTEGRATION_SCOPE: 'Changed integration scope',
  LOGOUT_EVERYWHERE: 'Signed out everywhere',
  PASSWORD_CHANGE: 'Changed password',
  INTEGRATION_SETTINGS: 'Changed connection settings',
  PRODUCT_CHANGE: 'Changed products',
};

const ACTION_FILTERS = [
  { value: '', label: 'All activity' },
  { value: 'JIRA', label: 'Jira views' },
  { value: 'JIRA_ISSUE_VIEW', label: 'Jira issues viewed' },
  { value: 'JIRA_ACCESS_DENIED', label: 'Jira access denied' },
  { value: 'LOGIN', label: 'Sign-ins' },
  { value: 'LOGIN_FAILED', label: 'Failed sign-ins' },
  { value: 'REGISTER', label: 'New accounts' },
  { value: 'PASSWORD_RESET_REQUEST', label: 'Password reset requests' },
  { value: 'PASSWORD_RESET', label: 'Password resets' },
  { value: 'ACCESS_CHANGE', label: 'Access changes' },
  { value: 'RELEASE_PUBLISH', label: 'Release uploads' },
  { value: 'RELEASE_EDIT', label: 'Release edits' },
  { value: 'RELEASE_DELETE', label: 'Deleted releases' },
  { value: 'OFBIZ_PACKAGE', label: 'OFBiz packages' },
  { value: 'INTEGRATION_REFRESH', label: 'Integration refreshes' },
  { value: 'INTEGRATION_SCOPE', label: 'Integration scope changes' },
  { value: 'LOGOUT_EVERYWHERE', label: 'Signed out everywhere' },
  { value: 'PASSWORD_CHANGE', label: 'Password changes' },
  { value: 'INTEGRATION_SETTINGS', label: 'Connection settings changes' },
  { value: 'PRODUCT_CHANGE', label: 'Product changes' },
];

const ROLES = [
  { value: 'superadmin', label: 'Super admin' },
  { value: 'admin', label: 'Admin' },
  { value: 'jira', label: 'Jira viewer' },
  { value: 'user', label: 'User' },
];

const PAGE_SIZE = 50;

function formatDateTime(value) {
  if (!value) {
    return '—';
  }
  return new Date(value).toLocaleString('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
}

function Toggle({ checked, disabled, label, onChange }) {
  return (
    <label className={disabled ? 'toggle toggle-disabled' : 'toggle'}>
      <input
        type="checkbox"
        role="switch"
        checked={checked}
        disabled={disabled}
        aria-label={label}
        onChange={(event) => onChange(event.target.checked)}
      />
      <span className="toggle-track" aria-hidden="true" />
    </label>
  );
}

function UsersTab() {
  const { user: me } = useAuth();
  const [users, setUsers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [savingId, setSavingId] = useState(null);
  const [query, setQuery] = useState('');
  const [configuring, setConfiguring] = useState(null); // the user whose products are being chosen
  const [projectKeys, setProjectKeys] = useState([]);

  useEffect(() => {
    getIntegrationStatus()
      .then((status) => setProjectKeys(status.jira.projectKeys ?? []))
      .catch(() => null); // without the list, products can still be assigned
    getUsers()
      .then(setUsers)
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, []);

  const change = async (target, changes) => {
    setError(null);
    setSavingId(target.id);
    try {
      const updated = await updateUserAccess(target.id, changes);
      setUsers((current) => current.map((u) => (u.id === updated.id ? updated : u)));
    } catch (err) {
      setError(err.message);
    } finally {
      setSavingId(null);
    }
  };

  const q = query.trim().toLowerCase();
  const visible = users.filter(
    (u) =>
      !q ||
      u.username.includes(q) ||
      (u.email ?? '').includes(q) ||
      (u.displayName ?? '').toLowerCase().includes(q)
  );

  if (loading) {
    return <Spinner label="Loading users" />;
  }

  return (
    <>
      <div className="settings-toolbar">
        <input
          type="search" autoComplete="off"
          className="input search-input"
          placeholder="Search name or email…"
          aria-label="Search users"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
        <p className="settings-hint">
          <strong>Super admin:</strong> everything. <strong>Admin:</strong> writes, edits and emails release notes, but doesn&apos;t approve them, and
          opens the menus and Settings tabs chosen under <strong>Can see</strong>. <strong>User:</strong> reads release notes. <strong>Jira viewer:</strong> also sees the Jira and
          repository pages. Users and Jira viewers see only the products and clients chosen under <strong>Can see</strong>.
        </p>
      </div>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <div className="review-table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th scope="col">User</th>
              <th scope="col">Last sign-in</th>
              <th scope="col">Jira issues viewed</th>
              <th scope="col">Role</th>
              <th scope="col">Can see</th>
              <th scope="col">Enabled</th>
            </tr>
          </thead>
          <tbody>
            {visible.map((u) => {
              const isMe = u.id === me.id;
              const busy = savingId === u.id;
              // An admin with this tab manages users and Jira viewers; admins are a super admin's.
              const locked = !me.isSuperAdmin && (u.role === 'admin' || u.role === 'superadmin');
              return (
                <Fragment key={u.id}>
                <tr className={u.isEnabled ? undefined : 'row-muted'}>
                  <td>
                    <div className="user-cell">
                      <span className="user-name">
                        {u.displayName || u.username}
                        {isMe && <span className="you-badge">You</span>}
                      </span>
                      <span className="user-login">{u.email ?? `${u.username} (no email set)`}</span>
                    </div>
                  </td>
                  <td>{formatDateTime(u.lastLoginAt)}</td>
                  <td>
                    {u.jiraViewCount > 0 ? (
                      <>
                        {u.jiraViewCount}
                        <span className="cell-sub">last {formatDateTime(u.lastJiraViewAt)}</span>
                      </>
                    ) : (
                      '—'
                    )}
                  </td>
                  <td>
                    <select
                      className="input role-select"
                      value={u.role}
                      disabled={busy || isMe || locked}
                      aria-label={`Role of ${u.username}`}
                      onChange={(event) => change(u, { role: event.target.value })}
                    >
                      {ROLES.filter((role) => me.isSuperAdmin || locked || role.value === 'jira' || role.value === 'user').map((role) => (
                        <option key={role.value} value={role.value}>
                          {role.label}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td>
                    <AccessSummary
                      user={u}
                      open={configuring === u.id}
                      canConfigure={me.isSuperAdmin}
                      onToggle={() => setConfiguring(configuring === u.id ? null : u.id)}
                    />
                  </td>
                  <td>
                    <Toggle
                      checked={u.isEnabled}
                      disabled={busy || isMe || locked}
                      label={`Account enabled for ${u.username}`}
                      onChange={(value) => change(u, { isEnabled: value })}
                    />
                  </td>
                </tr>
                {configuring === u.id && u.role === 'admin' && me.isSuperAdmin && (
                  <tr>
                    <td colSpan={6}>
                      <AdminAreasEditor
                        user={u}
                        onCancel={() => setConfiguring(null)}
                        onSaved={(updated) => {
                          setUsers((current) => current.map((x) => (x.id === updated.id ? updated : x)));
                          setConfiguring(null);
                        }}
                      />
                    </td>
                  </tr>
                )}
                {configuring === u.id && (u.role === 'user' || u.role === 'jira') && (
                  <tr>
                    <td colSpan={6}>
                      <AccessEditor
                        user={u}
                        projectKeys={projectKeys}
                        onCancel={() => setConfiguring(null)}
                        onSaved={(updated) => {
                          setUsers((current) => current.map((x) => (x.id === updated.id ? updated : x)));
                          setConfiguring(null);
                        }}
                      />
                    </td>
                  </tr>
                )}
                </Fragment>
              );
            })}
            {visible.length === 0 && (
              <tr>
                <td colSpan={6} className="empty-cell">
                  No users match your search.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </>
  );
}

// Also the Audit Logs page (/audit); /settings#audit keeps working as before.
export function AuditTab() {
  const [filters, setFilters] = useState({ action: '', username: '', from: '', to: '' });
  const [entries, setEntries] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [exporting, setExporting] = useState(false);

  const load = useCallback(
    (offset) => {
      setLoading(true);
      setError(null);
      getAuditLog({ ...filters, username: filters.username.trim(), limit: PAGE_SIZE, offset })
        .then((page) => {
          setTotal(page.total);
          setEntries((current) => (offset === 0 ? page.entries : [...current, ...page.entries]));
        })
        .catch((err) => setError(err.message))
        .finally(() => setLoading(false));
    },
    [filters]
  );

  useEffect(() => {
    const timer = setTimeout(() => load(0), 250);
    return () => clearTimeout(timer);
  }, [load]);

  const setFilter = (key) => (event) => setFilters((current) => ({ ...current, [key]: event.target.value }));

  return (
    <>
      <div className="audit-filters">
        <label className="field">
          <span>Activity</span>
          <select className="input" value={filters.action} onChange={setFilter('action')}>
            {ACTION_FILTERS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>User</span>
          <input className="input" type="search" autoComplete="off" placeholder="Any email or user" value={filters.username} onChange={setFilter('username')} />
        </label>
        <label className="field">
          <span>From</span>
          <input className="input" type="date" value={filters.from} onChange={setFilter('from')} />
        </label>
        <label className="field">
          <span>To</span>
          <input className="input" type="date" value={filters.to} onChange={setFilter('to')} />
        </label>
      </div>

      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <div className="audit-summary">
        <p className="settings-hint">
          {total} {total === 1 ? 'event' : 'events'}
        </p>
        <button
          type="button"
          className="button button-secondary"
          disabled={exporting || total === 0}
          onClick={() => {
            setExporting(true);
            setError(null);
            downloadAuditLogCsv({ ...filters, username: filters.username.trim() })
              .catch((err) => setError(err.message))
              .finally(() => setExporting(false));
          }}
        >
          {exporting ? 'Preparing…' : 'Download CSV'}
        </button>
      </div>

      <div className="review-table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th scope="col">When</th>
              <th scope="col">User</th>
              <th scope="col">Activity</th>
              <th scope="col">Details</th>
              <th scope="col">IP address</th>
            </tr>
          </thead>
          <tbody>
            {entries.map((entry) => (
              <tr key={entry.id}>
                <td className="nowrap">{formatDateTime(entry.createdAt)}</td>
                <td>{entry.username ?? '—'}</td>
                <td>
                  <span className={`audit-action audit-${entry.action.toLowerCase()}`}>
                    {ACTION_LABELS[entry.action] ?? entry.action}
                  </span>
                </td>
                <td>
                  {entry.target && <span className="audit-target">{entry.target}</span>}
                  {entry.details && <span className="cell-sub">{entry.details}</span>}
                  {!entry.target && !entry.details && '—'}
                </td>
                <td className="mono nowrap" title={entry.userAgent ?? undefined}>
                  {entry.ipAddress ?? '—'}
                </td>
              </tr>
            ))}
            {!loading && entries.length === 0 && (
              <tr>
                <td colSpan={5} className="empty-cell">
                  No activity matches these filters.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {loading && <Spinner label="Loading activity" />}
      {!loading && entries.length < total && (
        <div className="load-more">
          <button type="button" className="button button-secondary" onClick={() => load(entries.length)}>
            Load more
          </button>
        </div>
      )}
    </>
  );
}

const TABS = [
  { id: 'users', label: 'Users & access' },
  { id: 'audit', label: 'Audit log' },
  { id: 'products', label: 'Products' },
  { id: 'integrations', label: 'Integrations' },
  { id: 'archive', label: 'Archive versions', area: 'integrations' }, // comes with the Integrations tab
  { id: 'menu', label: 'Menu' },
  { id: 'logos', label: 'Email logos' },
  { id: 'server', label: 'Server settings' },
];
// Admins open only the tabs a super admin gave them; the server refuses them the rest too.
const tabsOf = (user) => TABS.filter((item) => canOpen(user, item.area ?? item.id));

const tabFromHash = (hash, tabs) => (tabs.find((item) => item.id === hash.slice(1)) ?? tabs[0]).id;

function SettingsPage() {
  const { hash } = useLocation();
  const { user } = useAuth();
  const tabs = tabsOf(user);
  const [tab, setTab] = useState(() => tabFromHash(hash, tabs));
  // Follow links to another tab while already on this page (e.g. /settings#integrations).
  const [seenHash, setSeenHash] = useState(hash);
  if (hash !== seenHash) {
    setSeenHash(hash);
    setTab(tabFromHash(hash, tabs));
  }

  const selectTab = (id) => {
    setTab(id);
    window.history.replaceState(null, '', id === tabs[0].id ? window.location.pathname : `#${id}`);
  };

  return (
    <div className="page settings-page">
      <PageIntro title="Settings">
        <IntroText>
          {user?.isSuperAdmin
            ? 'Choose each user\'s role and which products and clients they see, review who signed in and what they opened, manage products and clients, check the Jira, Bitbucket and GitHub connections, archive old versions, choose which pages the menu shows, and keep the logos for emails.'
            : 'The settings a super admin gave you. For another tab, ask a super admin (Users & access).'}
        </IntroText>
      </PageIntro>
      <div className="tabs" role="tablist" aria-label="Settings sections">
        {tabs.map((item) => (
          <button
            key={item.id}
            type="button"
            role="tab"
            id={`tab-${item.id}`}
            aria-selected={tab === item.id}
            aria-controls={`panel-${item.id}`}
            className={tab === item.id ? 'tab active' : 'tab'}
            onClick={() => selectTab(item.id)}
          >
            {item.label}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} className="tab-panel">
        {tab === 'users' && <UsersTab />}
        {tab === 'audit' && <AuditTab />}
        {tab === 'products' && <ProductsTab />}
        {tab === 'integrations' && <IntegrationsTab />}
        {tab === 'archive' && <ArchiveVersions />}
        {tab === 'menu' && <MenuTab />}
        {tab === 'logos' && <EmailLogosTab />}
        {tab === 'server' && <ServerSettings />}
      </div>
    </div>
  );
}

export default SettingsPage;
