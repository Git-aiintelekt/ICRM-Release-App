import { useState } from 'react';
import { useProduct } from '../context/ProductContext';
import { copyText } from '../lib/clipboard';
import { CATEGORIES, CATEGORY_ORDER, JIRA_BROWSE_URL, formatReleaseDate, versionAnchor } from '../lib/releaseFormat';
import { approveAllItems, approveItem, archiveRelease, deleteItem } from '../services/adminReleaseEditService';
import CodeChanges from './CodeChanges';
import { CsvImportButton, DeleteReleaseButton, ItemEditor, ReleaseDetailsEditor, ScreenshotManager } from './ReleaseEditors';
import ScreenshotMedia from './ScreenshotMedia';

const COLLAPSED_COUNT = 8;

function Screenshots({ images, className = 'screenshot-grid' }) {
  if (!images?.length) {
    return null;
  }
  return (
    <div className={className}>
      {images.map((image) => (
        <figure key={image.id} className="screenshot">
          <ScreenshotMedia image={image} className="screenshot-video" lazy />
          {image.caption && <figcaption>{image.caption}</figcaption>}
        </figure>
      ))}
    </div>
  );
}

function NoteList({ title, lines, className }) {
  if (!lines?.length) {
    return null;
  }
  return (
    <section className={`note-section ${className}`}>
      <h3 className="note-section-heading">{title}</h3>
      <ul className="plain-list">
        {lines.map((line, index) => (
          <li key={index}>{line}</li>
        ))}
      </ul>
    </section>
  );
}

function CodeBox({ text }) {
  const [state, setState] = useState(null); // null, 'Copied', 'Not copied'
  const copy = async () => {
    setState((await copyText(text)) ? 'Copied' : 'Not copied');
    setTimeout(() => setState(null), 2000);
  };
  return (
    <div className="code-box">
      <button type="button" className="code-copy" onClick={copy} aria-label="Copy this code">
        <span aria-live="polite">{state ?? 'Copy'}</span>
      </button>
      <pre tabIndex={0}>
        <code>{text}</code>
      </pre>
    </div>
  );
}

function besideCode(parts, index) {
  // The box makes its own line: a line break kept beside it would be an empty line.
  let { text } = parts[index];
  if (parts[index - 1]?.kind === 'code') text = text.replace(/^\s*\n/, '');
  if (parts[index + 1]?.kind === 'code') text = text.trimEnd();
  return text;
}

// Code in a description (SQL, XML, Java...; the server finds it) in a box, apart from the sentences around it.
function Description({ item }) {
  if (!item.descriptionParts) {
    return <p className="note-description">{item.description}</p>;
  }
  return (
    <div className="note-description">
      {item.descriptionParts.map((part, index) =>
        part.kind === 'code' ? (
          <CodeBox key={index} text={part.text} />
        ) : part.kind === 'inline' ? (
          <code key={index} className="code-inline">
            {part.text}
          </code>
        ) : (
          <span key={index}>{besideCode(item.descriptionParts, index)}</span>
        )
      )}
    </div>
  );
}

// The description is cut at 2,000 characters: says so, and where the rest is. link: admins open the issue from here.
export function MoreInJira({ item, link }) {
  if (!item.descriptionCut) {
    return null;
  }
  return (
    <p className="more-in-jira">
      This Jira has more lines.{' '}
      {link ? (
        <a href={`${JIRA_BROWSE_URL}${item.jiraId}`} target="_blank" rel="noreferrer">
          Check {item.jiraId} in Jira ↗
        </a>
      ) : (
        `Check ${item.jiraId} in Jira.`
      )}
    </p>
  );
}

