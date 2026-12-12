import { useCallback, useLayoutEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { DigitalClock } from './DigitalClock';
import { HeaderAction } from './headerActions';
import { getGreeting } from '../utils/greeting';
import './AppTopHeader.css';

const HEADER_GAP = 22;

interface AppTopHeaderProps {
  title: string;
  menuOpen: boolean;
  onMenuOpen: () => void;
  showMenu?: boolean;
  showTitleIcon?: boolean;
  actions?: HeaderAction[];
}

export function AppTopHeader({
  title,
  menuOpen,
  onMenuOpen,
  showMenu = false,
  showTitleIcon = false,
  actions = [],
}: AppTopHeaderProps) {
  const { user, isOperator, logout } = useAuth();
  const navigate = useNavigate();
  const greeting = getGreeting();
  const headerRef = useRef<HTMLDivElement>(null);

  // The header is fixed and wraps onto extra rows in portrait, so page content
  // must be offset by its measured height rather than a static token.
  useLayoutEffect(() => {
    const header = headerRef.current;
    if (!header) return;
    const root = document.documentElement;
    const update = () => {
      root.style.setProperty('--app-header-offset', `${Math.ceil(header.getBoundingClientRect().bottom + HEADER_GAP)}px`);
    };
    update();
    const observer = new ResizeObserver(update);
    observer.observe(header);
    window.addEventListener('resize', update);
    return () => {
      observer.disconnect();
      window.removeEventListener('resize', update);
      root.style.removeProperty('--app-header-offset');
    };
  }, []);

  const handleSignOut = useCallback(() => {
    logout();
    navigate('/');
  }, [logout, navigate]);

  return (
    <div ref={headerRef} className={`app-top-header${menuOpen ? ' app-top-header--menu-open' : ''}`}>
      {showMenu && (
        <div className="app-top-header__toolbar">
          {!menuOpen && (
            <button
              type="button"
              className="app-top-header__menu-btn"
              onClick={onMenuOpen}
              aria-label="Open menu"
              aria-expanded={menuOpen}
            >
              <span className="app-top-header__menu-line" />
              <span className="app-top-header__menu-line" />
              <span className="app-top-header__menu-line" />
            </button>
          )}
        </div>
      )}

      <DigitalClock
        title={title}
        greeting={greeting}
        userName={user?.name}
        layout="banner"
        showTitleIcon={showTitleIcon}
      />

      <div className="app-top-header__actions-card">
        {actions.map((action) => (
          <button
            key={action.id}
            type="button"
            className={`app-top-header__actions-btn${
              action.variant ? ` app-top-header__actions-btn--${action.variant}` : ''
            }`}
            onClick={action.onClick}
            disabled={action.disabled}
            title={action.title}
          >
            {action.label}
          </button>
        ))}
        {user || isOperator ? (
          <button type="button" className="app-top-header__actions-btn" onClick={handleSignOut}>
            Sign Out
          </button>
        ) : (
          <button
            type="button"
            className="app-top-header__actions-btn app-top-header__actions-btn--accent"
            onClick={() => navigate('/')}
          >
            Login
          </button>
        )}
      </div>
    </div>
  );
}
