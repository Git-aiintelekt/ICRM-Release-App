import { apiFetch } from './apiClient';

export function parseReleaseDocument(file) {
  const body = new FormData();
  body.append('file', file);
  return apiFetch('/api/admin/releases/parse', { method: 'POST', body });
}

export function publishRelease(release) {
  return apiFetch('/api/admin/releases', { method: 'POST', json: release });
}

// Versions that have a release/ branch in Bitbucket, newest first, each with the branch it is compared against.
export function getBitbucketVersions() {
  return apiFetch('/api/integrations/release-notes/versions');
}

// A draft in the same shape as parseReleaseDocument(), from the version's commits and their Jira issues.
// branches (optional): ones picked by hand, [{repository, branch, previousBranch}], one per repository.
export function draftFromBitbucket(version, branches) {
  return apiFetch('/api/integrations/release-notes/draft', { method: 'POST', json: { version, ...(branches ? { branches } : {}) } });
}

// Branches of the selected product's (or client's) repositories with `text` in their name, each with a guess of its
// version and the previous version's release branch.
export function findReleaseBranches(text) {
  return apiFetch(`/api/integrations/release-notes/branches?q=${encodeURIComponent(text)}`);
}
