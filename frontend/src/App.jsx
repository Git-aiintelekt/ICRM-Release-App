import { Suspense, lazy } from 'react';
import AccessGate from './components/AccessGate';
import SiteHeader from './components/SiteHeader';
import SideMenu from './components/SideMenu';
import TopMenu from './components/TopMenu';
import { useWideScreen } from './lib/useWideScreen';
import { AuthProvider, useAuth } from './context/AuthContext';
import { ProductProvider, useProduct } from './context/ProductContext';
import { canOpen } from './lib/areas';
import { isPublicPath, isTurnedOff, mayOpen, publicKeyOf } from './lib/navigation';
import { Link, useLocation } from './lib/router';
import { usePublicInfo } from './lib/usePublicInfo';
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
const EmailPage = lazy(() => import('./pages/EmailPage'));
const ForgotPasswordPage = lazy(() => import('./pages/ForgotPasswordPage'));
const ImportExportPage = lazy(() => import('./pages/ImportExportPage'));
const JiraPage = lazy(() => import('./pages/JiraPage'));
const ResetPasswordPage = lazy(() => import('./pages/ResetPasswordPage'));
const SensitivePage = lazy(() => import('./pages/SensitivePage'));
const SettingsPage = lazy(() => import('./pages/SettingsPage'));
const AssistantChat = lazy(() => import('./components/AssistantChat'));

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
            An admin turned it off for everyone.{canOpen(user, 'menu') ? ' Turn it back on in Settings → Menu.' : ''}
          </p>
          <div className="hero-actions">
            <Link to="/" className="button button-primary">
              Go to Release Notes
            </Link>
            {canOpen(user, 'menu') && (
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
        <Gated allowed={mayOpen('/dashboard')} path="/dashboard" title="Jira access required">
          <DashboardPage />
        </Gated>
      );
    case '/jira':
      return (
        <Gated allowed={mayOpen('/jira')} path="/jira" title="Jira access required">
          <JiraPage search={search} />
        </Gated>
      );
    case '/bitbucket':
      return (
        <Gated allowed={mayOpen('/bitbucket')} path="/bitbucket" title="Jira access required">
          <BitbucketPage />
        </Gated>
      );
    case '/commits':
      return (
        <Gated allowed={mayOpen('/commits')} path="/commits" title="Jira access required">
          <CommitsPage search={search} />
        </Gated>
      );
    case '/audit':
      return (
        <Gated allowed={mayOpen('/audit')} path="/audit" title="Admin access required">
          <AuditLogPage />
        </Gated>
      );
    case '/email':
      return (
        <Gated allowed={isAdmin} path={`/email${search}`} title="Admin access required">
          <EmailPage search={search} />
        </Gated>
      );
    case '/sensitive':
      return (
        <Gated allowed={isAdmin} path="/sensitive" title="Admin access required">
          <SensitivePage search={search} />
        </Gated>
      );
    case '/settings':
      return (
        <Gated allowed={mayOpen('/settings')} path="/settings" title="Admin access required">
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
  const wide = useWideScreen();
  const publicPage = isPublicPath(pathname);
  const publicInfo = usePublicInfo(publicKeyOf(pathname), publicPage);
  const showMenu = Boolean(user && !user.mustChangePassword && !publicPage);
  return (
    <>
      {showMenu && wide ? (
        <SideMenu pathname={pathname} />
      ) : (
        <>
          {showMenu && <TopMenu pathname={pathname} />}
          <SiteHeader pathname={pathname} publicPage={publicPage} belowMenu={showMenu} />
        </>
      )}
      <main className={showMenu ? 'site-main menu-main' : 'site-main'}>
        {/* A new product: the page starts over, so everything on it is loaded for that product. */}
        <Suspense fallback={<p className="status-text page">Loading…</p>}>
          <CurrentPage key={product?.id ?? 'none'} pathname={pathname} search={search} />
        </Suspense>
      </main>
      {showMenu && <footer className="site-footer">Release Manager</footer>}
      {/* The robot assistant, unless an admin turned it off (Settings → Menu). On the public page it knows only that page. */}
      {(publicPage ? publicInfo?.robot : showMenu && !user.hiddenMenus?.includes('robot')) && (
        <Suspense fallback={null}>
          <AssistantChat key={publicPage ? 'public' : 'app'} publicPath={publicPage ? pathname : null} publicLabel={publicInfo?.label} />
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
