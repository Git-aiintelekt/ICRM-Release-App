import { useState } from 'react';
import { useProduct } from '../context/ProductContext';
import { useApi } from '../lib/integrationData';
import { announceReleaseChange } from '../lib/releaseChanges';
import { formatReleaseDate } from '../lib/releaseFormat';
import { archiveRelease, getVersions } from '../services/adminReleaseEditService';

// Settings → Archive versions: which published versions of the selected product or client are archived (hidden everywhere,
// notes kept).
function ArchiveVersions() {
  const { product } = useProduct(); // the one picked in the menu
  const name = product?.label ?? 'this product';
  const versions = useApi(() => getVersions(), [product?.id]);
  const [busy, setBusy] = useState(null); // the id of the version being saved
  const [error, setError] = useState(null);
  const rows = versions.data ?? [];

  const change = async (row) => {
    setBusy(row.id);
    setError(null);
    try {
      await archiveRelease(row.id, !row.archived);
      announceReleaseChange();
      versions.reload();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(null);
    }
  };

  const status = (row) => {
    if (row.archived) return 'Archived';
    if (row.hiddenWithBranch) return 'Hidden: its release branch was removed';
    if (row.isLatest) return 'Shown · Latest';
    return row.status === 'UPCOMING' ? 'Shown · Coming soon' : 'Shown';
  };

  return (
    <section className="scope-settings">
      <h3 className="integration-subhead">Archive versions of {name}</h3>
      <p className="settings-hint">
        An archived version leaves every page, the public page too. Its notes are kept, and Restore shows it again.
        For another product or client, pick it in the menu.
      </p>
      {(error || versions.error) && (
        <p className="form-error" role="alert">
          {error || versions.error}
        </p>
      )}
      {versions.loading && !versions.data && <p className="cell-sub">Loading versions…</p>}
      {versions.data && rows.length === 0 && <p className="cell-sub">{name} has no published versions yet.</p>}
      {rows.length > 0 && (
        <div className="review-table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Version</th>
                <th>Release date</th>
                <th>Changes</th>
                <th>Status</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id}>
                  <td>
                    <strong>{row.version}</strong>
                  </td>
                  <td>{formatReleaseDate(row.releaseDate)}</td>
                  <td>{row.changes}</td>
                  <td>{status(row)}</td>
                  <td>
                    <button
                      type="button"
                      className="button button-secondary"
                      disabled={busy !== null}
                      onClick={() => change(row)}
                      aria-label={`${row.archived ? 'Restore' : 'Archive'} version ${row.version}`}
                    >
                      {busy === row.id ? 'Saving…' : row.archived ? 'Restore' : 'Archive'}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export default ArchiveVersions;
