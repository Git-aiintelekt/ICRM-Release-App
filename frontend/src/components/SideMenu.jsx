import { useEffect, useRef, useState } from 'react';
import { useAuth } from '../context/AuthContext';
import { useProduct } from '../context/ProductContext';
import { ADMIN_LINKS, SHOW_ADMIN_LINKS, isActive, visibleNavItems } from '../lib/navigation';
import { setHeaderActionsPlace } from '../lib/headerActionsPlace';
import { Link } from '../lib/router';
import AccountDetails from './AccountDetails';
import Icon from './MenuIcon';
import ProductPicker from './ProductPicker';
import { HeaderTools } from './SiteHeader';
import { canOpen } from '../lib/areas';

const LOGO_URL = `${import.meta.env.BASE_URL}favicon.ico`;
const ROLE_NAMES = { superadmin: 'Super admin', admin: 'Admin', jira: 'Jira viewer' };
const COLLAPSED_KEY = 'side-menu-collapsed';

// Remembered per browser (storage can be unavailable: then open).
function readCollapsed() {
  try {
    return localStorage.getItem(COLLAPSED_KEY) === '1';
  } catch {
    return false;
  }
}

// Wide screens: everything that was above the page, in a column on the left, so the page starts at the top. Collapsed it
// is a strip of icons. The robot assistant stands in its lowest part, beside the search and Ask.
function SideMenu({ pathname }) {
  const { user } = useAuth();
  const { product } = useProduct();
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const [account, setAccount] = useState(false);
  const accountBox = useRef(null);
  const items = visibleNavItems(user);
  const adminLinks = SHOW_ADMIN_LINKS && user.isSuperAdmin ? ADMIN_LINKS : [];
  const robot = !user.hiddenMenus?.includes('robot');

  const collapse = (value) => {
    setCollapsed(value);
    try {
      localStorage.setItem(COLLAPSED_KEY, value ? '1' : '0');
    } catch {
      // Not remembered; it still works for this visit.
    }
  };

  // Escape, or a click anywhere else, closes the account list.
  useEffect(() => {
    if (!account) return undefined;
    const onEvent = (event) => {
      if (event.type === 'keydown' ? event.key === 'Escape' : !accountBox.current?.contains(event.target)) setAccount(false);
    };
    document.addEventListener('mousedown', onEvent);
    document.addEventListener('keydown', onEvent);
    return () => {
      document.removeEventListener('mousedown', onEvent);
      document.removeEventListener('keydown', onEvent);
    };
  }, [account]);

  return (
    <aside id="side-menu" className={['side-menu', collapsed && 'collapsed', robot && 'with-robot'].filter(Boolean).join(' ')}>
      <div className="side-menu-head">
        <Link to="/" className="top-menu-logo" aria-label="Release Manager home" title="Release Manager">
          <img src={LOGO_URL} alt="" className="brand-logo" width="26" height="26" />
        </Link>
        <div className="side-menu-account" ref={accountBox}>
          <button
            type="button"
            className="top-menu-link"
            aria-expanded={account}
            aria-controls="side-menu-account"
            aria-label={`Account: ${user.displayName || user.username}`}
            title={user.displayName || user.username}
            onClick={() => setAccount((open) => !open)}
          >
            <span className="side-menu-avatar" aria-hidden="true">
              {(user.displayName || user.username).charAt(0).toUpperCase()}
            </span>
            <span className="side-menu-name">
              <span>{user.displayName || user.username}</span>
              <small>{ROLE_NAMES[user.role] ?? 'User'}</small>
            </span>
          </button>
          {account && (
            <div id="side-menu-account" className="top-menu-panel">
              <AccountDetails />
            </div>
          )}
        </div>
        <button
          type="button"
          className="top-menu-link side-menu-collapse"
          onClick={() => collapse(!collapsed)}
          aria-expanded={!collapsed}
          aria-controls="side-menu"
          aria-label={collapsed ? 'Open the menu' : 'Collapse the menu'}
          title={collapsed ? 'Open the menu' : 'Collapse the menu'}
        >
          <Icon name={collapsed ? 'expand' : 'collapse'} />
        </button>
      </div>
      <div className="side-menu-scroll">
        {/* Collapsed there is no room for the pickers: the name says whose pages these are, and both buttons open them. */}
        {collapsed && product && (
          <>
            <button type="button" className="side-menu-product" onClick={() => collapse(false)} title={`${product.label}: click to change the product or client`}>
              {product.name}
            </button>
            {canOpen(user, 'products') && (
              <button
                type="button"
                className="side-menu-product side-menu-add"
                onClick={() => collapse(false)}
                aria-label="Add a product or client"
                title="Add a product or client (opens the menu: use the + beside Product or Client)"
              >
                <Icon name="plus" />
              </button>
            )}
          </>
        )}
        <ProductPicker canAdd={canOpen(user, 'products')} />
        <nav aria-label="Main navigation" style={{ '--rows': items.length + adminLinks.length }}>
          <ul>
            {items.map((item) => {
              const active = isActive(pathname, item.to);
              return (
                <li key={item.to}>
                  <Link
                    to={item.to}
                    className={active ? 'top-menu-link active' : 'top-menu-link'}
                    aria-current={active ? 'page' : undefined}
                    title={collapsed ? item.label : undefined}
                  >
                    <Icon name={item.icon} />
                    <span>{item.label}</span>
                  </Link>
                </li>
              );
            })}
            {adminLinks.map((item) => (
              <li key={item.href}>
                <a href={item.href} className="top-menu-link" title={collapsed ? item.label : undefined}>
                  <Icon name="external" />
                  <span>{item.label}</span>
                </a>
              </li>
            ))}
          </ul>
        </nav>
        {/* The open page's own buttons (HeaderActions). */}
        <div id="header-actions" ref={setHeaderActionsPlace} className="header-actions" />
      </div>
      {/* The robot stands at the left end of this part. */}
      <div className="side-menu-foot">
        <HeaderTools assistant={robot} search={pathname !== '/'} placeholder="Search…" />
      </div>
    </aside>
  );
}

export default SideMenu;
