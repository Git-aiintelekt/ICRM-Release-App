import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { Spinner } from './Spinner';
import { downloadCodeChanges, getCodeChanges } from '../services/adminReleaseEditService';

const STATUS = { added: 'New file', deleted: 'Deleted', renamed: 'Renamed', modified: 'Changed' };
const plural = (n, one) => `${n} ${n === 1 ? one : `${one}s`}`;

// One hunk as rows: the unchanged lines on both sides, a change's old lines beside its new ones.
function rowsOf(hunk) {
  return hunk.flatMap((block) =>
    Array.from({ length: Math.max(block.before.length, block.after.length) }, (_, i) => ({
      changed: block.changed,
      oldNumber: i < block.before.length ? block.oldStart + i : null,
      newNumber: i < block.after.length ? block.newStart + i : null,
      before: block.before[i],
      after: block.after[i],
    }))
  );
}

function side(row, text, kind) {
  if (!row.changed) return 'diff-line';
  return text === undefined ? 'diff-line diff-none' : `diff-line diff-${kind}`;
}

function Diff({ hunks }) {
  return (
    <div className="diff-wrap" tabIndex={0} role="group" aria-label="Lines before and after">
      <table className="diff-table">
        <colgroup>
          <col className="diff-col-number" />
          <col />
          <col className="diff-col-number" />
          <col />
        </colgroup>
        <thead>
          <tr>
            <th colSpan={2} scope="colgroup">
              Before
            </th>
            <th colSpan={2} scope="colgroup">
              After
            </th>
          </tr>
        </thead>
        {hunks.map((hunk, index) => (
          <tbody key={index}>
            {rowsOf(hunk).map((row, i) => (
              <tr key={i}>
                <td className="diff-number">{row.oldNumber}</td>
                <td className={side(row, row.before, 'old')}>{row.before}</td>
                <td className="diff-number">{row.newNumber}</td>
                <td className={side(row, row.after, 'new')}>{row.after}</td>
              </tr>
            ))}
          </tbody>
        ))}
      </table>
    </div>
  );
}

function ChangeInfo({ commit, number, count }) {
  return (
    <p className="cell-sub">
      {count > 1 && `Change ${number} of ${count} · `}
      {(commit.date ?? '').slice(0, 10)} · {commit.author ?? 'Unknown author'} ·{' '}
      <a href={commit.url} target="_blank" rel="noreferrer">
        {commit.shortHash}
      </a>{' '}
      {commit.subject}
      {commit.otherKeys.length > 0 && <strong> · this commit is also for {commit.otherKeys.join(', ')}</strong>}
    </p>
  );
}

function ChangedFile({ file, open }) {
  const [shown, setShown] = useState(open); // the lines are drawn when first opened
  return (
    <details className="changed-file" open={open} onToggle={(event) => event.currentTarget.open && setShown(true)}>
      <summary>
        <span className={`diff-status diff-status-${file.status}`}>{STATUS[file.status]}</span>
        <span className="changed-file-name">
          {file.path}
          <span className="cell-sub">
            {file.repository}
            {file.oldPath && ` · was ${file.oldPath}`}
          </span>
        </span>
        {!file.binary && (
          <span className="diff-counts" aria-label={`${file.added} lines added, ${file.removed} removed`}>
            <span className="diff-plus">+{file.added}</span> <span className="diff-minus">−{file.removed}</span>
          </span>
        )}
      </summary>
      {shown &&
        file.changes.map((change, index) => (
          <div key={change.commit.hash}>
            <ChangeInfo commit={change.commit} number={index + 1} count={file.changes.length} />
            {change.hunks.length > 0 && <Diff hunks={change.hunks} />}
            {file.binary && <p className="cell-sub">Not a text file, so its lines can&apos;t be shown.</p>}
            {change.cut && <p className="cell-sub">This file has more changed lines than are shown here. Open the commit to see all of them.</p>}
          </div>
        ))}
    </details>
  );
}

// Admins: the files changed for one Jira issue in a version, each with its lines of code.
export default function CodeChanges({ releaseId, jiraId, title, onClose }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let live = true;
    getCodeChanges(releaseId, jiraId)
      .then((found) => live && setData(found))
      .catch((err) => live && setError(err.message));
    return () => {
      live = false;
    };
  }, [releaseId, jiraId]);

  useEffect(() => {
    // Capture, so that Escape closes this and not the dialog it was opened from.
    const onEsc = (event) => {
      if (event.key === 'Escape') {
        event.stopPropagation();
        onClose();
      }
    };
    window.addEventListener('keydown', onEsc, true);
    return () => window.removeEventListener('keydown', onEsc, true);
  }, [onClose]);

  const download = async (lines) => {
    setBusy(true);
    setError(null);
    try {
      await downloadCodeChanges(releaseId, [jiraId], lines);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };
  const total = (key) => data.files.reduce((n, f) => n + f[key], 0);

  return createPortal(
    <div className="modal-backdrop">
      <div className="modal code-changes" role="dialog" aria-modal="true" aria-labelledby="code-changes-title">
        <div className="modal-head">
          <h3 id="code-changes-title">
            Files changed for {jiraId}
            {title && <span className="cell-sub">{title}</span>}
          </h3>
          <button type="button" className="modal-close" onClick={onClose} aria-label="Close" autoFocus>
            ×
          </button>
        </div>
        <div className="modal-body">
          {!data && !error && <Spinner label="Reading the commits of this version" />}
          {data && data.files.length > 0 && (
            <p>
              {plural(data.files.length, 'file')} in {plural(data.commits, 'commit')} · <span className="diff-plus">+{total('added')}</span>{' '}
              <span className="diff-minus">−{total('removed')}</span>
            </p>
          )}
          {data && data.files.length === 0 && (
            <p>
              {data.onlyMerges
                ? `Only merge commits name ${jiraId}. They bring in other work too, so their files aren't listed.`
                : data.commits > 0
                  ? `The commits that name ${jiraId} changed no files.`
                  : `No commit on this version's release branch names ${jiraId}, so its files aren't known.`}
            </p>
          )}
          {data?.cut && <p className="cell-sub">This Jira has more changes than are listed here.</p>}
          {data?.files.map((file) => (
            <ChangedFile key={`${file.repository}:${file.path}`} file={file} open={data.files.length === 1} />
          ))}
          {error && (
            <p className="form-error" role="alert">
              {error}
            </p>
          )}
        </div>
        <div className="modal-foot code-changes-foot">
          {data?.files.length > 0 && (
            <>
              <button type="button" className="button button-secondary" onClick={() => download(false)} disabled={busy}>
                Download list of files
              </button>
              <button type="button" className="button button-secondary" onClick={() => download(true)} disabled={busy}>
                {busy ? 'Preparing…' : 'Download files with code'}
              </button>
            </>
          )}
          <button type="button" className="button button-primary" onClick={onClose}>
            Done
          </button>
        </div>
      </div>
    </div>,
    document.body
  );
}
