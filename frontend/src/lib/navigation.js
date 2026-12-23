// The floating top menu. `show` uses the same rules as the server: super admin (isSuperAdmin), admin or super admin (isAdmin)
// and everyone with a role (canViewJira).
const canViewJira = (user) => Boolean(user?.canViewJira);
const isAdmin = (user) => Boolean(user?.isAdmin);
const isSuperAdmin = (user) => Boolean(user?.isSuperAdmin);

// The public release notes: read-only, the same for everyone, signed in or not (README: "Public release notes").
export const PUBLIC_RELEASE_NOTES_PATH = '/public/release-notes';

// /public/release-notes/<key>: one product's or client's public page (the key can't be guessed from another link).
export const isPublicPath = (pathname) =>
  pathname === PUBLIC_RELEASE_NOTES_PATH || pathname.startsWith(`${PUBLIC_RELEASE_NOTES_PATH}/`);
export const publicKeyOf = (pathname) =>
  isPublicPath(pathname) ? decodeURIComponent(pathname.slice(PUBLIC_RELEASE_NOTES_PATH.length + 1)) || null : null;
export const publicLink = (key) => `${window.location.origin}${PUBLIC_RELEASE_NOTES_PATH}/${encodeURIComponent(key)}`;

// canHide: an admin can turn the page off for everyone on Settings → Menu (the server keeps the same list,
// integrations.models.HIDEABLE_MENUS). Release Notes, the home page, and Settings, where pages are turned back on, stay.
export const NAV_ITEMS = [
  { to: '/dashboard', label: 'Dashboard', icon: 'dashboard', show: canViewJira, canHide: true },
  { to: '/', label: 'Release Notes', icon: 'releases', show: () => true },
  { to: '/jira', label: 'Jira Tickets', icon: 'jira', show: canViewJira, canHide: true },
  { to: '/bitbucket', label: 'Repositories', icon: 'repo', show: canViewJira, canHide: true },
  { to: '/commits', label: 'Commits & Pull Requests', icon: 'commit', show: canViewJira, canHide: true },
  { to: '/audit', label: 'Audit Logs', icon: 'audit', show: isSuperAdmin, canHide: true },
  { to: '/upload', label: 'Import / Export', icon: 'import', show: isAdmin, canHide: true },
  { to: '/settings', label: 'Settings / Integrations', icon: 'settings', show: isSuperAdmin },
];

// Whether an admin turned off the page at this path (or the page it belongs to).
export const isTurnedOff = (user, pathname) =>
  NAV_ITEMS.some((item) => item.canHide && user?.hiddenMenus?.includes(item.to) && isActive(pathname, item.to));

// The menu a user sees: what their role allows, minus the pages turned off.
export const visibleNavItems = (user) => NAV_ITEMS.filter((item) => item.show(user) && !isTurnedOff(user, item.to));

// Where a user starts after signing in: admins on the Dashboard unless it's turned off.
export const startPage = (user) => (user?.isAdmin && !isTurnedOff(user, '/dashboard') ? '/dashboard' : '/');

// Django pages (full page loads, not React routes), for admins.
// Hidden for now: set SHOW_ADMIN_LINKS to true to add these to the menu.
// The server must also have ENABLE_DJANGO_ADMIN=true, or /admin/ is a 404.
export const SHOW_ADMIN_LINKS = false;
export const ADMIN_LINKS = [
  { href: '/admin/', label: 'Django Admin' },
];

export function isActive(pathname, to) {
  return to === '/' ? pathname === '/' : pathname === to || pathname.startsWith(`${to}/`);
}
