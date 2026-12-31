import { useState } from 'react';
import ConnectionSettings from './ConnectionSettings';
import GitHubAccounts from './GitHubAccounts';
import { ApiState, HealthPanel } from './IntegrationUI';
import ScopeSettings from './ScopeSettings';
import { useAuth } from '../context/AuthContext';
import { formatDateTime, useApi } from '../lib/integrationData';
import { getIntegrationStatus, refreshIntegrations } from '../services/integrationsService';

// Settings → Integrations: the Jira / Bitbucket / GitHub connection, its health and a cache refresh. Tokens are never sent
// to the browser; the form only shows whether each one is set.
function IntegrationsTab() {
  const { user } = useAuth();
  const status = useApi(() => getIntegrationStatus(), []);
  const [refreshing, setRefreshing] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);

  const refresh = async () => {
    setRefreshing(true);
    setError(null);
    try {
      setResult({ ...(await refreshIntegrations()), at: new Date().toISOString() });
      status.reload();
    } catch (err) {
      setError(err.message);
    } finally {
      setRefreshing(false);
    }
  };

  return (
    <ApiState state={status} loadingText="Loading integration status…">
      {(data) => (
        <>
          <div className="settings-toolbar">
            <p className="settings-hint">
              Jira, Bitbucket and GitHub answers are reused for {Math.round(data.cacheSeconds / 60)} minutes. Refresh to fetch fresh data
              and test the connections now.
            </p>
            <button type="button" className="button button-primary" onClick={refresh} disabled={refreshing}>
              {refreshing ? 'Testing…' : 'Refresh and test connections'}
            </button>
          </div>
          {error && (
            <p className="form-error" role="alert">
              {error}
            </p>
          )}
          {result && (
            <ul className="plain-list integration-checks">
              {Object.entries(result.checks).map(([name, check]) => (
                <li key={name}>
                  <strong>{{ jira: 'Jira', bitbucket: 'Bitbucket', github: 'GitHub' }[name] ?? name}:</strong>{' '}
                  {check.ok
                    ? `connected${check.account ? ` as ${check.account}` : ''}${check.repository ? ` (${check.repository})` : ''}`
                    : check.detail}{' '}
                  <span className="cell-sub">tested {formatDateTime(result.at)}</span>
                </li>
              ))}
            </ul>
          )}

          <HealthPanel status={data} />

          <h3 className="integration-subhead">Jira and Bitbucket connection</h3>
          <p className="settings-hint">
            Saved on the server, encrypted. A saved key shows masked: the eye shows it after you enter your password. Anything left empty here uses the
            value from the server&apos;s <code>.env</code>, if there is one.
          </p>
          {user?.isSuperAdmin ? (
            <>
              <ConnectionSettings onChange={status.reload} />
              <GitHubAccounts onChange={status.reload} />
            </>
          ) : (
            <p className="settings-hint">Only a super admin sees and changes these.</p>
          )}

          <ScopeSettings status={data} onChange={status.reload} />
        </>
      )}
    </ApiState>
  );
}

export default IntegrationsTab;
