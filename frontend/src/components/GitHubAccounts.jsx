import { useRef, useState } from 'react';
import { SecretValue } from './ConnectionSettings';
import { ApiState } from './IntegrationUI';
import { useApi } from '../lib/integrationData';
import { addGitHubAccount, getGitHubAccounts, removeGitHubAccount, saveCredentials } from '../services/integrationsService';

// Settings → Integrations: every GitHub token. One token reads one owner's repositories, so each owner has its own; the main one
// (GITHUB_TOKEN, the first the app had) is used for the owners without.
function GitHubAccounts({ onChange }) {
  const accounts = useApi(() => getGitHubAccounts(), []);
  const [repository, setRepository] = useState('');
  const [token, setToken] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [connected, setConnected] = useState(null);
  const tokenInput = useRef(null);

  const run = async (action) => {
    setBusy(true);
    setError(null);
    setConnected(null);
    try {
      await action();
      accounts.reload();
      onChange();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const connect = (event) => {
    event.preventDefault();
    run(async () => {
      const result = await addGitHubAccount(repository.trim(), token.trim());
      setConnected(result.repository);
      setRepository('');
      setToken('');
    });
  };

  const isMain = (account) => account.name === 'GITHUB_TOKEN';
  // A new token goes into the form below, with the repository it is tried on.
  const edit = (account) => {
    setRepository(`https://github.com/${account.repositories[0] ?? `${account.owner ?? ''}/`}`);
    setToken('');
    setError(null);
    setConnected(null);
    tokenInput.current?.focus();
  };

  const remove = (account) => {
    const effect = account.repositories.length ? ` ${account.repositories.join(', ')} can't be read until it is connected again.` : '';
    if (window.confirm(`Remove the GitHub token${account.owner ? ` of ${account.owner}` : ''}?${effect}`)) {
      run(() => (isMain(account) ? saveCredentials({ githubToken: null }) : removeGitHubAccount(account.owner)));
    }
  };

  return (
    <>
      <h3 className="integration-subhead">GitHub accounts</h3>
      <p className="settings-hint">
        One token for each GitHub organisation or person whose repositories you use. To add one, or replace a token, enter a repository
        and the token below: it is saved once it can read that repository.
      </p>
      <ApiState state={accounts} loadingText="Loading GitHub accounts…">
        {(data) =>
          data.accounts.length > 0 && (
            <ul className="github-accounts">
              {data.accounts.map((account) => (
                <li key={account.name}>
                  <span className="github-owner">
                    <strong>{account.owner ?? 'Main token'}</strong>
                    <span className="cell-sub">
                      {account.repositories.join(', ') ||
                        (isMain(account) ? 'Not used now: every owner has a token of its own' : 'No repository linked yet')}
                    </span>
                  </span>
                  <SecretValue field={{ name: account.name, label: `GitHub token of ${account.owner ?? 'the app'}`, masked: account.masked }} busy={busy} />
                  <button type="button" className="grid-btn" onClick={() => edit(account)} disabled={busy}>
                    Edit
                  </button>
                  {account.source === 'app' ? (
                    <button type="button" className="grid-btn grid-btn-danger" onClick={() => remove(account)} disabled={busy}>
                      Remove
                    </button>
                  ) : (
                    <span className="secret-env" title="Set in the server's .env file: remove it there">
                      .env
                    </span>
                  )}
                </li>
              ))}
            </ul>
          )
        }
      </ApiState>
      <form className="connection-form" onSubmit={connect}>
        <label className="field">
          <span className="connection-label">Repository address</span>
          <input
            className="input"
            value={repository}
            onChange={(event) => setRepository(event.target.value)}
            placeholder="https://github.com/owner/repository"
            spellCheck={false}
            required
          />
        </label>
        <label className="field">
          <span className="connection-label">Token</span>
          <input
            className="input"
            ref={tokenInput}
            type="password"
            value={token}
            onChange={(event) => setToken(event.target.value)}
            placeholder="Paste the token"
            autoComplete="off"
            required
          />
        </label>
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        <div className="connection-actions">
          <button type="submit" className="button button-primary" disabled={busy}>
            {busy ? 'Checking…' : 'Connect'}
          </button>
          {connected && (
            <span className="form-success" role="status">
              Connected. Next: add {connected} to a product on Settings → Products.
            </span>
          )}
        </div>
      </form>
    </>
  );
}

export default GitHubAccounts;
