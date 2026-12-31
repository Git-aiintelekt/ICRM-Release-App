// The menus and Settings tabs a super admin gives each admin on Settings → Users & access (the server keeps and
// enforces the same list, accounts/areas.py). The ids of the tabs are the Settings tabs' ids.
export const PAGE_AREAS = [
  { id: 'dashboard', label: 'Dashboard' },
  { id: 'jira', label: 'Jira Tickets' },
  { id: 'repositories', label: 'Repositories' },
  { id: 'commits', label: 'Commits & Pull Requests' },
  { id: 'audit', label: 'Audit Logs', note: 'The page and the Settings tab' },
  { id: 'import', label: 'Import / Export', note: 'Also Create release notes' },
];
export const TAB_AREAS = [
  { id: 'users', label: 'Users & access', note: 'Users and Jira viewers only, never admins' },
  { id: 'products', label: 'Products', note: 'Products, clients, public links, Jira rules' },
  { id: 'integrations', label: 'Integrations', note: 'Branches, repositories, Jira projects; not the keys. Also Archive versions' },
  { id: 'menu', label: 'Menu', note: 'Turns pages on or off for everyone' },
  { id: 'logos', label: 'Email logos' },
  { id: 'server', label: 'Server settings', note: 'Read only' },
];
export const SETTINGS_TABS = ['audit', ...TAB_AREAS.map((area) => area.id)];

// Whether this admin has one of these areas; super admins have all.
export const canOpen = (user, ...areas) =>
  Boolean(user?.isAdmin) && (Boolean(user.isSuperAdmin) || areas.some((area) => user.areas?.includes(area)));
