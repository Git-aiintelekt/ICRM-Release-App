import { useAuth } from '../context/AuthContext';
import { navigate } from '../lib/router';
import Icon from './MenuIcon';

// What the account button opens: who is signed in, and Sign out.
export default function AccountDetails() {
  const { user, logout } = useAuth();
  return (
    <>
      <p className="top-menu-email">
        {user.email ?? user.username} {user.isAdmin && <span className="role-badge">{user.isSuperAdmin ? 'Super admin' : 'Admin'}</span>}
      </p>
      <button
        type="button"
        className="top-menu-link"
        onClick={() => {
          logout();
          navigate('/');
        }}
      >
        <Icon name="signout" />
        <span>Sign out</span>
      </button>
    </>
  );
}
