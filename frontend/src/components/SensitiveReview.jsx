import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { useProduct } from '../context/ProductContext';
import { markItemSafe } from '../services/adminReleaseEditService';
import { ItemEditor } from './ReleaseEditors';
import { MoreInJira } from './ReleaseEntry';

// The text with every finding highlighted.
function Marked({ text, findings }) {
  const values = findings.map((f) => f.text).sort((a, b) => b.length - a.length);
  const pattern = new RegExp(`(${values.map((v) => v.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})`);
  return text.split(pattern).map((piece, index) => (index % 2 ? <mark key={index}>{piece}</mark> : piece));
}

// One hidden change, with what was found marked. pageLink: its address on the one-by-one page (from the popup only).
export function HiddenChange({ release, item, onSaved, pageLink }) {
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const kinds = [...new Set(item.sensitive.map((f) => f.kind))];

  const mark = async (safe) => {
    if (safe && !window.confirm(`Show ${item.jiraId ?? 'this change'} to everyone, with this text as it is?`)) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      onSaved(await markItemSafe(item.id, safe));
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  if (editing) {
    return <ItemEditor releaseId={release.id} item={item} onSaved={onSaved} onClose={() => setEditing(false)} />;
  }
  return (
    <>
      <div className="sensitive-head">
        {item.jiraId && <span className="jira-chip jira-chip-plain">{item.jiraId}</span>}
        <span className="cell-sub">Version {release.version}</span>
        {kinds.map((kind) => (
          <span key={kind} className="sensitive-kind">
            {kind}
          </span>
        ))}
      </div>
      <p className="note-title">
        <Marked text={item.title} findings={item.sensitive} />
      </p>
      {item.description && (
        <p className="sensitive-text">
          <Marked text={item.description} findings={item.sensitive} />
        </p>
      )}
      <MoreInJira item={item} link />
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <div className="sensitive-actions">
        <button type="button" className="button button-primary" onClick={() => setEditing(true)} disabled={busy}>
          Edit text
        </button>
        <button type="button" className="button button-secondary" onClick={() => mark(true)} disabled={busy}>
          It&apos;s safe, show it
        </button>
        {pageLink && (
          <a className="link-button sensitive-open" href={pageLink} target="_blank" rel="noreferrer">
            Open in new page ↗
          </a>
        )}
      </div>
    </>
  );
}

// Admins: the changes hidden because their text looks sensitive, as a button with their number and a popup to check them.
export default function SensitiveReview({ releases, onSaved }) {
  const { product } = useProduct();
  const [open, setOpen] = useState(false);
  const entries = releases.flatMap((release) => release.items.map((item) => ({ release, item })));
  const hidden = entries.filter(({ item }) => item.sensitive?.length > 0);
  const safe = entries.filter(({ item }) => item.markedSafe);
  const [error, setError] = useState(null);
  // The new tab opens on this product or client, whatever another tab picked last.
  const page = `/sensitive${product ? `?product=${product.id}` : ''}`;

  useEffect(() => {
    if (!open) {
      return undefined;
    }
    const onEsc = (event) => event.key === 'Escape' && setOpen(false);
    window.addEventListener('keydown', onEsc);
    return () => window.removeEventListener('keydown', onEsc);
  }, [open]);

  const hideAgain = async (item) => {
    setError(null);
    try {
      onSaved(await markItemSafe(item.id, false));
    } catch (err) {
      setError(err.message);
    }
  };

  if (hidden.length === 0 && safe.length === 0) {
    return null;
  }
  return (
    <>
      <button
        type="button"
        className={hidden.length ? 'button hero-action sensitive-button' : 'button button-secondary hero-action'}
        onClick={() => setOpen(true)}
        title="Changes hidden because their text may hold passwords, server addresses or customers' details"
      >
        {hidden.length ? (
          <>
            <span aria-hidden="true">⚠</span> Sensitive info <span className="sensitive-count">{hidden.length}</span>
          </>
        ) : (
          'Sensitive info: all checked'
        )}
      </button>
      {open &&
        createPortal(
          <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && setOpen(false)}>
            <div className="modal sensitive-modal" role="dialog" aria-modal="true" aria-labelledby="sensitive-title">
              <div className="modal-head">
                <h3 id="sensitive-title">Sensitive information to check ({hidden.length})</h3>
                {hidden.length > 0 && (
                  <a className="button button-primary sensitive-open" href={page} target="_blank" rel="noreferrer">
                    Open in new page, one by one ↗
                  </a>
                )}
                <button type="button" className="modal-close" onClick={() => setOpen(false)} aria-label="Close" autoFocus>
                  ×
                </button>
              </div>
              <div className="modal-body">
                <p className="field-hint">
                  {hidden.length
                    ? 'These changes are hidden from everyone, and left out of the Word document and the email. Remove the marked text, or show the change if it is safe.'
                    : 'Nothing left to check.'}
                </p>
                <ul className="sensitive-list">
                  {hidden.map(({ release, item }) => (
                    <li key={item.id}>
                      <HiddenChange
                        release={release}
                        item={item}
                        onSaved={onSaved}
                        pageLink={`${page}${product ? '&' : '?'}item=${item.id}`}
                      />
                    </li>
                  ))}
                </ul>
                {error && (
                  <p className="form-error" role="alert">
                    {error}
                  </p>
                )}
                {safe.length > 0 && (
                  <details className="sensitive-safe">
                    <summary>Marked as safe ({safe.length})</summary>
                    <ul>
                      {safe.map(({ release, item }) => (
                        <li key={item.id}>
                          <span>
                            {item.jiraId && <strong>{item.jiraId} </strong>}
                            {item.title} <span className="cell-sub">{release.version}</span>
                          </span>
                          <button type="button" className="edit-chip" onClick={() => hideAgain(item)}>
                            Hide again
                          </button>
                        </li>
                      ))}
                    </ul>
                  </details>
                )}
              </div>
            </div>
          </div>,
          document.body
        )}
    </>
  );
}