function ReleaseItemRow({ item, releaseId, canEdit, canApprove, onEdit, onDelete, onApprove, busy }) {
  const [files, setFiles] = useState(false); // the files changed for its Jira are open
  return (
    <li className="note-item">
      <span className={`note-label note-label-${item.category.toLowerCase()}`}>
        {CATEGORIES[item.category]?.label ?? item.category}
      </span>
      <div className="note-body">
        <div className="note-title-row">
        <p className="note-title">{item.title}</p>
        {(item.jiraId || canEdit) && (
        <span className="note-meta">
          {/* The Jira number links to Jira for the release manager (admin) only; others see it as plain text. */}
          {item.jiraId &&
            (canEdit ? (
              <a
                className="jira-chip"
                href={`${JIRA_BROWSE_URL}${item.jiraId}`}
                target="_blank"
                rel="noreferrer"
                title={`Open ${item.jiraId} in Jira`}
              >
                {item.jiraId}
              </a>
            ) : (
              <span className="jira-chip jira-chip-plain">{item.jiraId}</span>
            ))}
          {canEdit && (
            <>
              <span className={item.approved ? 'approval-badge approval-approved' : 'approval-badge'}>
                {item.approved ? 'Approved' : 'Draft'}
              </span>
              {canApprove && (
                <button
                  type="button"
                  className={item.approved ? 'edit-chip' : 'edit-chip edit-chip-approve'}
                  onClick={onApprove}
                  disabled={busy}
                  aria-label={`${item.approved ? 'Move back to draft' : 'Approve'}: ${item.title}`}
                  title={
                    item.approved
                      ? 'Take this change out of the Word document again'
                      : 'Put this change in the Word document that is downloaded or emailed'
                  }
                >
                  {item.approved ? 'Move to draft' : 'Approve'}
                </button>
              )}
              {item.jiraId && (
                <button type="button" className="edit-chip" onClick={() => setFiles(true)} aria-label={`Files changed for ${item.jiraId}`}>
                  Files changed
                </button>
              )}
              <button type="button" className="edit-chip" onClick={onEdit} disabled={busy} aria-label={`Edit ${item.title}`}>
                Edit
              </button>
              <button
                type="button"
                className="edit-chip edit-chip-danger"
                onClick={onDelete}
                disabled={busy}
                aria-label={`Delete ${item.title}`}
              >
                Delete
              </button>
            </>
          )}
        </span>
        )}
        </div>
        {item.description && <Description item={item} />}
        <MoreInJira item={item} link={canEdit} />
        <Screenshots images={item.images} className="screenshot-row" />
        {files && <CodeChanges releaseId={releaseId} jiraId={item.jiraId} title={item.title} onClose={() => setFiles(false)} />}
      </div>
    </li>
  );
}

