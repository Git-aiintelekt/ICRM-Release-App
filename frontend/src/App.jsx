import { Suspense, lazy, useState } from 'react';
import AccessGate from './components/AccessGate';
import AppSidebar from './components/AppSidebar';
import SiteHeader from './components/SiteHeader';
import { AuthProvider, useAuth } from './context/AuthContext';
import { ProductProvider, useProduct } from './context/ProductContext';
import { isPublicPath, isTurnedOff } from './lib/navigation';
import { Link, useLocation } from './lib/router';
import ChangePasswordPage from './pages/ChangePasswordPage';
import LoginPage from './pages/LoginPage';
import ReleasesPage from './pages/ReleasesPage';
import './App.css';

// Sign-in, Release Notes (the home and public page) and the password change load with the app; every other page,
// and the Release assistant, only when first opened, so the first visit downloads far less.
const AuditLogPage = lazy(() => import('./pages/AuditLogPage'));
const BitbucketPage = lazy(() => import('./pages/BitbucketPage'));
const CommitsPage = lazy(() => import('./pages/CommitsPage'));
const DashboardPage = lazy(() => import('./pages/DashboardPage'));
const ForgotPasswordPage = lazy(() => import('./pages/ForgotPasswordPage'));
const ImportExportPage = lazy(() => import('./pages/ImportExportPage'));
const JiraPage = lazy(() => import('./pages/JiraPage'));
const ResetPasswordPage = lazy(() => import('./pages/ResetPasswordPage'));
const SettingsPage = lazy(() => import('./pages/SettingsPage'));
const AssistantChat = lazy(() => import('./components/AssistantChat'));

const canViewJira = (user) => user.canViewJira;
const isAdmin = (user) => user.isAdmin;

function Gated({ allowed, path, title, children }) {
  return (
    <AccessGate allowed={allowed} returnTo={path} title={title}>
      {children}
    </AccessGate>
  );
}

// The only pages anyone can open without signing in.
const SIGNED_OUT_PAGES = ['/login', '/forgot-password', '/reset-password'];

function CurrentPage({ pathname, search }) {
  const { user, checking } = useAuth();
  if (isPublicPath(pathname)) {
    return <ReleasesPage publicView />;
  }
  if (checking) {
    return <p className="status-text page">Checking your sign-in…</p>;
  }
  // Signing in comes first: every other page shows the sign-in form, and opens once signed in.
  if (!user && !SIGNED_OUT_PAGES.includes(pathname)) {
    return <LoginPage search={`?next=${encodeURIComponent(pathname + search)}`} />;
  }
  // The default admin account must choose its own password before anything else.
  if (user?.mustChangePassword) {
    return <ChangePasswordPage />;
  }
  // A page an admin turned off on Settings → Menu: closed for everyone, also by its address.
  if (isTurnedOff(user, pathname)) {
    return (
      <div className="page">
        <section className="page-hero">
          <h1>This page is turned off</h1>
          <p className="page-lede">
            An admin turned it off for everyone.{user.isAdmin ? ' Turn it back on in Settings → Menu.' : ''}
          </p>
          <div className="hero-actions">
            <Link to="/" className="button button-primary">
              Go to Release Notes
            </Link>
            {user.isAdmin && (
              <Link to="/settings#menu" className="button button-secondary">
                Settings → Menu
              </Link>
            )}
          </div>
        </section>
      </div>
    );
  }
  switch (pathname) {
    case '/login':
      return <LoginPage search={search} />;
    case '/forgot-password':
      return <ForgotPasswordPage />;
    case '/reset-password':
      return <ResetPasswordPage search={search} />;
    case '/upload':
      // UploadPage checks admin access itself, as before; the export panel is admin-only too.
      return <ImportExportPage />;
    case '/dashboard':
      return (
        <Gated allowed={canViewJira} path="/dashboard" title="Jira access required">
          <DashboardPage />
        </Gated>
      );
    case '/jira':
      return (
        <Gated allowed={canViewJira} path="/jira" title="Jira access required">
          <JiraPage search={search} />
        </Gated>
      );
    case '/bitbucket':
      return (
        <Gated allowed={canViewJira} path="/bitbucket" title="Jira access required">
          <BitbucketPage />
        </Gated>
      );
    case '/commits':
      return (
        <Gated allowed={canViewJira} path="/commits" title="Jira access required">
          <CommitsPage search={search} />
        </Gated>
      );
    case '/audit':
      return (
        <Gated allowed={isAdmin} path="/audit" title="Admin access required">
          <AuditLogPage />
        </Gated>
      );
    case '/settings':
      return (
        <Gated allowed={isAdmin} path="/settings" title="Admin access required">
          <SettingsPage />
        </Gated>
      );
    default:
      return <ReleasesPage />;
  }
}

// The navigation appears once signed in; it then lists only the pages this user may open (Release Notes only,
// unless the user is an admin or was given Jira access).
function Shell({ pathname, search }) {
  const { user } = useAuth();
  const { product } = useProduct();
  const [menuOpen, setMenuOpen] = useState(false);
  const publicPage = isPublicPath(pathname);
  return (
    <>
      <SiteHeader
        pathname={pathname}
        publicPage={publicPage}
        menuOpen={menuOpen}
        onToggleMenu={() => setMenuOpen((open) => !open)}
      />
      <div className="app-shell">
        {user && !user.mustChangePassword && !publicPage && (
          <AppSidebar pathname={pathname} open={menuOpen} onClose={() => setMenuOpen(false)} />
        )}
        <main className="site-main">
          {/* A new product: the page starts over, so everything on it is loaded for that product. */}
          <Suspense fallback={<p className="status-text page">Loading…</p>}>
            <CurrentPage key={product?.id ?? 'none'} pathname={pathname} search={search} />
          </Suspense>
        </main>
      </div>
      {/* The robot assistant: signed-in pages only, unless an admin turned it off (Settings → Menu). */}
      {user && !user.mustChangePassword && !publicPage && !user.hiddenMenus?.includes('robot') && (
        <Suspense fallback={null}>
          <AssistantChat />
        </Suspense>
      )}
    </>
  );
}

function App() {
  const { pathname, search } = useLocation();
  return (
    <AuthProvider>
      {/* The public page has no product picker: its link's key says which product it shows. */}
      <ProductProvider disabled={isPublicPath(pathname)}>
        <Shell pathname={pathname} search={search} />
      </ProductProvider>
    </AuthProvider>
  );
}

export default App;
