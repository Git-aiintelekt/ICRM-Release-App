import { useState } from 'react';
import { ApiState } from './IntegrationUI';
import { useApi } from '../lib/integrationData';
import { draftFromBitbucket, findReleaseBranches, getBitbucketVersions } from '../services/adminReleaseService';

function versionLabel(v) {
  const compared = [...new Set(v.repositories.map((r) => r.previousVersion).filter(Boolean))];
  return `${v.version}${v.date ? ` (${v.date})` : ''}${compared.length ? `, changes since ${compared.join(' / ')}` : ''}${
    v.published ? ' (already published)' : ' (not published)'
  }`;
}

function VersionPicker({ versions, onDraft }) {
  const [version, setVersion] = useState(() => (versions.find((v) => !v.published) ?? versions[0]).version);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const selected = versions.find((v) => v.version === version);

  const draft = async (event) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onDraft(await draftFromBitbucket(version));
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  return (
    <form className="bitbucket-draft-form" onSubmit={draft}>
      <label className="field">
        <span>Version</span>
        <select className="input" value={version} onChange={(event) => setVersion(event.target.value)} disabled={busy}>
          {versions.map((v) => (
            <option key={v.version} value={v.version}>
              {versionLabel(v)}
            </option>
          ))}
        </select>
      </label>
      <button type="submit" className="button button-primary" disabled={busy}>
        {busy ? 'Reading commits and Jira…' : 'Draft release notes'}
      </button>
      {selected && (
        <ul className="plain-list bitbucket-draft-branches">
          {selected.repositories.map((r) => (
            <li key={r.repository} className="cell-sub">
              <span className="mono">{r.repository}</span>: commits on <span className="mono">{r.branch}</span>
              {r.previousBranch ? (
                <>
                  {' '}that aren&apos;t on <span className="mono">{r.previousBranch}</span>
                </>
              ) : (
                ' (no earlier version branch: every commit)'
              )}
            </li>
          ))}
        </ul>
      )}
      {busy && <p className="cell-sub">This reads every commit of the version, so it can take 10–30 seconds.</p>}
      {selected?.published && (
        <p className="cell-sub">
          This version is already published. Delete it on the Release Notes page first if you want to replace it.
        </p>
      )}
      {selected?.hidden && (
        <p className="cell-sub">
          This version is hidden because its release branch was removed; its earlier notes are kept. Add the branch back on
          the Repositories page to show them again. Publishing a new draft replaces them (super admins only).
        </p>
      )}
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
    </form>
  );
}

