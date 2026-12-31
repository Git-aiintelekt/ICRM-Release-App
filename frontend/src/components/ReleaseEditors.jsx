import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { MEDIA_ACCEPT, MEDIA_HINT, formatSize, isMedia, mediaProblem } from '../lib/uploadLimits';
import { useProduct } from '../context/ProductContext';
import { writeEmailMessage, writeReleaseSummary } from '../services/aiService';
import CodeChangesPicker from './CodeChangesPicker';
import AiButton from './AiButton';
import { CATEGORIES, CATEGORY_ORDER, CSV_TEMPLATE_URL } from '../lib/releaseFormat';
import * as edit from '../services/adminReleaseEditService';
import { LogoPicker } from './EmailLogos';
import EmailPreview from './EmailPreview';
import ScreenshotMedia from './ScreenshotMedia';

const toLines = (text) =>
  text
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean);

// Runs a save call, reporting errors inline; returns true on success.
function useSaver(onSaved) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const run = async (call) => {
    setBusy(true);
    setError(null);
    try {
      const result = await call();
      if (result) {
        onSaved(result);
      }
      return true;
    } catch (err) {
      setError(err.message);
      return false;
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, run };
}

export function ReleaseDetailsEditor({ release, canDelete, onSaved, onDeleted, onClose }) {
  const [form, setForm] = useState({
    status: release.status,
    plannedLabel: release.plannedLabel ?? '',
    releaseDate: release.releaseDate,
    summary: release.description ?? '',
    highlights: release.highlights.join('\n'),
    knownIssues: release.knownIssues.join('\n'),
    upgradeNotes: release.upgradeNotes.join('\n'),
  });
  const { busy, error, run } = useSaver(onSaved);
  const set = (key) => (event) =>
    setForm((current) => ({ ...current, [key]: event.target.type === 'checkbox' ? event.target.checked : event.target.value }));

  const save = async (event) => {
    event.preventDefault();
    const ok = await run(() =>
      edit.updateRelease(release.id, {
        status: form.status,
        plannedLabel: form.status === 'UPCOMING' ? form.plannedLabel : null,
        releaseDate: form.releaseDate,
        summary: form.summary,
        highlights: toLines(form.highlights),
        knownIssues: toLines(form.knownIssues),
        upgradeNotes: toLines(form.upgradeNotes),
      })
    );
    if (ok) {
      onClose();
    }
  };

  const remove = async () => {
    const answer = window.prompt(
      `Delete version ${release.version} and all ${release.items.length} of its changes and screenshots? This can't be undone.\n\nType the version number to confirm:`
    );
    if (answer?.trim() !== release.version) {
      return;
    }
    const ok = await run(() => edit.deleteRelease(release.id).then(() => null));
    if (ok) {
      onDeleted(release.id);
    }
  };

  return (
    <form className="edit-panel" onSubmit={save}>
      <div className="review-meta review-meta-wide">
        <label className="field">
          <span>Status</span>
          <select className="input" value={form.status} onChange={set('status')}>
            <option value="RELEASED">Released</option>
            <option value="UPCOMING">Coming soon</option>
          </select>
        </label>
        {form.status === 'UPCOMING' && (
          <label className="field">
            <span>Planned for</span>
            <input className="input" value={form.plannedLabel} onChange={set('plannedLabel')} placeholder="October 2026" maxLength={100} />
          </label>
        )}
        <label className="field">
          <span>{form.status === 'UPCOMING' ? 'Expected date' : 'Release date'}</span>
          <input className="input" type="date" value={form.releaseDate} onChange={set('releaseDate')} required />
        </label>
        <label className="field field-wide">
          <span className="label-with-action">
            Summary
            <AiButton
              label="Write summary & highlights"
              confirmReplace={form.summary.trim() || form.highlights.trim() ? 'Replace the summary and highlights with an AI draft?' : null}
              write={async () => {
                const result = await writeReleaseSummary({ releaseId: release.id });
                setForm((current) => ({ ...current, summary: result.summary, highlights: result.highlights.join('\n') }));
              }}
            />
          </span>
          <textarea className="input" rows={3} value={form.summary} onChange={set('summary')} maxLength={1000} />
        </label>
      </div>
      <div className="review-meta review-meta-three">
        <label className="field">
          <span>Highlights (one per line)</span>
          <textarea className="input" rows={4} value={form.highlights} onChange={set('highlights')} />
        </label>
        <label className="field">
          <span>Known issues (one per line)</span>
          <textarea className="input" rows={4} value={form.knownIssues} onChange={set('knownIssues')} />
        </label>
        <label className="field">
          <span>Upgrade notes (one per line)</span>
          <textarea className="input" rows={4} value={form.upgradeNotes} onChange={set('upgradeNotes')} />
        </label>
      </div>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <div className="edit-actions">
        {canDelete && (
          <button type="button" className="button button-danger-ghost" onClick={remove} disabled={busy}>
          Delete version
        </button>
        )}
        <span className="edit-actions-spacer" />
        <button type="button" className="button button-ghost" onClick={onClose} disabled={busy}>
          Cancel
        </button>
        <button type="submit" className="button button-primary" disabled={busy}>
          {busy ? 'Saving…' : 'Save details'}
        </button>
      </div>
    </form>
  );
}

