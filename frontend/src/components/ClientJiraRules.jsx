import { useState } from 'react';
import { ApiState } from './IntegrationUI';
import { useApi } from '../lib/integrationData';
import { addJiraRules, getJiraRules, importJiraIssues, removeAllJiraIssues, removeJiraRule } from '../services/productService';

const ISSUE_IN_TEXT = /\b[A-Z][A-Z0-9_]{0,49}-[1-9][0-9]{0,9}\b/g;
const SHOWN_ISSUES = 40;

function Chips({ entries, busy, onRemove, emptyText }) {
  if (!entries.length) {
    return <p className="cell-sub">{emptyText}</p>;
  }
  return (
    <ul className="scope-chips">
      {entries.map((entry) => (
        <li key={entry.id} className="scope-chip">
          <span className="mono">{entry.value}</span>
          <button
            type="button"
            className="scope-chip-remove"
            onClick={() => onRemove(entry)}
            disabled={busy}
            aria-label={`Remove ${entry.value}`}
            title="Remove"
          >
            ×
          </button>
        </li>
      ))}
    </ul>
  );
}

// One line: type a value (or several, comma-separated) and add it.
function AddLine({ label, placeholder, busy, onAdd }) {
  const [text, setText] = useState('');
  const submit = async (event) => {
    event.preventDefault();
    const values = text.split(/[,;\n]/).map((v) => v.trim()).filter(Boolean);
    if (values.length && (await onAdd(values))) setText('');
  };
  return (
    <form className="scope-add" onSubmit={submit}>
      <label className="field">
        <span>{label}</span>
        <input className="input" value={text} onChange={(event) => setText(event.target.value)} placeholder={placeholder} />
      </label>
      <button type="submit" className="button button-secondary" disabled={busy || !text.trim()}>
        Add
      </button>
    </form>
  );
}

