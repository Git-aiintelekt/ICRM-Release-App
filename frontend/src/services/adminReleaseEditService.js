import { ApiError, apiFetch, getToken } from './apiClient';

// Each call returns the whole updated release (except deleteRelease).

export function updateRelease(releaseId, changes) {
  return apiFetch(`/api/admin/releases/${releaseId}`, { method: 'PATCH', json: changes });
}

export function deleteRelease(releaseId) {
  return apiFetch(`/api/admin/releases/${releaseId}`, { method: 'DELETE' });
}

export function addItem(releaseId, item) {
  return apiFetch(`/api/admin/releases/${releaseId}/items`, { method: 'POST', json: item });
}

// Adds every row of a CSV file as a change. Resolves to { release, added, warnings }.
export function importItems(releaseId, file) {
  const body = new FormData();
  body.append('file', file);
  return apiFetch(`/api/admin/releases/${releaseId}/items/import`, { method: 'POST', body });
}

export function updateItem(itemId, item) {
  return apiFetch(`/api/admin/release-items/${itemId}`, { method: 'PATCH', json: item });
}

export function deleteItem(itemId) {
  return apiFetch(`/api/admin/release-items/${itemId}`, { method: 'DELETE' });
}

// Draft / approve: only approved changes go into the downloaded or emailed Word document.
export function approveItem(itemId, approved) {
  return apiFetch(`/api/admin/release-items/${itemId}/approval`, { method: 'POST', json: { approved } });
}

// Show a change that was hidden for sensitive information (safe), or hide it again.
export function markItemSafe(itemId, safe) {
  return apiFetch(`/api/admin/release-items/${itemId}/safe`, { method: 'POST', json: { safe } });
}

export function approveAllItems(releaseId, approved) {
  return apiFetch(`/api/admin/releases/${releaseId}/approval`, { method: 'POST', json: { approved } });
}

export function addImage(releaseId, file, { caption, itemId } = {}) {
  const body = new FormData();
  body.append('file', file);
  if (caption) body.append('caption', caption);
  if (itemId) body.append('itemId', String(itemId));
  return apiFetch(`/api/admin/releases/${releaseId}/images`, { method: 'POST', body });
}

export function updateImageCaption(imageId, caption) {
  return apiFetch(`/api/admin/release-images/${imageId}`, { method: 'PATCH', json: { caption } });
}

export function deleteImage(imageId) {
  return apiFetch(`/api/admin/release-images/${imageId}`, { method: 'DELETE' });
}

// One release's approved changes as a Word document, emailed as an attachment. Resolves to { delivery, recipients, attachment }.
// files: extra File objects to attach (sent as multipart then). Resolves to { delivery, recipients, attachment, files }.
export function emailReleaseNotes(releaseId, { to, cc, message, logo = null, align = 'left', notes = false, files = [] }) {
  if (!files.length) {
    return apiFetch(`/api/admin/releases/${releaseId}/email`, { method: 'POST', json: { to, cc, message, logo, align, notes } });
  }
  const body = new FormData();
  to.forEach((a) => body.append('to', a));
  cc.forEach((a) => body.append('cc', a));
  body.append('message', message);
  if (logo) body.append('logo', logo);
  body.append('align', align);
  body.append('notes', notes);
  files.forEach((f) => body.append('files', f));
  return apiFetch(`/api/admin/releases/${releaseId}/email`, { method: 'POST', body });
}

// The email as it would be sent and its document's text; nothing is sent.
export const previewReleaseEmail = (releaseId, { to, cc, message, logo, align, notes }) =>
  apiFetch(`/api/admin/releases/${releaseId}/email/preview`, { method: 'POST', json: { to, cc, message, logo, align, notes } });

// The same Word document, downloaded (fetched with the sign-in token, so a plain link wouldn't work).
export async function downloadReleaseNotes(releaseId) {
  const token = getToken();
  const response = await fetch(`/api/admin/releases/${releaseId}/notes-file`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!response.ok) {
    const body = response.headers.get('content-type')?.includes('application/json') ? await response.json() : null;
    throw new ApiError(response.status, body?.detail ?? `Download failed with status ${response.status}`);
  }
  const name = /filename="([^"]+)"/.exec(response.headers.get('content-disposition') ?? '')?.[1] ?? 'release-notes.docx';
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// The "Email / download" form: the selected product's or client's saved To / Cc addresses, and saved messages
// (shared by every product). Each call returns the same {to, cc, templates}.
export const getEmailSettings = () => apiFetch('/api/admin/email-settings');
export const saveEmailContacts = (kind, emails) => apiFetch('/api/admin/email-contacts', { method: 'POST', json: { kind, emails } });
export const removeEmailContact = (id) => apiFetch(`/api/admin/email-contacts/${id}`, { method: 'DELETE' });
// The logos an email can have on top, shared by every product. Each call resolves to the whole list [{id, name, url}].
export const getEmailLogos = () => apiFetch('/api/admin/email-logos');
export function addEmailLogo(name, file) {
  const body = new FormData();
  body.append('name', name);
  body.append('file', file);
  return apiFetch('/api/admin/email-logos', { method: 'POST', body });
}
export const removeEmailLogo = (id) => apiFetch(`/api/admin/email-logos/${id}`, { method: 'DELETE' });

export const addEmailTemplate = (name, message) => apiFetch('/api/admin/email-templates', { method: 'POST', json: { name, message } });
export const updateEmailTemplate = (id, name, message) =>
  apiFetch(`/api/admin/email-templates/${id}`, { method: 'PUT', json: { name, message } });
export const removeEmailTemplate = (id) => apiFetch(`/api/admin/email-templates/${id}`, { method: 'DELETE' });
