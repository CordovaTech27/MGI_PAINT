export const mgTheme = {
  colors: {
    primary: '#C8102E',
    primaryDark: '#A00D25',
    primaryLight: '#E8324A',
    black: '#0A0A0A',
    darkGray: '#1A1A1A',
    mediumGray: '#2D2D2D',
    lightGray: '#F5F5F5',
    white: '#FFFFFF',
    textPrimary: '#FFFFFF',
    textSecondary: '#B0B0B0',
    textDark: '#1A1A1A',
    accent: '#FFD700',
    success: '#22C55E',
    border: '#333333',
  },
  fonts: {
    body: "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif",
  },
  shadows: {
    card: '0 4px 24px rgba(0, 0, 0, 0.25)',
    elevated: '0 8px 32px rgba(200, 16, 46, 0.15)',
  },
  radius: {
    sm: '6px',
    md: '10px',
    lg: '16px',
    xl: '24px',
  },
};

export type UserRole = 'admin' | 'operational';

export interface User {
  id: string;
  email: string;
  name: string;
  role: UserRole;
}