function CategorySection({ category, items, forceExpanded, canEdit, canApprove, editingItemId, setEditingItemId, releaseId, onSaved }) {
  const [expanded, setExpanded] = useState(false);
  const [busy, setBusy] = useState(false); // one save at a time: each answer is the whole release
  const [error, setError] = useState(null);
  const showAll = expanded || forceExpanded || items.length <= COLLAPSED_COUNT;
  const visible = showAll ? items : items.slice(0, COLLAPSED_COUNT);

  const save = async (call) => {
    setBusy(true);
    setError(null);
    try {
      onSaved(await call());
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  // Admins: remove one change (and its screenshots) straight from the list.
  const remove = async (item) => {
    if (!window.confirm(`Delete "${item.title}" and its screenshots from this release? This can't be undone.`)) {
      return;
    }
    await save(() => deleteItem(item.id));
  };

  return (
    <section className="note-section">
      <h3 className="note-section-heading">
        {CATEGORIES[category].heading}
        <span className="note-count">{items.length}</span>
      </h3>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <ul className="note-list">
        {visible.map((item) =>
          canEdit && editingItemId === item.id ? (
            <li key={item.id} className="note-item-editing">
              <ItemEditor releaseId={releaseId} item={item} onSaved={onSaved} onClose={() => setEditingItemId(null)} />
            </li>
          ) : (
            <ReleaseItemRow
              key={item.id}
              item={item}
              releaseId={releaseId}
              canEdit={canEdit}
              canApprove={canApprove}
              busy={busy}
              onApprove={() => save(() => approveItem(item.id, !item.approved))}
              onEdit={() => setEditingItemId(item.id)}
              onDelete={() => remove(item)}
            />
          )
        )}
      </ul>
      {!showAll && (
        <button type="button" className="link-button" onClick={() => setExpanded(true)}>
          Show all {items.length} {CATEGORIES[category].heading.toLowerCase()}
        </button>
      )}
    </section>
  );
}

// Super admins: approves every draft of the version at once.
function ApproveAllButton({ release, onSaved, onError }) {
  const [busy, setBusy] = useState(false);
  const drafts = release.items.filter((item) => !item.approved).length;
  if (drafts === 0) {
    return null;
  }
  const approveAll = async () => {
    if (!window.confirm(`Approve all ${drafts} draft changes of version ${release.version}?`)) {
      return;
    }
    setBusy(true);
    onError(null);
    try {
      onSaved(await approveAllItems(release.id, true));
    } catch (err) {
      onError(err.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <button
      type="button"
      className="button button-primary"
      onClick={approveAll}
      disabled={busy}
      title="Drafts are left out of the public page, the download and the email"
    >
      {busy ? 'Approving…' : `Approve all (${drafts})`}
    </button>
  );
}

// Takes the version off every screen; Settings → Archive versions brings it back.
function ArchiveButton({ release, onArchived, onError }) {
  const [busy, setBusy] = useState(false);
  const archive = async () => {
    if (!window.confirm(`Archive version ${release.version}? It leaves every page, the public page too. Its notes are kept: restore it on Settings → Archive versions.`)) {
      return;
    }
    setBusy(true);
    onError(null);
    try {
      await archiveRelease(release.id, true);
      onArchived(release.id);
    } catch (err) {
      onError(err.message);
      setBusy(false);
    }
  };
  return (
    <button type="button" className="button button-secondary" onClick={archive} disabled={busy} title="Hide this version everywhere and keep its notes">
      {busy ? 'Archiving…' : 'Archive'}
    </button>
  );
}

function releaseWhen(release) {
  if (release.status === 'UPCOMING') {
    return release.plannedLabel ? `Planned for ${release.plannedLabel}` : 'Coming soon';
  }
  return `Released on ${formatReleaseDate(release.releaseDate)}`;
}

function ReleaseEntry({ release, items, filtering, canEdit, canApprove = false, canDelete = false, canArchive = false, onChange, onDeleted }) {
  const anchor = versionAnchor(release.version);
  const upcoming = release.status === 'UPCOMING';
  const [editing, setEditing] = useState(false);
  const [editingDetails, setEditingDetails] = useState(false);
  const [editingItemId, setEditingItemId] = useState(null); // an item id, 'new', or null
  const { product } = useProduct();
  const [approveError, setApproveError] = useState(null);
  const approved = release.items.filter((item) => item.approved).length;

  const stopEditing = () => {
    setEditing(false);
    setEditingDetails(false);
    setEditingItemId(null);
  };

  return (
    <article
      className={[
        'release-entry',
        upcoming && 'release-entry-upcoming',
        editing && 'release-entry-editing',
      ]
        .filter(Boolean)
        .join(' ')}
      id={anchor}
      aria-labelledby={`${anchor}-title`}
    >
      <header className="release-entry-header">
        <div className="release-title-row">
        <h2 id={`${anchor}-title`}>
          <a href={`#${anchor}`} className="anchor-link">
            Version {release.version}
          </a>
          {upcoming && <span className="upcoming-badge">Coming soon</span>}
          {release.isLatest && !upcoming && <span className="latest-badge">Latest</span>}
        </h2>
        <p className="release-date">
          {upcoming ? (
            releaseWhen(release)
          ) : (
            <>
              <span className="released-on">Released on </span>
              <time dateTime={release.releaseDate}>{formatReleaseDate(release.releaseDate)}</time>
            </>
          )}
          <span className="dot" aria-hidden="true">·</span>
          {release.items.length} {upcoming ? 'planned changes' : 'changes'}
          {canEdit && release.items.length > 0 && (
            <>
              <span className="dot" aria-hidden="true">·</span>
              <span title="Only approved changes go into the download and the email">
                <strong>{approved}</strong> approved, {release.items.length - approved} in draft
              </span>
            </>
          )}
        </p>
        {canEdit && (
          <span className="release-actions">
            {canApprove && <ApproveAllButton release={release} onSaved={onChange} onError={setApproveError} />}
            <a
              className="button button-secondary"
              href={`/email?release=${release.id}${product ? `&product=${product.id}` : ''}`}
              target="_blank"
              rel="noopener"
              title="Opens in a new tab"
            >
              Email / download
            </a>
            <button
              type="button"
              className={editing ? 'button button-primary' : 'button button-secondary'}
              onClick={() => (editing ? stopEditing() : setEditing(true))}
            >
              {editing ? 'Done editing' : 'Edit release'}
            </button>
            {canArchive && <ArchiveButton release={release} onArchived={onDeleted} onError={setApproveError} />}
          </span>
        )}
        </div>
        {approveError && (
          <p className="form-error" role="alert">
            {approveError}
          </p>
        )}
        {editing && editingDetails ? (
          <ReleaseDetailsEditor
            canDelete={canDelete}
            release={release}
            onSaved={onChange}
            onDeleted={onDeleted}
            onClose={() => setEditingDetails(false)}
          />
        ) : (
          <>
            {release.description && <p className="release-summary">{release.description}</p>}
            {upcoming && (
              <p className="upcoming-note">This release hasn&apos;t shipped yet. Details may change before it does.</p>
            )}
            {editing && (
              <div className="edit-bar">
                <button type="button" className="button button-secondary" onClick={() => setEditingDetails(true)}>
                  Edit details, highlights and notes
                </button>
                <button type="button" className="button button-secondary" onClick={() => setEditingItemId('new')}>
                  Add a change
                </button>
                <CsvImportButton release={release} onSaved={onChange} />
                {canDelete && <DeleteReleaseButton release={release} onDeleted={onDeleted} />}
                <span className="field-hint">Use Edit or Delete next to any change to update or remove just that one.</span>
              </div>
            )}
          </>
        )}
      </header>

      {editing && editingItemId === 'new' && (
        <div className="note-section">
          <ItemEditor releaseId={release.id} onSaved={onChange} onClose={() => setEditingItemId(null)} />
        </div>
      )}

      {!filtering && release.highlights?.length > 0 && (
        <section className="highlights" aria-label="Highlights">
          <h3>Highlights</h3>
          <ul>
            {release.highlights.map((line, index) => (
              <li key={index}>{line}</li>
            ))}
          </ul>
        </section>
      )}

      {editing ? (
        <section className="note-section">
          <h3 className="note-section-heading">Screenshot gallery</h3>
          <p className="field-hint">Pictures and videos of the whole version, uploaded from your computer.</p>
          <ScreenshotManager releaseId={release.id} images={release.images} onSaved={onChange} label="Upload to gallery" />
        </section>
      ) : (
        !filtering && <Screenshots images={release.images} />
      )}

      {CATEGORY_ORDER.map((category) => {
        const categoryItems = items.filter((item) => item.category === category);
        return categoryItems.length > 0 ? (
          <CategorySection
            key={category}
            category={category}
            items={categoryItems}
            forceExpanded={filtering || editing}
            canEdit={canEdit}
            canApprove={canApprove}
            editingItemId={editingItemId}
            setEditingItemId={setEditingItemId}
            releaseId={release.id}
            onSaved={onChange}
          />
        ) : null;
      })}

      {!filtering && (
        <>
          <NoteList title="Known issues" lines={release.knownIssues} className="known-issues" />
          <NoteList title="Upgrade notes" lines={release.upgradeNotes} className="upgrade-notes" />
        </>
      )}
    </article>
  );
}

export default ReleaseEntry;
