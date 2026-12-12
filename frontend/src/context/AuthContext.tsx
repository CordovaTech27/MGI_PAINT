import { createContext, useContext, useState, useEffect, ReactNode } from 'react';
import { User } from '../theme/mgTheme';

const OPERATOR_SESSION_KEY = 'mg_operator';

interface AuthContextType {
  user: User | null;
  token: string | null;
  isOperator: boolean;
  login: (email: string, password: string) => Promise<void>;
  loginAsOperator: () => Promise<void>;
  logout: () => void;
  loading: boolean;
}

const AuthContext = createContext<AuthContextType | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [token, setToken] = useState<string | null>(localStorage.getItem('mg_token'));
  const [isOperator, setIsOperator] = useState(() => sessionStorage.getItem(OPERATOR_SESSION_KEY) === '1');
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!token) {
      setLoading(false);
      return;
    }

    fetch('/api/auth/me', {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((res) => {
        if (!res.ok) throw new Error('Unauthorized');
        return res.json();
      })
      .then((data) => {
        setUser(data.user);
        const operatorSession = sessionStorage.getItem(OPERATOR_SESSION_KEY) === '1';
        setIsOperator(operatorSession || data.user?.role === 'operational');
      })
      .catch(() => {
        localStorage.removeItem('mg_token');
        sessionStorage.removeItem(OPERATOR_SESSION_KEY);
        setToken(null);
        setUser(null);
        setIsOperator(false);
      })
      .finally(() => setLoading(false));
  }, [token]);

  // A token rejected later (expired, or the server's JWT secret changed) must end the
  // session; otherwise every poll keeps failing with 401 and the page never recovers.
  useEffect(() => {
    if (!token) return;
    const originalFetch = window.fetch;
    window.fetch = async (input, init) => {
      const res = await originalFetch(input, init);
      const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
      if (res.status === 401 && url.includes('/api/') && !url.includes('/api/auth/')) {
        localStorage.removeItem('mg_token');
        sessionStorage.removeItem(OPERATOR_SESSION_KEY);
        setToken(null);
        setUser(null);
        setIsOperator(false);
      }
      return res;
    };
    return () => {
      window.fetch = originalFetch;
    };
  }, [token]);

  async function login(email: string, password: string) {
    const res = await fetch('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password }),
    });

    if (!res.ok) {
      const data = await res.json();
      throw new Error(data.error || 'Login failed');
    }

    const data = await res.json();
    sessionStorage.removeItem(OPERATOR_SESSION_KEY);
    setIsOperator(data.user?.role === 'operational');
    localStorage.setItem('mg_token', data.token);
    setToken(data.token);
    setUser(data.user);
  }

  async function loginAsOperator() {
    const res = await fetch('/api/auth/operator', {
      method: 'POST',
      headers: { Accept: 'application/json' },
    });

    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(data.error || data.detail?.error || 'Operator login failed');
    }

    const data = await res.json();
    sessionStorage.setItem(OPERATOR_SESSION_KEY, '1');
    setIsOperator(true);
    localStorage.setItem('mg_token', data.token);
    setToken(data.token);
    setUser(data.user);
  }

  function logout() {
    localStorage.removeItem('mg_token');
    sessionStorage.removeItem(OPERATOR_SESSION_KEY);
    setToken(null);
    setUser(null);
    setIsOperator(false);
  }

  return (
    <AuthContext.Provider value={{ user, token, isOperator, login, loginAsOperator, logout, loading }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within AuthProvider');
  return ctx;
}
