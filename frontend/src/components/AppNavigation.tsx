import { NavLink } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { AppFooter } from './AppFooter';
import { getVisibleNavItems } from '../navigation';
import { APP_SHORT_NAME } from '../theme/branding';
import './AppNavigation.css';

interface AppNavigationProps {
  open: boolean;
  onClose: () => void;
  onSignOut?: () => void;
}

export function AppNavigation({ open, onClose, onSignOut }: AppNavigationProps) {
  const { user, logout } = useAuth();
  const visibleNav = getVisibleNavItems(user?.role);

  function handleSignOut() {
    logout();
    onClose();
    onSignOut?.();
  }

  if (!user) {
    return null;
  }

  return (
    <>
      {open && <div className="app-nav-backdrop" onClick={onClose} aria-hidden="true" />}

      <aside className={`app-nav${open ? ' app-nav--open' : ''}`}>
        <div className="app-nav__header">
          <div className="app-nav__brand-wrap">
            <div className="mg-logo-badge mg-logo-badge--sm">
              <img src="/logomg.webp" alt={APP_SHORT_NAME} className="mg-logo" />
            </div>
            <span className="app-nav__brand">{APP_SHORT_NAME}</span>
          </div>
          <button type="button" className="app-nav__close" onClick={onClose} aria-label="Close menu">
            <span className="app-nav__close-line" />
            <span className="app-nav__close-line" />
          </button>
        </div>

        <nav className="app-nav__links">
          {visibleNav.map((item) => (
            <NavLink
              key={item.path}
              to={item.path}
              end={item.path === '/home'}
              className={({ isActive }) => `app-nav__link${isActive ? ' app-nav__link--active' : ''}`}
              onClick={onClose}
            >
              <span className="app-nav__icon">{item.icon}</span>
              <span>{item.label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="app-nav__footer">
          <div className="app-nav__user">
            <div className="app-nav__avatar">{user.name.charAt(0)}</div>
            <div className="app-nav__user-details">
              <span className="app-nav__user-name">{user.name}</span>
              <span className="app-nav__user-role">
                {user.role === 'admin' ? 'Administrator' : 'Operations'}
              </span>
            </div>
          </div>
          <button type="button" className="app-nav__signout" onClick={handleSignOut}>
            Sign Out
          </button>
          <AppFooter className="app-footer--sidebar" />
        </div>
      </aside>
    </>
  );
}