// A client card's "Which Jira issues are this client's": the client shares its product's repository and release
// branches, so drafts and the automatic sync keep only the issues these rules pick (integrations/client_rules.py).
function ClientJiraRules({ product }) {
  const rules = useApi(() => getJiraRules(product.id), [product.id]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);
  const [pasted, setPasted] = useState('');
  const [showAll, setShowAll] = useState(false);
  const [notAdded, setNotAdded] = useState([]); // rows of the last imported file

  const run = async (call) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    setNotAdded([]);
    try {
      const result = await call();
      rules.reload();
      if (result?.added !== undefined) {
        setNotAdded(result.notAdded ?? []);
        setNotice(`Added ${result.added}${result.skipped ? `, ${result.skipped} already there` : ''}.`);
      }
      return true;
    } catch (err) {
      setError(err.message);
      return false;
    } finally {
      setBusy(false);
    }
  };
  const add = (kind, values, text) => run(() => addJiraRules(product.id, kind, values, text));
  const remove = (entry) => run(() => removeJiraRule(product.id, entry.id));

  const addPasted = async () => {
    if (await add('issue', [], pasted)) setPasted('');
  };
  const importFile = (event) => {
    const file = event.target.files[0];
    event.target.value = '';
    if (file) run(() => importJiraIssues(product.id, file));
  };
  const pastedCount = new Set(pasted.toUpperCase().match(ISSUE_IN_TEXT) ?? []).size;

  return (
    <details className="client-rules">
      <summary>
        <strong>Which Jira issues are {product.name}&apos;s</strong>
        {rules.data && (
          <span className="cell-sub">
            {' '}
            {rules.data.projects.length + rules.data.sources.length + rules.data.issues.length === 0
              ? '· no rules: every issue on the release branch'
              : `· ${rules.data.projects.length} project(s), ${rules.data.sources.length} source client(s), ${rules.data.issues.length} issue(s)`}
          </span>
        )}
      </summary>
      <p className="settings-hint">
        {product.name} shares the release branch of its product, so a draft (Import / Export → Draft from a release
        branch, with {product.name} selected) and the automatic sync keep only the issues picked here. Any one rule is
        enough. Without rules, every issue on the branch is kept.
      </p>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      {notice && <p className="form-success">{notice}</p>}
      <ApiState state={rules} loadingText="Loading the rules…">
        {(data) => {
          const issues = showAll ? data.issues : data.issues.slice(0, SHOWN_ISSUES);
          return (
            <>
              <h5 className="client-rules-head">Whole Jira projects</h5>
              <Chips entries={data.projects} busy={busy} onRemove={remove} emptyText="None" />
              <AddLine label="Jira project key" placeholder="e.g. CT" busy={busy} onAdd={(values) => add('project', values)} />

              <h5 className="client-rules-head">{data.sourceField} values</h5>
              <Chips entries={data.sources} busy={busy} onRemove={remove} emptyText="None" />
              <AddLine
                label={`Issues whose ${data.sourceField} is`}
                placeholder="Exactly as in Jira, e.g. TT- Citi"
                busy={busy}
                onAdd={(values) => add('source', values)}
              />

              <h5 className="client-rules-head">Single issues ({data.issues.length})</h5>
              <p className="cell-sub">
                For tickets in another client&apos;s project: a ticket added here is {product.name}&apos;s and leaves the
                other clients. If both need it, add it to both.
              </p>
              <Chips entries={issues} busy={busy} onRemove={remove} emptyText="None" />
              {data.issues.length > SHOWN_ISSUES && (
                <button type="button" className="button button-ghost" onClick={() => setShowAll(!showAll)}>
                  {showAll ? 'Show fewer' : `Show all ${data.issues.length}`}
                </button>
              )}
              <label className="field">
                <span>Paste issue keys (any text: a list, an email, a Jira export)</span>
                <textarea
                  className="input"
                  rows={3}
                  value={pasted}
                  onChange={(event) => setPasted(event.target.value)}
                  placeholder="ICRM-101, ICRM-102, CT-55 …"
                />
              </label>
              {data.elsewhere.length > 0 && (
                <p className="cell-sub">
                  <strong>Not {product.name}&apos;s</strong>, added to another client:{' '}
                  {data.elsewhere.map((entry) => `${entry.value} (${entry.client})`).join(', ')}
                </p>
              )}
              <div className="client-rules-actions">
                <button type="button" className="button button-secondary" disabled={busy || !pastedCount} onClick={addPasted}>
                  Add {pastedCount || ''} issue{pastedCount === 1 ? '' : 's'}
                </button>
                <label className={`button button-secondary${busy ? ' is-disabled' : ''}`}>
                  {busy ? 'Working…' : 'Import from Excel'}
                  <input type="file" accept=".xlsx,.csv" onChange={importFile} disabled={busy} hidden />
                </label>
                <a href="/samples/jira-ids-sample.xlsx" download>
                  Download sample Excel
                </a>
                {data.issues.length > 0 && (
                  <button
                    type="button"
                    className="button button-ghost"
                    disabled={busy}
                    onClick={() =>
                      window.confirm(`Remove all ${data.issues.length} hand-added issues of ${product.name}?`) &&
                      run(() => removeAllJiraIssues(product.id))
                    }
                  >
                    Remove all issues
                  </button>
                )}
              </div>
              <p className="cell-sub">
                The file has one column, <strong>Jira ID</strong>, with one ID per row. Each is checked in Jira; only the
                ones found are added.
              </p>
              {notAdded.length > 0 && (
                <div className="not-added" role="status">
                  <h5 className="client-rules-head">Not added ({notAdded.length})</h5>
                  <div className="review-table-wrap">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th scope="col">Row</th>
                          <th scope="col">Jira ID</th>
                          <th scope="col">Why</th>
                        </tr>
                      </thead>
                      <tbody>
                        {notAdded.map((entry) => (
                          <tr key={entry.row}>
                            <td>{entry.row}</td>
                            <td className="mono">{entry.value}</td>
                            <td>{entry.reason}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </>
          );
        }}
      </ApiState>
    </details>
  );
}

export default ClientJiraRules;
