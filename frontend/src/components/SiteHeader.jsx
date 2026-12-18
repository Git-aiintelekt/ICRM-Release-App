import { useState } from 'react';
import { useAuth } from '../context/AuthContext';
import { Link, navigate } from '../lib/router';
import ProductPicker from './ProductPicker';

const LOGO_URL = `${import.meta.env.BASE_URL}favicon.ico`;
export const OPEN_ASSISTANT_EVENT = 'assistant:open';

// Right side of the header: search the selected product's release notes from any page, and open the robot assistant.
function HeaderTools({ assistant }) {
  const [text, setText] = useState('');
  const search = (event) => {
    event.preventDefault();
    const q = text.trim();
    navigate(q ? `/?q=${encodeURIComponent(q)}` : '/');
  };
  return (
    <div className="header-tools">
      <form className="header-search" role="search" onSubmit={search}>
        <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
          <circle cx="11" cy="11" r="7" />
          <path d="M20 20l-3.5-3.5" />
        </svg>
        <input
          type="search"
          value={text}
          onChange={(event) => setText(event.target.value)}
          placeholder="Search release notes or Jira ID…"
          aria-label="Search release notes"
          name="release-search"
          autoComplete="off"
          spellCheck={false}
        />
      </form>
      {assistant && (
        <button type="button" className="header-ai" onClick={() => window.dispatchEvent(new Event(OPEN_ASSISTANT_EVENT))}>
          <span aria-hidden="true">✦</span> Ask
        </button>
      )}
    </div>
  );
}

// The page links live in the left sidebar (AppSidebar); on narrow screens the menu button opens it.
// The public release notes page shows only the brand: no navigation, no sign-in.
function SiteHeader({ pathname, publicPage, menuOpen, onToggleMenu }) {
  const { user, checking } = useAuth();

  if (publicPage) {
    return (
      <header className="site-header">
        <div className="site-header-inner site-header-app">
          <a href={pathname} className="brand">
            <img src={LOGO_URL} alt="" className="brand-logo" width="32" height="32" />
            <span>
              Release <span className="brand-sub">Manager</span>
            </span>
          </a>
          <div className="site-header-spacer" />
        </div>
      </header>
    );
  }

  return (
    <header className="site-header">
      <div className="site-header-inner site-header-app">
        {user && (
          <button
            type="button"
            className="icon-button menu-toggle"
            aria-label={menuOpen ? 'Close navigation' : 'Open navigation'}
            aria-expanded={Boolean(menuOpen)}
            aria-controls="app-sidebar"
            onClick={onToggleMenu}
          >
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d={menuOpen ? 'M6 6l12 12M18 6L6 18' : 'M4 7h16M4 12h16M4 17h16'} />
            </svg>
          </button>
        )}
        <Link to="/" className="brand">
          <img src={LOGO_URL} alt="" className="brand-logo" width="32" height="32" />
          <span>
            Release <span className="brand-sub">Manager</span>
          </span>
        </Link>
        {user && !user.mustChangePassword && <ProductPicker canAdd={user.isAdmin} />}

        <div className="site-header-spacer" />
        {user && !user.mustChangePassword && <HeaderTools assistant={!user.hiddenMenus?.includes('robot')} />}

        <div className="site-account">
          {/* Signed in: the account name and the sign-out buttons are at the bottom of the left navigation. */}
          {!checking && !user && (
            <Link to={`/login?next=${encodeURIComponent(pathname)}`} className="button button-primary">
              Sign in
            </Link>
          )}
        </div>
      </div>
    </header>
  );
}

export default SiteHeader;
