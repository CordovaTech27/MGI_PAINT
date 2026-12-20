import { UserRole } from './theme/mgTheme';

export interface NavItem {
  path: string;
  label: string;
  icon: string;
  roles?: UserRole[];
}

export const navItems: NavItem[] = [
  { path: '/home', label: 'Home', icon: '⌂' },
  { path: '/reports', label: 'Reports', icon: '▤' },
  { path: '/analytics', label: 'Analytics', icon: '◈' },
  { path: '/reference', label: 'Reference', icon: '▣', roles: ['admin'] },
  { path: '/settings', label: 'Settings', icon: '⚙', roles: ['admin'] },
];

export function getVisibleNavItems(role: UserRole | undefined): NavItem[] {
  return navItems.filter((item) => !item.roles || (role && item.roles.includes(role)));
}

export function getPageTitle(pathname: string, items: NavItem[]): string {
  const match = items.find((item) =>
    item.path === '/home' ? pathname === '/home' : pathname.startsWith(item.path),
  );
  return match?.label ?? 'Home';
}
