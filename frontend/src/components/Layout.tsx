import { useState, useEffect, useMemo } from 'react';
import { Outlet, useNavigate, useLocation } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { AppNavigation } from './AppNavigation';
import { AppTopHeader } from './AppTopHeader';
import { HeaderAction, LayoutOutletContext } from './headerActions';
import { getPageTitle, getVisibleNavItems } from '../navigation';
import './Layout.css';

export function Layout() {
  const { user, isOperator } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [menuOpen, setMenuOpen] = useState(false);
  const [headerActions, setHeaderActions] = useState<HeaderAction[]>([]);
  const outletContext = useMemo<LayoutOutletContext>(() => ({ setHeaderActions }), []);

  const visibleNav = getVisibleNavItems(user?.role);
  const pageTitle = getPageTitle(location.pathname, visibleNav);

  useEffect(() => {
    setMenuOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    document.body.style.overflow = menuOpen ? 'hidden' : '';
    return () => {
      document.body.style.overflow = '';
    };
  }, [menuOpen]);

  function handleSignOut() {
    navigate('/');
  }

  return (
    <div className={`layout${menuOpen ? ' layout--menu-open' : ''}`}>
      <AppNavigation open={menuOpen} onClose={() => setMenuOpen(false)} onSignOut={handleSignOut} />

      <AppTopHeader
        title={pageTitle}
        menuOpen={menuOpen}
        onMenuOpen={() => setMenuOpen(true)}
        showMenu={!isOperator}
        showTitleIcon={location.pathname === '/home'}
        actions={headerActions}
      />

      <main className="main-content main-content--home">
        <Outlet context={outletContext} />
      </main>
    </div>
  );
}