export function ScreenshotManager({ releaseId, itemId, images, onSaved, label }) {
  const fileRef = useRef(null);
  const [captions, setCaptions] = useState({});
  const [newCaption, setNewCaption] = useState('');
  const { busy, error, run } = useSaver(onSaved);

  const upload = async (file) => {
    const ok = await run(async () => {
      const problem = mediaProblem(file);
      if (problem) throw new Error(problem);
      return edit.addImage(releaseId, file, { caption: newCaption, itemId });
    });
    if (ok) {
      setNewCaption('');
    }
  };

  return (
    <div className="screenshot-manager">
      {images.length > 0 && (
        <div className="image-strip">
          {images.map((image) => {
            const caption = captions[image.id] ?? image.caption ?? '';
            const dirty = caption !== (image.caption ?? '');
            return (
              <figure key={image.id} className="image-edit">
                <ScreenshotMedia image={image} className="image-edit-video" />
                <input
                  className="input input-subtle"
                  value={caption}
                  placeholder="Caption (optional)"
                  aria-label="Screenshot caption"
                  maxLength={255}
                  onChange={(event) => setCaptions((c) => ({ ...c, [image.id]: event.target.value }))}
                />
                {dirty && (
                  <button
                    type="button"
                    className="link-button"
                    disabled={busy}
                    onClick={() => run(() => edit.updateImageCaption(image.id, caption))}
                  >
                    Save caption
                  </button>
                )}
                <button
                  type="button"
                  className="icon-button image-remove"
                  aria-label="Remove screenshot"
                  disabled={busy}
                  onClick={() => window.confirm('Remove this screenshot?') && run(() => edit.deleteImage(image.id))}
                >
                  ×
                </button>
              </figure>
            );
          })}
        </div>
      )}
      <div className="screenshot-add">
        <input
          className="input input-subtle"
          value={newCaption}
          placeholder="Caption for a new screenshot or video (optional)"
          aria-label="Caption for new screenshot"
          maxLength={255}
          onChange={(event) => setNewCaption(event.target.value)}
        />
        <button type="button" className="button button-secondary" disabled={busy} onClick={() => fileRef.current?.click()}>
          {busy ? 'Uploading…' : label}
        </button>
        <span className="cell-sub">{MEDIA_HINT}</span>
        <input
          ref={fileRef}
          type="file"
          accept={MEDIA_ACCEPT}
          hidden
          onChange={(event) => {
            const file = event.target.files?.[0];
            event.target.value = '';
            if (file) {
              upload(file);
            }
          }}
        />
      </div>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

export function ItemEditor({ releaseId, item, onSaved, onClose }) {
  const isNew = !item;
  const [form, setForm] = useState({
    category: item?.category ?? 'NEW_FEATURE',
    jiraId: item?.jiraId ?? '',
    title: item?.title ?? '',
    description: item?.description ?? '',
  });
  const { busy, error, run } = useSaver(onSaved);
  const set = (key) => (event) => setForm((current) => ({ ...current, [key]: event.target.value }));

  const save = async (event) => {
    event.preventDefault();
    const body = { ...form, jiraId: form.jiraId.trim() || null, description: form.description.trim() || null };
    const ok = await run(() => (isNew ? edit.addItem(releaseId, body) : edit.updateItem(item.id, body)));
    if (ok) {
      onClose();
    }
  };

  const remove = async () => {
    if (!window.confirm(`Remove "${item.title}" and its screenshots from this release?`)) {
      return;
    }
    const ok = await run(() => edit.deleteItem(item.id));
    if (ok) {
      onClose();
    }
  };

  return (
    <form className="edit-panel item-editor" onSubmit={save}>
      <div className="item-editor-row">
        <label className="field">
          <span>Type</span>
          <select className="input" value={form.category} onChange={set('category')}>
            {CATEGORY_ORDER.map((key) => (
              <option key={key} value={key}>
                {CATEGORIES[key].label}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Jira ID</span>
          <input className="input input-mono" value={form.jiraId} onChange={set('jiraId')} placeholder="CS-1234" maxLength={20} />
        </label>
        <label className="field item-editor-title">
          <span>Title</span>
          <input className="input" value={form.title} onChange={set('title')} required maxLength={500} />
        </label>
      </div>
      <label className="field">
        <span>Description</span>
        <textarea
          className="input"
          rows={10}
          value={form.description}
          onChange={set('description')}
          maxLength={2000}
          placeholder="What changed, where, and why it matters (2–3 sentences)"
        />
      </label>
      {!isNew && (
        <ScreenshotManager
          releaseId={releaseId}
          itemId={item.id}
          images={item.images}
          onSaved={onSaved}
          label="Add screenshot or video"
        />
      )}
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <div className="edit-actions">
        {!isNew && (
          <button type="button" className="button button-danger-ghost" onClick={remove} disabled={busy}>
            Remove change
          </button>
        )}
        <span className="edit-actions-spacer" />
        <button type="button" className="button button-ghost" onClick={onClose} disabled={busy}>
          {isNew ? 'Cancel' : 'Close'}
        </button>
        <button type="submit" className="button button-primary" disabled={busy || !form.title.trim()}>
          {busy ? 'Saving…' : isNew ? 'Add change' : 'Save change'}
        </button>
      </div>
      {isNew && <p className="field-hint">Screenshots can be added once the change is saved.</p>}
    </form>
  );
}

// Admins: add the changes in a CSV file (same columns as the Upload page) to this version.
export function CsvImportButton({ release, onSaved }) {
  const fileRef = useRef(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [result, setResult] = useState(null);

  const upload = async (file) => {
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const imported = await edit.importItems(release.id, file);
      onSaved(imported.release);
      setResult(imported);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <button type="button" className="button button-secondary" disabled={busy} onClick={() => fileRef.current?.click()}>
        {busy ? 'Adding…' : 'Add changes from CSV'}
      </button>
      <input
        ref={fileRef}
        type="file"
        accept=".csv,text/csv"
        hidden
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = '';
          if (file) {
            upload(file);
          }
        }}
      />
      <details className="csv-format">
        <summary>CSV format</summary>
        <p>
          First row: <code>Category, Jira ID, Title, Description</code>. Then one change per row. Only <strong>Title</strong>{' '}
          is required. Category is <strong>New</strong>, <strong>Improved</strong>, <strong>Fixed</strong> or{' '}
          <strong>Security</strong>. In Excel, save as &ldquo;CSV UTF-8&rdquo;.{' '}
          <a href={CSV_TEMPLATE_URL} download>
            Download a sample CSV
          </a>
        </p>
      </details>
      {error && (
        <p className="form-error edit-bar-message" role="alert">
          {error}
        </p>
      )}
      {result && (
        <div className="form-success edit-bar-message" role="status">
          Added {result.added} {result.added === 1 ? 'change' : 'changes'} to version {release.version}. Use Edit next to
          a change to add its screenshots.
          {result.warnings.length > 0 && (
            <ul className="warning-list">
              {result.warnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
          )}
        </div>
      )}
    </>
  );
}

// Admins: delete the whole version, its changes and screenshots, after typing the version number to confirm.
export function DeleteReleaseButton({ release, onDeleted }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const remove = async () => {
    const answer = window.prompt(
      `Delete version ${release.version} and all ${release.items.length} of its changes and screenshots? This can't be undone.

Type the version number to confirm:`
    );
    if (answer?.trim() !== release.version) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await edit.deleteRelease(release.id);
      onDeleted(release.id);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  return (
    <>
      <button type="button" className="button button-danger-ghost" disabled={busy} onClick={remove}>
        {busy ? 'Deleting…' : 'Delete version'}
      </button>
      {error && (
        <p className="form-error edit-bar-message" role="alert">
          {error}
        </p>
      )}
    </>
  );
}

const splitAddresses = (text) =>
  text
    .split(/[,;\s]+/)
    .map((address) => address.trim())
    .filter(Boolean);

const DELIVERY_NOTES = {
  smtp: 'Sent',
  file: 'Saved as an .eml file in the server’s sent_emails folder (local test mode: not delivered)',
  console: 'Printed in the server console (no mail server configured: not delivered)',
};

const EMAIL_RE = /^[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+$/;

// To or Cc: the chosen addresses as chips, and a dropdown of the product's or client's saved addresses (type to
// filter, or type a new address and press Enter or a comma). "+" opens the address book.
function AddressPicker({ id, label, saved, value, onChange, onAddSaved, required, disabled }) {
  const [text, setText] = useState('');
  const [open, setOpen] = useState(false);
  const [error, setError] = useState(null);
  const options = saved.filter((c) => !value.includes(c.email) && c.email.includes(text.trim().toLowerCase()));

  const addTyped = (raw) => {
    const parts = splitAddresses(raw);
    if (!parts.length) return true;
    const wrong = parts.filter((a) => !EMAIL_RE.test(a));
    if (wrong.length) {
      setError(`Not an email address: ${wrong.join(', ')}`);
      return false;
    }
    onChange([...new Set([...value, ...parts.map((a) => a.toLowerCase())])]);
    setText('');
    setError(null);
    return true;
  };
  const onKey = (event) => {
    if (['Enter', ',', ';'].includes(event.key) && text.trim()) {
      event.preventDefault();
      addTyped(text);
    } else if (event.key === 'Backspace' && !text && value.length) {
      onChange(value.slice(0, -1));
    } else if (event.key === 'Escape') {
      setOpen(false);
    }
  };

  return (
    <div className="field address-field">
      <div className="address-label">
        <label htmlFor={id}>{label}</label>
        <button type="button" className="address-add" onClick={onAddSaved} disabled={disabled} title="Add or remove saved addresses" aria-label={`Saved ${label} addresses`}>
          +
        </button>
      </div>
      <div className={open ? 'address-box open' : 'address-box'}>
        {value.map((address) => (
          <span key={address} className="address-chip">
            {address}
            <button type="button" onClick={() => onChange(value.filter((a) => a !== address))} disabled={disabled} aria-label={`Remove ${address}`}>
              ×
            </button>
          </span>
        ))}
        <input
          id={id}
          className="address-input"
          value={text}
          disabled={disabled}
          placeholder={value.length ? '' : saved.length ? 'Pick saved addresses or type one…' : 'name@company.com'}
          onChange={(event) => {
            setText(event.target.value);
            setOpen(true);
          }}
          onFocus={() => setOpen(true)}
          onBlur={() => {
            window.setTimeout(() => setOpen(false), 150); // a click on an option lands first
            if (text.trim()) addTyped(text);
          }}
          onKeyDown={onKey}
          required={required && !value.length}
          autoComplete="off"
        />
        {open && saved.length > 0 && (
          <ul className="address-menu" role="listbox">
            {options.length > 1 && (
              <li>
                <button type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => onChange([...value, ...options.map((c) => c.email)])}>
                  <strong>All {text.trim() ? 'matching' : 'saved'} ({options.length})</strong>
                </button>
              </li>
            )}
            {options.map((c) => (
              <li key={c.id}>
                <button type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => onChange([...value, c.email])}>
                  {c.email}
                </button>
              </li>
            ))}
            {!options.length && <li className="address-menu-empty">{value.length ? 'Every saved address is chosen' : 'No saved address matches'}</li>}
          </ul>
        )}
      </div>
      {error && <p className="form-error">{error}</p>}
    </div>
  );
}

// The address book: add addresses to the product's or client's saved To or Cc list, or forget saved ones.
function AddressBook({ kind, who, saved, onKind, onSaved, onClose }) {
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const list = saved[kind];
  const typed = splitAddresses(text);
  const wrong = typed.filter((a) => !EMAIL_RE.test(a));

  const run = async (call) => {
    setBusy(true);
    setError(null);
    try {
      onSaved(await call());
      return true;
    } catch (err) {
      setError(err.message);
      return false;
    } finally {
      setBusy(false);
    }
  };
  const add = async (event) => {
    event.preventDefault();
    if (typed.length && !wrong.length && (await run(() => edit.saveEmailContacts(kind, typed)))) setText('');
  };

  useEffect(() => {
    const onEsc = (event) => event.key === 'Escape' && onClose();
    window.addEventListener('keydown', onEsc);
    return () => window.removeEventListener('keydown', onEsc);
  }, [onClose]);

  // On <body>, so no card around the form can clip or shift it.
  return createPortal(
    <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-labelledby="address-book-title">
        <div className="modal-head">
          <h3 id="address-book-title">Saved addresses of {who}</h3>
          <button type="button" className="modal-close" onClick={onClose} aria-label="Close">
            ×
          </button>
        </div>
        <div className="tabs modal-tabs" role="tablist">
          {['to', 'cc'].map((k) => (
            <button key={k} type="button" role="tab" aria-selected={kind === k} className={kind === k ? 'tab active' : 'tab'} onClick={() => onKind(k)}>
              {k === 'to' ? 'To' : 'Cc'} ({saved[k].length})
            </button>
          ))}
        </div>
        {/* A div, not a form: in React's tree this popup is still inside the email form. */}
        <div className="modal-body">
          <label className="field">
            <span>Add {kind === 'to' ? 'To' : 'Cc'} addresses (separate with commas or new lines)</span>
            <textarea
              className="input"
              rows={3}
              value={text}
              onChange={(event) => setText(event.target.value)}
              placeholder="ops@client.com, lead@client.com"
              autoFocus
            />
          </label>
          {wrong.length > 0 && <p className="form-error">Not an email address: {wrong.join(', ')}</p>}
          <div className="modal-actions">
            <button type="button" className="button button-primary" onClick={add} disabled={busy || !typed.length || wrong.length > 0}>
              {busy ? 'Saving…' : `Save ${typed.length || ''} address${typed.length === 1 ? '' : 'es'}`}
            </button>
          </div>
          {error && <p className="form-error">{error}</p>}
          <ul className="address-book-list">
            {list.map((c) => (
              <li key={c.id}>
                <span>{c.email}</span>
                <button
                  type="button"
                  className="button button-ghost"
                  disabled={busy}
                  onClick={() => window.confirm(`Remove ${c.email} from ${who}'s saved ${kind === 'to' ? 'To' : 'Cc'} addresses?`) && run(() => edit.removeEmailContact(c.id))}
                >
                  Remove
                </button>
              </li>
            ))}
            {!list.length && <li className="cell-sub">No saved {kind === 'to' ? 'To' : 'Cc'} addresses yet.</li>}
          </ul>
        </div>
        <div className="modal-foot">
          <button type="button" className="button button-secondary" onClick={onClose}>
            Done
          </button>
        </div>
      </div>
    </div>,
    document.body
  );
}

const MESSAGES_PER_PAGE = 10;

// Extra files on a release notes email; the server checks the same (releases/api.py EMAIL_FILE_TYPES).
// Pictures and videos are uploaded when picked: the server attaches the pictures that fit, and links to the rest.
const EMAIL_FILE_TYPES = ['pdf', 'doc', 'docx', 'xls', 'xlsx', 'csv', 'ppt', 'pptx', 'txt', 'zip'];
const MAX_EMAIL_FILES = 10;
const MAX_EMAIL_MB = 10;

// Saved messages (shared by every product): a grid of 10 per page; search, sort, click a row to use it, add, edit or
// delete them.
function MessageBook({ templates, current, onUse, onSaved, onClose }) {
  const [query, setQuery] = useState('');
  const [editing, setEditing] = useState(null); // null, 'new', or a template id
  const [name, setName] = useState('');
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [page, setPage] = useState(1);
  const [sort, setSort] = useState({ key: 'name', asc: true });
  const q = query.trim().toLowerCase();
  const matching = templates
    .filter((t) => !q || t.name.toLowerCase().includes(q) || t.message.toLowerCase().includes(q))
    .sort((a, b) => (sort.asc ? 1 : -1) * a[sort.key].localeCompare(b[sort.key], undefined, { sensitivity: 'base' }));
  const pages = Math.max(1, Math.ceil(matching.length / MESSAGES_PER_PAGE));
  const currentPage = Math.min(page, pages);
  const shown = matching.slice((currentPage - 1) * MESSAGES_PER_PAGE, currentPage * MESSAGES_PER_PAGE);
  const sortBy = (key) => setSort((s) => ({ key, asc: s.key === key ? !s.asc : true }));
  const arrow = (key) => (sort.key === key ? (sort.asc ? ' ▲' : ' ▼') : '');

  useEffect(() => {
    const onEsc = (event) => event.key === 'Escape' && onClose();
    window.addEventListener('keydown', onEsc);
    return () => window.removeEventListener('keydown', onEsc);
  }, [onClose]);

  const startNew = (fromCurrent) => {
    setEditing('new');
    setName('');
    setText(fromCurrent ? current : '');
    setError(null);
  };
  const startEdit = (t) => {
    setEditing(t.id);
    setName(t.name);
    setText(t.message);
    setError(null);
  };
  const run = async (call) => {
    setBusy(true);
    setError(null);
    try {
      onSaved(await call());
      return true;
    } catch (err) {
      setError(err.message);
      return false;
    } finally {
      setBusy(false);
    }
  };
  const save = async () => {
    const ok = await run(() =>
      editing === 'new' ? edit.addEmailTemplate(name.trim(), text) : edit.updateEmailTemplate(editing, name.trim(), text)
    );
    if (ok) setEditing(null);
  };
  const remove = (t) =>
    window.confirm(`Delete the saved message "${t.name}" for everyone?`) && run(() => edit.removeEmailTemplate(t.id));

  return createPortal(
    <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <div className="modal modal-wide" role="dialog" aria-modal="true" aria-labelledby="message-book-title">
        <div className="modal-head">
          <h3 id="message-book-title">Saved messages ({templates.length})</h3>
          <button type="button" className="modal-close" onClick={onClose} aria-label="Close">
            ×
          </button>
        </div>
        <div className="modal-body">
          {editing ? (
            <div className="message-editor">
              <label className="field">
                <span>Name</span>
                <input className="input" value={name} onChange={(event) => setName(event.target.value)} maxLength={100} placeholder="e.g. Monthly release – client" autoFocus />
              </label>
              <label className="field">
                <span>Message</span>
                <textarea className="input" rows={6} value={text} onChange={(event) => setText(event.target.value)} maxLength={2000} />
              </label>
              <div className="modal-actions">
                <button type="button" className="button button-ghost" onClick={() => setEditing(null)} disabled={busy}>
                  Cancel
                </button>
                <button type="button" className="button button-primary" onClick={save} disabled={busy || !name.trim() || !text.trim()}>
                  {busy ? 'Saving…' : editing === 'new' ? 'Save message' : 'Save changes'}
                </button>
              </div>
            </div>
          ) : (
            <>
              <div className="message-toolbar">
                <input className="input" type="search" autoComplete="off" value={query} onChange={(event) => { setQuery(event.target.value); setPage(1); }} placeholder="Search saved messages…" aria-label="Search saved messages" autoFocus />
                <button type="button" className="button button-primary" onClick={() => startNew(false)}>
                  + New message
                </button>
                {current.trim() && (
                  <button type="button" className="button button-secondary" onClick={() => startNew(true)} title="Save the message typed in the email as a new saved message">
                    Save the typed one
                  </button>
                )}
              </div>
              <div className="msg-grid" role="table" aria-label="Saved messages">
                <div className="msg-grid-row msg-grid-head" role="row">
                  <button type="button" role="columnheader" onClick={() => sortBy('name')}>
                    Name{arrow('name')}
                  </button>
                  <button type="button" role="columnheader" onClick={() => sortBy('message')}>
                    Message{arrow('message')}
                  </button>
                  <span role="columnheader" className="msg-grid-actions-head">
                    Actions
                  </span>
                </div>
                {shown.map((t) => (
                  <div key={t.id} className="msg-grid-row" role="row" onClick={() => onUse(t)} title="Click to use this message">
                    <span role="cell" className="msg-grid-name">
                      {t.name}
                    </span>
                    <span role="cell" className="msg-grid-text">
                      {t.message}
                    </span>
                    <span role="cell" className="msg-grid-actions" onClick={(event) => event.stopPropagation()}>
                      <button type="button" className="grid-btn grid-btn-primary" onClick={() => onUse(t)} disabled={busy}>
                        Use
                      </button>
                      <button type="button" className="grid-btn" onClick={() => startEdit(t)} disabled={busy}>
                        Edit
                      </button>
                      <button type="button" className="grid-btn grid-btn-danger" onClick={() => remove(t)} disabled={busy}>
                        Delete
                      </button>
                    </span>
                  </div>
                ))}
                {!shown.length && (
                  <div className="msg-grid-empty">{templates.length ? 'No saved message matches.' : 'No saved messages yet: click + New message.'}</div>
                )}
              </div>
              <div className="msg-grid-pager">
                <span>
                  {matching.length ? `${(currentPage - 1) * MESSAGES_PER_PAGE + 1}–${Math.min(currentPage * MESSAGES_PER_PAGE, matching.length)} of ${matching.length}` : '0 of 0'}
                </span>
                <div>
                  <button type="button" onClick={() => setPage(1)} disabled={currentPage === 1} aria-label="First page">
                    «
                  </button>
                  <button type="button" onClick={() => setPage(currentPage - 1)} disabled={currentPage === 1} aria-label="Previous page">
                    ‹
                  </button>
                  <span>
                    Page {currentPage} of {pages}
                  </span>
                  <button type="button" onClick={() => setPage(currentPage + 1)} disabled={currentPage === pages} aria-label="Next page">
                    ›
                  </button>
                  <button type="button" onClick={() => setPage(pages)} disabled={currentPage === pages} aria-label="Last page">
                    »
                  </button>
                </div>
              </div>
            </>
          )}
          {error && <p className="form-error">{error}</p>}
        </div>
      </div>
    </div>,
    document.body
  );
}

// Admins: email this release's approved changes as an attached Word document, or download it. To and Cc offer the selected
// product's or client's saved addresses (the + opens its address book); saved messages (shared by every product)
// fill the message.
// The form of the Email / download page (EmailPage.jsx).
export function ReleaseEmailForm({ release }) {
  const { product } = useProduct();
  const [to, setTo] = useState([]);
  const [cc, setCc] = useState([]);
  const [message, setMessage] = useState('');
  const [files, setFiles] = useState([]); // documents to attach
  const [media, setMedia] = useState([]); // uploaded pictures and videos: { token, name, size, contentType }
  const [saved, setSaved] = useState({ to: [], cc: [], templates: [], logos: [] });
  const [logoId, setLogoId] = useState(null); // no logo unless one is picked for this email
  const [book, setBook] = useState(null); // 'to' | 'cc' while the address book is open
  const [messages, setMessages] = useState(false); // the saved-messages popup is open
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [result, setResult] = useState(null);
  const [preview, setPreview] = useState(null); // the email as the server would send it, while its popup is open
  const who = product?.label ?? 'this product';
  const approved = release.items.filter((item) => item.approved).length;
  const drafts = release.items.length - approved;

  useEffect(() => {
    let live = true;
    edit
      .getEmailSettings()
      .then((data) => live && setSaved(data))
      .catch((err) => live && setError(err.message));
    return () => {
      live = false;
    };
  }, [product?.id]);

  const run = async (call) => {
    setBusy(true);
    setError(null);
    try {
      return await call();
    } catch (err) {
      setError(err.message);
      return null;
    } finally {
      setBusy(false);
    }
  };

  const addFiles = async (event) => {
    const picked = [...event.target.files];
    event.target.value = '';
    const pictures = picked.filter(isMedia);
    const all = [...files, ...picked.filter((f) => !isMedia(f) && !files.some((g) => g.name === f.name && g.size === f.size))];
    const problem = pictures.map(mediaProblem).find(Boolean);
    const wrong = all.find((f) => !EMAIL_FILE_TYPES.includes(f.name.split('.').pop().toLowerCase()));
    if (wrong) {
      setError(`${wrong.name}: this kind of file can't be attached. Allowed: ${EMAIL_FILE_TYPES.join(', ')}, pictures and videos.`);
    } else if (problem) {
      setError(problem);
    } else if (all.length + media.length + pictures.length > MAX_EMAIL_FILES) {
      setError(`Attach at most ${MAX_EMAIL_FILES} files.`);
    } else if (all.reduce((n, f) => n + f.size, 0) > MAX_EMAIL_MB * 1024 * 1024) {
      setError(`The documents are larger than ${MAX_EMAIL_MB} MB together.`);
    } else {
      setError(null);
      setFiles(all);
      // One at a time: each request stays under the web server's limit, and a refused file doesn't stop the ones before it.
      await run(async () => {
        for (const file of pictures) {
          const added = await edit.addEmailFile(file);
          setMedia((current) => [...current, added]);
        }
      });
    }
  };

  // Nothing is sent from the form itself: it opens the preview, which has the Send button.
  const [align, setAlign] = useState('left');
  const [code, setCode] = useState({ keys: [], lines: true }); // attach the files changed for these Jira issues
  const [picking, setPicking] = useState(false); // choosing them
  const [notes, setNotes] = useState(false); // attach the release notes document; nothing is attached by itself
  const logo = saved.logos.some((l) => l.id === logoId) ? logoId : null; // null too once that logo is removed
  const details = { to, cc: cc.filter((a) => !to.includes(a)), message, logo, align, notes, files, media: media.map((m) => m.token), code: code.keys, diff: code.lines };
  const openPreview = async (event) => {
    event.preventDefault();
    setResult(null);
    if (!to.length) {
      setError('Choose or type at least one To address.');
      return;
    }
    if (!message.trim() && !notes && !files.length && !media.length && !code.keys.length) {
      setError('The email is empty: type a message, or attach the release notes or a file.');
      return;
    }
    const shown = await run(() => edit.previewReleaseEmail(release.id, details));
    if (shown) setPreview(shown);
  };
  const send = async () => {
    const sent = await run(() => edit.emailReleaseNotes(release.id, details));
    if (sent) {
      setPreview(null);
      setResult(sent);
      setFiles([]);
      setMedia([]);
      setNotes(false);
      setCode({ keys: [], lines: true });
    }
  };

  const full = files.length + media.length >= MAX_EMAIL_FILES;
  const sentFiles = [result?.attachment, ...(result?.files ?? [])].filter(Boolean);
  const pickMessage = (t) => {
    setMessage(t.message);
    setMessages(false);
  };

  return (
    <form className="sensitive-card email-form" onSubmit={openPreview}>
      <p className="field-hint">
        The email has only what you type and attach here. <strong>Attach release notes</strong> adds the {approved} approved{' '}
        {approved === 1 ? 'change' : 'changes'} of version {release.version} of {who} as a Word document. Videos are links in it, which open without signing in.
        {drafts > 0 && ` ${drafts} still in draft ${drafts === 1 ? 'is' : 'are'} left out.`} The saved To / Cc addresses are{' '}
        {who}&apos;s only.
      </p>
      {approved === 0 && (
        <p className="form-error" role="status">
          Nothing is approved yet. A super admin approves changes on Release Notes, one by one or with Approve all; then reload this page.
        </p>
      )}
      <div className="email-addresses">
        <AddressPicker id="email-to" label="To" saved={saved.to} value={to} onChange={setTo} onAddSaved={() => setBook('to')} required disabled={busy} />
        <AddressPicker id="email-cc" label="Cc (optional)" saved={saved.cc} value={cc} onChange={setCc} onAddSaved={() => setBook('cc')} disabled={busy} />
      </div>
      <LogoPicker logos={saved.logos} value={logo} onChange={setLogoId} align={align} onAlign={setAlign} onSaved={(logos) => setSaved({ ...saved, logos })} disabled={busy} />
      <div className="field email-message-field">
        <div className="address-label">
          <label htmlFor="email-message">Message (optional)</label>
          <button type="button" className="address-add" onClick={() => setMessages(true)} disabled={busy} title="Saved messages: use, add or edit" aria-label="Saved messages">
            +
          </button>
          {saved.templates.length > 0 && <span className="cell-sub">{saved.templates.length} saved</span>}
          <AiButton
            confirmReplace={message.trim() ? 'Replace the message with an AI draft?' : null}
            write={async () => setMessage((await writeEmailMessage(release.id, notes)).message)}
            disabled={busy}
          />
        </div>
        <textarea id="email-message" className="input" rows={6} value={message} onChange={(event) => setMessage(event.target.value)} maxLength={2000} />
      </div>
      <div className="field email-files">
        <div className="address-label">
          <span>Attachments (optional)</span>
          <label className={`ai-button attach-button${busy || full ? ' is-disabled' : ''}`}>
            <span aria-hidden="true">📎</span> Attach files
            <input
              type="file"
              multiple
              accept={`${EMAIL_FILE_TYPES.map((t) => `.${t}`).join(',')},${MEDIA_ACCEPT}`}
              onChange={addFiles}
              disabled={busy || full}
              hidden
            />
          </label>
          <button type="button" className="ai-button attach-button" onClick={() => setNotes(true)} disabled={busy || notes || !approved}>
            <span aria-hidden="true">📄</span> Attach release notes
          </button>
          <button type="button" className="ai-button attach-button" onClick={() => setPicking(true)} disabled={busy || !approved}>
            <span aria-hidden="true">🗂</span> Attach code changes
          </button>
          <span className="cell-sub">
            Up to {MAX_EMAIL_FILES} files. Documents: {MAX_EMAIL_MB} MB together. {MEDIA_HINT} Videos, and pictures that don&apos;t fit, are
            sent as links.
          </span>
        </div>
        {(notes || files.length > 0 || media.length > 0 || code.keys.length > 0) && (
          <ul className="attach-list">
            {notes && (
              <li>
                <span className="attach-name">Release notes {release.version} (Word)</span>
                <button type="button" className="chip-remove" onClick={() => setNotes(false)} disabled={busy} aria-label="Remove the release notes">
                  ×
                </button>
              </li>
            )}
            {code.keys.length > 0 && (
              <li>
                <span className="attach-name" title={code.keys.join(', ')}>
                  Code changes of {code.keys.length === 1 ? code.keys[0] : `${code.keys.length} Jira issues`} (Word)
                </span>
                <span className="cell-sub">{code.lines ? 'files with source code' : 'list of files'}</span>
                <button type="button" className="chip-remove" onClick={() => setCode({ ...code, keys: [] })} disabled={busy} aria-label="Remove the code changes">
                  ×
                </button>
              </li>
            )}
            {files.map((f) => (
              <li key={`${f.name}-${f.size}`}>
                <span className="attach-name" title={f.name}>
                  {f.name}
                </span>
                <span className="cell-sub">{formatSize(f.size)}</span>
                <button type="button" className="chip-remove" onClick={() => setFiles(files.filter((g) => g !== f))} disabled={busy} aria-label={`Remove ${f.name}`}>
                  ×
                </button>
              </li>
            ))}
            {media.map((m) => (
              <li key={m.token}>
                <span className="attach-name" title={m.name}>
                  {m.name}
                </span>
                <span className="cell-sub">
                  {formatSize(m.size)}
                  {m.contentType.startsWith('video/') && ' · sent as a link'}
                </span>
                <button type="button" className="chip-remove" onClick={() => setMedia(media.filter((g) => g !== m))} disabled={busy} aria-label={`Remove ${m.name}`}>
                  ×
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      {error && !preview && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      {result && (
        <p className="form-success" role="status">
          {DELIVERY_NOTES[result.delivery] ?? 'Sent'} to {result.recipients.join(', ')}
          {sentFiles.length > 0 ? `, with ${sentFiles.join(', ')} attached.` : ', without attachments.'}
          {result.links?.length > 0 && ` Sent as links: ${result.links.join(', ')}.`}
        </p>
      )}
      <div className="edit-actions email-actions">
        <button type="button" className="button button-secondary" onClick={() => run(() => edit.downloadReleaseNotes(release.id))} disabled={busy || !approved}>
          Download Word document
        </button>
        <span className="edit-actions-spacer" />
        <button type="submit" className="button button-primary" disabled={busy || !approved}>
          {busy ? 'Working…' : 'Preview email'}
        </button>
      </div>
      {preview && (
        <EmailPreview
          email={preview}
          busy={busy}
          error={error}
          onSend={send}
          onClose={() => {
            setPreview(null);
            setError(null);
          }}
        />
      )}
      {picking && (
        <CodeChangesPicker
          release={release}
          value={code}
          onSave={(next) => {
            setCode(next);
            setPicking(false);
          }}
          onClose={() => setPicking(false)}
        />
      )}
      {messages && (
        <MessageBook templates={saved.templates} current={message} onUse={pickMessage} onSaved={setSaved} onClose={() => setMessages(false)} />
      )}
      {book && <AddressBook kind={book} who={who} saved={saved} onKind={setBook} onSaved={setSaved} onClose={() => setBook(null)} />}
    </form>
  );
}
