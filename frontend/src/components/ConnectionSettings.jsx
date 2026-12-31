import { useEffect, useState } from 'react';
import { ApiState } from './IntegrationUI';
import { useApi } from '../lib/integrationData';
import { getCredentials, revealCredential, saveCredentials } from '../services/integrationsService';
import PasswordInput from './PasswordInput';

const SOURCE_TEXT = { app: 'Saved here', env: 'From .env', null: 'Not set' };

// JIRA_BASE_URL -> jiraBaseUrl, the key the server expects.
const toKey = (name) => name.toLowerCase().replace(/_([a-z])/g, (_, c) => c.toUpperCase());

// Shown in an empty box: what the field is for (the labels stay short so the three columns line up).
const EMPTY_HINT = {
  BITBUCKET_ACCESS_TOKEN: 'Optional: instead of email + API token',
  ANTHROPIC_API_KEY: 'Turns on the AI assistant',
};

const SHOW_SECONDS = 30;

const EyeIcon = ({ off }) => (
  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
    strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z" />
    <circle cx="12" cy="12" r="3" />
    {off && <line x1="3" y1="3" x2="21" y2="21" />}
  </svg>
);

// A saved key: masked, with an eye that shows it in full after the admin re-enters their own password (audited),
// for SHOW_SECONDS. It lives inside the connection <form>, so Enter here must not save the form.
export function SecretValue({ field, busy }) {
  const [asking, setAsking] = useState(false);
  const [password, setPassword] = useState('');
  const [shown, setShown] = useState(null);
  const [error, setError] = useState(null);
  const [checking, setChecking] = useState(false);

  useEffect(() => {
    if (shown === null) return undefined;
    const timer = setTimeout(() => setShown(null), SHOW_SECONDS * 1000);
    return () => clearTimeout(timer);
  }, [shown]);

  const show = async () => {
    if (!password) return;
    setChecking(true);
    setError(null);
    try {
      const { value } = await revealCredential(field.name, password);
      setShown(value);
      setAsking(false);
    } catch (err) {
      setError(err.message);
    } finally {
      setChecking(false);
      setPassword('');
    }
  };

  const eye = () => {
    if (shown !== null) {
      setShown(null);
    } else {
      setAsking((open) => !open);
      setError(null);
    }
  };

  return (
    <>
      <span className={`input secret-masked${shown !== null ? ' secret-shown' : ''}`} aria-label={`${field.label}, saved`}>
        <span className="secret-text">{shown ?? field.masked}</span>
        <button
          type="button"
          className="secret-eye"
          onClick={eye}
          disabled={busy || checking}
          title={shown !== null ? 'Hide' : 'Show the key (asks for your password)'}
          aria-label={shown !== null ? `Hide ${field.label}` : `Show ${field.label}`}
        >
          <EyeIcon off={shown !== null} />
        </button>
      </span>
      {asking && (
        <span className="secret-ask">
          <PasswordInput
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter') {
                event.preventDefault();
                show();
              }
            }}
            placeholder="Your sign-in password, to show it"
            autoComplete="current-password"
            autoFocus
          />
          <button type="button" className="grid-btn grid-btn-primary" onClick={show} disabled={!password || checking}>
            {checking ? '…' : 'Show'}
          </button>
          {error && <span className="form-error">{error}</span>}
        </span>
      )}
      {shown !== null && <span className="cell-sub secret-note">Shown for {SHOW_SECONDS} seconds; viewing is in the audit log.</span>}
    </>
  );
}

