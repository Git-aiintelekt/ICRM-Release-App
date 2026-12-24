import { apiFetch } from './apiClient';

// Products (iCRM, IUC, ...) and their clients (parentId = the product): anyone can list them; admins add and
// remove them and link their repositories.
export const getProducts = () => apiFetch('/api/products');
export const addProduct = (name, parentId = null) =>
  apiFetch('/api/admin/products', { method: 'POST', json: { name, parentId } });
export const removeProduct = (id) => apiFetch(`/api/admin/products/${id}`, { method: 'DELETE' });
// A new public link (key); the old one stops working.
export const newPublicLink = (id) => apiFetch(`/api/admin/products/${id}/public-key`, { method: 'POST' });

const repositoriesUrl = (id) => `/api/integrations/products/${id}/repositories`;
// Both return the integration status as that product sees it.
export const linkRepository = (id, repository) =>
  apiFetch(repositoriesUrl(id), { method: 'POST', json: { repository } });
export const unlinkRepository = (id, repository) =>
  apiFetch(`${repositoriesUrl(id)}/${encodeURIComponent(repository)}`, { method: 'DELETE' });

// A client's own Jira issues on its product's shared release branch (integrations/client_rules.py).
// kind: 'project' (every issue of it), 'source' (a Source Client value) or 'issue' (added or imported by hand).
const rulesUrl = (id) => `/api/integrations/products/${id}/jira-rules`;
export const getJiraRules = (id) => apiFetch(rulesUrl(id));
export const addJiraRules = (id, kind, values, text) =>
  apiFetch(rulesUrl(id), { method: 'POST', json: { kind, values, ...(text ? { text } : {}) } });
// An Excel or CSV file with a column of Jira IDs. Resolves to { added, notAdded: [{ row, value, reason }] } and the rules.
export function importJiraIssues(id, file) {
  const body = new FormData();
  body.append('file', file);
  return apiFetch(`${rulesUrl(id)}/import`, { method: 'POST', body });
}
export const removeJiraRule = (id, ruleId) => apiFetch(`${rulesUrl(id)}/${ruleId}`, { method: 'DELETE' });
export const removeAllJiraIssues = (id) => apiFetch(`${rulesUrl(id)}/0?kind=issue`, { method: 'DELETE' });