// Any branch, picked by hand: a client's own (citi_icrm_release_10_9_0_…_jan826), a hotfix … Search, tick one
// branch per repository, check the version and what it's compared with, and draft.
function BranchPicker({ onDraft }) {
  const [text, setText] = useState('');
  const [found, setFound] = useState(null);
  const [picked, setPicked] = useState({}); // repository -> {branch, previousBranch}
  const [version, setVersion] = useState('');
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);

  const search = async (event) => {
    event.preventDefault();
    setBusy('search');
    setError(null);
    try {
      const result = await findReleaseBranches(text.trim());
      setFound(result);
      setPicked({});
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(null);
    }
  };
  const toggle = (b) => {
    const next = { ...picked };
    if (next[b.repository]?.branch === b.branch) {
      delete next[b.repository];
    } else {
      next[b.repository] = { branch: b.branch, previousBranch: b.previousBranch ?? '' };
      if (!version && b.version) setVersion(b.version);
    }
    setPicked(next);
  };
  const setPrevious = (repository, value) =>
    setPicked({ ...picked, [repository]: { ...picked[repository], previousBranch: value } });
  const chosen = Object.entries(picked).map(([repository, p]) => ({
    repository,
    branch: p.branch,
    previousBranch: p.previousBranch.trim() || null,
  }));
  const validVersion = /^\d+(\.\d+){0,5}$/.test(version.trim());

  const draft = async () => {
    setBusy('draft');
    setError(null);
    try {
      onDraft(await draftFromBitbucket(version.trim(), chosen));
    } catch (err) {
      setError(err.message);
      setBusy(null);
    }
  };

  return (
    <details className="branch-picker">
      <summary>
        <strong>Or pick the branch yourself</strong>
        <span className="cell-sub"> · a client&apos;s own branch (e.g. citi_icrm_release_…), a hotfix branch …</span>
      </summary>
      <form className="scope-add" onSubmit={search}>
        <label className="field">
          <span>Branch name contains</span>
          <input className="input" value={text} onChange={(event) => setText(event.target.value)} placeholder="e.g. citi" />
        </label>
        <button type="submit" className="button button-secondary" disabled={Boolean(busy) || text.trim().length < 2}>
          {busy === 'search' ? 'Searching…' : 'Find branches'}
        </button>
      </form>
      {found && found.length === 0 && <p className="cell-sub">No branch with “{text}” in its name.</p>}
      {found && found.length > 0 && (
        <>
          <ul className="plain-list branch-picker-list">
            {found.map((b) => {
              const on = picked[b.repository]?.branch === b.branch;
              return (
                <li key={`${b.repository}:${b.branch}`}>
                  <label className="branch-picker-row">
                    <input type="checkbox" checked={on} onChange={() => toggle(b)} disabled={Boolean(busy)} />
                    <span className="mono">{b.branch}</span>
                    <span className="cell-sub">
                      in {b.repository}
                      {b.version ? ` · version ${b.version}` : ''}
                    </span>
                  </label>
                  {on && (
                    <label className="field branch-picker-compare">
                      <span>Leave out commits already on (the previous version&apos;s branch; empty: every commit)</span>
                      <input
                        className="input mono"
                        value={picked[b.repository].previousBranch}
                        onChange={(event) => setPrevious(b.repository, event.target.value)}
                      />
                    </label>
                  )}
                </li>
              );
            })}
          </ul>
          <div className="scope-add">
            <label className="field">
              <span>Version</span>
              <input className="input" value={version} onChange={(event) => setVersion(event.target.value)} placeholder="e.g. 10.9.0" />
            </label>
            <button
              type="button"
              className="button button-primary"
              disabled={Boolean(busy) || !chosen.length || !validVersion}
              onClick={draft}
            >
              {busy === 'draft' ? 'Reading commits and Jira…' : 'Draft release notes'}
            </button>
          </div>
          {busy === 'draft' && <p className="cell-sub">This reads every commit of the branch, so it can take 10–30 seconds.</p>}
        </>
      )}
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
    </details>
  );
}

// Import / Export: draft a version's release notes from its release/ branch in Bitbucket or GitHub. The Jira keys in the
// version's commits become the changes (Jira summary, description and type); the draft opens in the same review
// as an uploaded document, and nothing is saved until it's published.
function BitbucketDraft({ onDraft }) {
  const versions = useApi(() => getBitbucketVersions(), []);
  return (
    <section className="bitbucket-draft" aria-labelledby="bitbucket-draft-heading">
      <h2 id="bitbucket-draft-heading">Draft from a release branch</h2>
      <p className="settings-hint">
        Each branch named <code>release/&lt;project&gt;_release_&lt;version&gt;_&lt;date&gt;</code> is a version (e.g.{' '}
        <code>release/cstore_release_1_0_0_30122026</code>). Its changes are
        the Jira issues mentioned in the commits that aren&apos;t on the previous version&apos;s branch.
      </p>
      <ApiState
        state={versions}
        service="bitbucket"
        loadingText="Looking for release branches…"
        isEmpty={(data) => data.length === 0}
        emptyText="No release/<project>_release_<version>_<date> branches were found in the repositories."
      >
        {(data) => <VersionPicker versions={data} onDraft={onDraft} />}
      </ApiState>
      <BranchPicker onDraft={onDraft} />
    </section>
  );
}

export default BitbucketDraft;