function ConnectionForm({ fields, saved, setSaved, onSaved }) {
  const [values, setValues] = useState(() =>
    Object.fromEntries(fields.map((f) => [f.name, f.secret ? '' : (f.value ?? '')]))
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  // Saved secrets being replaced: their masked value turns into an empty box.
  const [editing, setEditing] = useState(() => new Set());
  const startEdit = (name) => setEditing((s) => new Set(s).add(name));
  const cancelEdit = (name) => {
    setEditing((s) => {
      const next = new Set(s);
      next.delete(name);
      return next;
    });
    setValues((v) => ({ ...v, [name]: '' }));
  };
  const remove = (f) => {
    if (window.confirm(`Remove the saved ${f.label}? ${f.label} then comes from .env, if it is set there.`)) {
      send({ [toKey(f.name)]: null });
    }
  };

  const send = async (changes) => {
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      await saveCredentials(changes);
      setSaved(true);
      onSaved();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const submit = (event) => {
    event.preventDefault();
    // Only what changed: a blank token field keeps the saved token.
    const changes = {};
    fields.forEach((f) => {
      const value = values[f.name].trim();
      if (f.secret ? value : value !== (f.value ?? '')) {
        changes[toKey(f.name)] = value;
      }
    });
    if (Object.keys(changes).length) {
      send(changes);
    }
  };

  return (
    <form className="connection-form" onSubmit={submit}>
      {fields.map((f) => (
        <label key={f.name} className="field">
          <span className="connection-label" title={f.label}>
            {f.label} <span className={`connection-source source-${f.source ?? 'none'}`}>{SOURCE_TEXT[f.source]}</span>
          </span>
          {f.secret && f.masked && !editing.has(f.name) ? (
            <span className="secret-row secret-row-wrap">
              <SecretValue field={f} busy={busy} />
              <button type="button" className="grid-btn" onClick={() => startEdit(f.name)} disabled={busy}>
                Edit
              </button>
              {f.source === 'app' ? (
                <button type="button" className="grid-btn grid-btn-danger" onClick={() => remove(f)} disabled={busy}>
                  Remove
                </button>
              ) : (
                <span className="secret-env" title="Set in the server's .env file: change or remove it there, or Edit to save one here instead">
                  .env
                </span>
              )}
            </span>
          ) : (
            <span className="secret-row">
              <input
                className="input"
                type={f.secret ? 'password' : 'text'}
                value={values[f.name]}
                onChange={(event) => setValues((v) => ({ ...v, [f.name]: event.target.value }))}
                placeholder={f.secret && f.masked ? 'Paste the new token' : (EMPTY_HINT[f.name] ?? '')}
                autoComplete="off"
                spellCheck={false}
                autoFocus={editing.has(f.name)}
              />
              {editing.has(f.name) && (
                <button type="button" className="grid-btn" onClick={() => cancelEdit(f.name)} disabled={busy}>
                  Cancel
                </button>
              )}
            </span>
          )}
        </label>
      ))}
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <div className="connection-actions">
        <button type="submit" className="button button-primary" disabled={busy}>
          {busy ? 'Saving…' : 'Save connection settings'}
        </button>
        {saved && <span className="cell-sub">Saved. Use “Refresh and test connections” above to check them.</span>}
      </div>
    </form>
  );
}

// Settings → Integrations: the Jira / Bitbucket accounts and tokens and the AI key. Saved on the server, encrypted; a token is
// never sent to the browser: a saved one shows masked (dots and its last 4 characters), with Edit and Remove. A value saved here replaces the .env value; an empty field falls back to .env.
function ConnectionSettings({ onChange }) {
  const credentials = useApi(() => getCredentials(), []);
  // Kept here: the form starts afresh with the saved values after each save.
  const [saved, setSaved] = useState(false);

  return (
    <ApiState state={credentials} loadingText="Loading connection settings…">
      {(data) => (
        <ConnectionForm
          key={JSON.stringify(data.fields)}
          fields={data.fields.filter((f) => f.name !== 'GITHUB_TOKEN')} // GitHub tokens: GitHubAccounts.jsx
          saved={saved}
          setSaved={setSaved}
          onSaved={() => {
            credentials.reload();
            onChange();
          }}
        />
      )}
    </ApiState>
  );
}

export default ConnectionSettings;
