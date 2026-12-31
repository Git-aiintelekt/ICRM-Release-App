import { useState } from 'react';
import { useAuth } from '../context/AuthContext';
import { setHeaderActionsPlace } from '../lib/headerActionsPlace';
import { publicKeyOf } from '../lib/navigation';
import { versionAnchor } from '../lib/releaseFormat';
import { Link, navigate } from '../lib/router';
import { usePublicInfo } from '../lib/usePublicInfo';
import ProductPicker from './ProductPicker';
import { canOpen } from '../lib/areas';

const LOGO_URL = `${import.meta.env.BASE_URL}favicon.ico`;
export const OPEN_ASSISTANT_EVENT = 'assistant:open';

// Search the selected product's release notes from any page, and open the robot assistant. home: the page that shows
// them (the public page's own address there). search: off on the release notes themselves, which have their own search
// at the top right.
export function HeaderTools({ assistant, search: showSearch = true, home = '/', placeholder = 'Search release notes or Jira ID…' }) {
  const [text, setText] = useState('');
  const search = (event) => {
    event.preventDefault();
    const q = text.trim();
    navigate(q ? `${home}?q=${encodeURIComponent(q)}` : home);
  };
  return (
    <div className="header-tools">
      {showSearch && <form className="header-search" role="search" onSubmit={search}>
        <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
          <circle cx="11" cy="11" r="7" />
          <path d="M20 20l-3.5-3.5" />
        </svg>
        <input
          type="search"
          value={text}
          onChange={(event) => setText(event.target.value)}
          placeholder={placeholder}
          aria-label="Search release notes"
          name="release-search"
          autoComplete="off"
          spellCheck={false}
        />
      </form>}
      {assistant && (
        <button type="button" className="header-ai" onClick={() => window.dispatchEvent(new Event(OPEN_ASSISTANT_EVENT))}>
          <span aria-hidden="true">✦</span> Ask
        </button>
      )}
    </div>
  );
}

function Brand() {
  return (
    <>
      <img src={LOGO_URL} alt="" className="brand-logo" width="32" height="32" />
      <span>
        Release <span className="brand-sub">Manager</span>
      </span>
    </>
  );
}

// The public page: whose release notes these are, the latest version and the robot (the search is on the page). No sign-in, no menu.
function PublicHeader({ pathname }) {
  const info = usePublicInfo(publicKeyOf(pathname));
  return (
    <header className="site-header">
      <div className="site-header-inner site-header-app">
        <a href={pathname} className="brand">
          <Brand />
        </a>
        {info && (
          <div className="public-header-info">
            <strong className="public-header-name">{info.label}</strong>
            {info.latestVersion && (
              <a href={`#${versionAnchor(info.latestVersion)}`} className="public-header-latest">
                Latest {info.latestVersion}
              </a>
            )}
          </div>
        )}
        <div className="site-header-spacer" />
        {info && <HeaderTools assistant={info.robot} search={false} />}
      </div>
    </header>
  );
}

// Signed in, on narrow screens: the row under the menu (TopMenu), with the pickers and the search; it scrolls away with the
// page (the logo is in the menu, the name in the page footer). Signed out it is the page's header. The public release notes page has its own (PublicHeader).
function SiteHeader({ pathname, publicPage, belowMenu }) {
  const { user, checking } = useAuth();

  if (publicPage) {
    return <PublicHeader pathname={pathname} />;
  }

  return (
    <header className={belowMenu ? 'site-header site-header-below' : 'site-header'}>
      <div className="site-header-inner site-header-app">
        {!belowMenu && (
          <Link to="/" className="brand">
            <Brand />
          </Link>
        )}
        {user && !user.mustChangePassword && <ProductPicker canAdd={canOpen(user, 'products')} />}

        <div className="site-header-spacer" />
        {/* The open page's own buttons (HeaderActions). */}
        {belowMenu && <div id="header-actions" ref={setHeaderActionsPlace} className="header-actions" />}
        {user && !user.mustChangePassword && <HeaderTools assistant={!user.hiddenMenus?.includes('robot')} search={pathname !== '/'} />}

        <div className="site-account">
          {/* Signed in: the account and Sign out are in the floating menu. */}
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
