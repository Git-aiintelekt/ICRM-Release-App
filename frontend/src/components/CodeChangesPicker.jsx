import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import CodeChanges from './CodeChanges';

const MAX_KEYS = 30; // releases/api.py MAX_CODE_KEYS

// Email / download: the Jira issues whose changed files are attached to the email. value and onSave: { keys, lines }.
export default function CodeChangesPicker({ release, value, onSave, onClose }) {
  const [keys, setKeys] = useState(value.keys);
  const [lines, setLines] = useState(value.lines);
  const [query, setQuery] = useState('');
  const [viewing, setViewing] = useState(null);
  const issues = [...new Map(release.items.filter((i) => i.approved && i.jiraId).map((i) => [i.jiraId.toUpperCase(), i])).entries()];
  const q = query.trim().toLowerCase();
  const shown = issues.filter(([key, item]) => !q || key.toLowerCase().includes(q) || item.title.toLowerCase().includes(q));
  const toggle = (key) => setKeys((now) => (now.includes(key) ? now.filter((k) => k !== key) : [...now, key]));

  useEffect(() => {
    const onEsc = (event) => event.key === 'Escape' && onClose();
    window.addEventListener('keydown', onEsc);
    return () => window.removeEventListener('keydown', onEsc);
  }, [onClose]);

  return createPortal(
    <div className="modal-backdrop">
      <div className="modal modal-wide" role="dialog" aria-modal="true" aria-labelledby="code-picker-title">
        <div className="modal-head">
          <h3 id="code-picker-title">Attach code changes</h3>
          <button type="button" className="modal-close" onClick={onClose} aria-label="Close">
            ×
          </button>
        </div>
        <div className="modal-body">
          <fieldset className="code-picker-kind">
            <legend>What to attach, as one Word document</legend>
            <label>
              <input type="radio" name="code-lines" checked={lines} onChange={() => setLines(true)} /> Files with their source code (for developers)
            </label>
            <label>
              <input type="radio" name="code-lines" checked={!lines} onChange={() => setLines(false)} /> List of files only
            </label>
          </fieldset>
          <p className="cell-sub">
            {lines
              ? 'People who get the email will see source code. Possible passwords and keys are hidden, but check the document before it goes to a client.'
              : 'People who get the email will see file names and how many lines changed, not the code.'}
          </p>
          <input
            className="input"
            type="search"
            autoComplete="off"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search Jira number or title…"
            aria-label="Search Jira issues"
          />
          <ul className="code-picker-list">
            {shown.map(([key, item]) => (
              <li key={key}>
                <label>
                  <input type="checkbox" checked={keys.includes(key)} onChange={() => toggle(key)} disabled={!keys.includes(key) && keys.length >= MAX_KEYS} />
                  <span className="code-picker-key">{key}</span>
                  <span>{item.title}</span>
                </label>
                <button type="button" className="edit-chip" onClick={() => setViewing([key, item])} aria-label={`View files of ${key}`}>
                  View files
                </button>
              </li>
            ))}
            {!shown.length && <li>{issues.length ? 'No Jira issue matches.' : 'No approved change has a Jira number.'}</li>}
          </ul>
        </div>
        <div className="modal-foot code-changes-foot">
          <span className="cell-sub">
            {keys.length} chosen (at most {MAX_KEYS})
          </span>
          <button type="button" className="button button-secondary" onClick={onClose}>
            Cancel
          </button>
          <button type="button" className="button button-primary" onClick={() => onSave({ keys, lines })} disabled={!keys.length && !value.keys.length}>
            {keys.length || !value.keys.length ? 'Attach' : 'Remove'}
          </button>
        </div>
      </div>
      {viewing && <CodeChanges releaseId={release.id} jiraId={viewing[0]} title={viewing[1].title} onClose={() => setViewing(null)} />}
    </div>,
    document.body
  );
}
