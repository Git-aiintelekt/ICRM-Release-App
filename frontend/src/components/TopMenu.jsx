import { useEffect, useRef, useState } from 'react';
import { useAuth } from '../context/AuthContext';
import { ADMIN_LINKS, SHOW_ADMIN_LINKS, isActive, visibleNavItems } from '../lib/navigation';
import { Link } from '../lib/router';
import AccountDetails from './AccountDetails';
import Icon from './MenuIcon';

const LOGO_URL = `${import.meta.env.BASE_URL}favicon.ico`;

// Narrow screens (wide ones have SideMenu): the bar at the top of every signed-in page, in view while the page scrolls.
// It shows the current page, and its button opens the list.
function TopMenu({ pathname }) {
  const { user } = useAuth();
  const items = visibleNavItems(user);
  const current = items.find((item) => isActive(pathname, item.to));
  const [open, setOpen] = useState(null); // 'pages' (narrow screens), 'account' or null
  const bar = useRef(null);
  const toggle = (panel) => setOpen((value) => (value === panel ? null : panel));
  const close = () => setOpen(null);

  // Escape, or a click anywhere else, closes the open list.
  useEffect(() => {
    if (!open) return undefined;
    const onEvent = (event) => {
      if (event.type === 'keydown' ? event.key === 'Escape' : !bar.current?.contains(event.target)) setOpen(null);
    };
    document.addEventListener('mousedown', onEvent);
    document.addEventListener('keydown', onEvent);
    return () => {
      document.removeEventListener('mousedown', onEvent);
      document.removeEventListener('keydown', onEvent);
    };
  }, [open]);

  return (
    <div className="top-menu" ref={bar}>
      <Link to="/" className="top-menu-logo" aria-label="Release Manager home" title="Release Manager" onClick={close}>
        <img src={LOGO_URL} alt="" className="brand-logo" width="26" height="26" />
      </Link>
      <button
        type="button"
        className="top-menu-link top-menu-toggle"
        aria-expanded={open === 'pages'}
        aria-controls="top-menu-pages"
        aria-label={open === 'pages' ? 'Close menu' : 'Open menu'}
        onClick={() => toggle('pages')}
      >
        <Icon name={open === 'pages' ? 'close' : 'menu'} />
        <span>{current?.label ?? 'Menu'}</span>
      </button>
      <nav id="top-menu-pages" className={open === 'pages' ? 'top-menu-pages open' : 'top-menu-pages'} aria-label="Main navigation">
        <ul>
          {items.map((item) => (
            <li key={item.to}>
              <Link
                to={item.to}
                className={item === current ? 'top-menu-link active' : 'top-menu-link'}
                aria-current={item === current ? 'page' : undefined}
                onClick={close}
              >
                <Icon name={item.icon} />
                <span>{item.label}</span>
              </Link>
            </li>
          ))}
          {SHOW_ADMIN_LINKS &&
            user.isSuperAdmin &&
            ADMIN_LINKS.map((item) => (
              <li key={item.href}>
                <a href={item.href} className="top-menu-link">
                  <Icon name="external" />
                  <span>{item.label}</span>
                </a>
              </li>
            ))}
        </ul>
      </nav>
      <div className="top-menu-account">
        <button
          type="button"
          className="top-menu-link"
          aria-expanded={open === 'account'}
          aria-controls="top-menu-account"
          aria-label={`Account: ${user.displayName || user.username}`}
          onClick={() => toggle('account')}
        >
          <Icon name="user" />
          <span className="top-menu-user">{user.displayName || user.username}</span>
          <Icon name="down" />
        </button>
        {open === 'account' && (
          <div id="top-menu-account" className="top-menu-panel">
            <AccountDetails />
          </div>
        )}
      </div>
    </div>
  );
}

export default TopMenu;
