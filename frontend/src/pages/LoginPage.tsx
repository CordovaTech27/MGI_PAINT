import { FormEvent, useState } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { AppFooter } from '../components/AppFooter';
import { APP_NAME } from '../theme/branding';
import './LoginPage.css';

function EmailIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path
        d="M4 6h16a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2Z"
        stroke="currentColor"
        strokeWidth="1.75"
      />
      <path d="m4 8 8 5 8-5" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" />
    </svg>
  );
}

function LockIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <rect x="5" y="11" width="14" height="10" rx="2" stroke="currentColor" strokeWidth="1.75" />
      <path
        d="M8 11V8a4 4 0 0 1 8 0v3"
        stroke="currentColor"
        strokeWidth="1.75"
        strokeLinecap="round"
      />
    </svg>
  );
}

function EyeIcon({ open }: { open: boolean }) {
  if (open) {
    return (
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <path
          d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7Z"
          stroke="currentColor"
          strokeWidth="1.75"
        />
        <circle cx="12" cy="12" r="3" stroke="currentColor" strokeWidth="1.75" />
      </svg>
    );
  }
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path d="M3 3l18 18" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" />
      <path
        d="M10.6 10.6A3 3 0 0 0 12 15a3 3 0 0 0 2.4-1.2M6.7 6.7C4.6 8.1 3 10.2 2 12s3.5 7 10 7c1.8 0 3.4-.4 4.8-1.1M14.1 5.2A10.7 10.7 0 0 1 22 12s-1.2 2.4-3.2 4.2"
        stroke="currentColor"
        strokeWidth="1.75"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function LoginPage() {
  const { user, login, loginAsOperator, loading } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  if (loading) {
    return (
      <div className="login-page login-page--loading">
        <div className="login-spinner" aria-label="Loading" />
      </div>
    );
  }

  if (user) return <Navigate to="/home" replace />;

  async function handleOperatorLogin() {
    setError('');
    setSubmitting(true);
    try {
      await loginAsOperator();
      navigate('/home');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Operator login failed');
    } finally {
      setSubmitting(false);
    }
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      await login(email, password);
      navigate('/home');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Login failed');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="login-page">
      <div className="login-bg" aria-hidden="true">
        <img src="/mg-motor.webp" alt="" className="login-bg-image" />
        <div className="login-bg-overlay" />
        <div className="login-bg-vignette" />
      </div>

      <section className="login-hero">
        <div className="login-hero-content">
          <div className="mg-logo-badge mg-logo-badge--xl">
            <img src="/logomg.webp" alt="" className="mg-logo" />
          </div>
          <p className="login-hero-eyebrow anim-form">Morris Garage</p>
          <h1 className="login-hero-title anim-form">{APP_NAME}</h1>
          <p className="login-hero-tagline anim-form">
            Secure access to paint colour inspection, analytics, and reporting.
          </p>

          <ul className="login-hero-features">
            <li className="anim-form">Live Basler camera colour inspection</li>
            <li className="anim-form">Role-based admin & operations access</li>
            <li className="anim-form">Centralized reports and analytics</li>
          </ul>
        </div>
      </section>

      <section className="login-panel">
        <div className="login-glass-card">
          <div className="login-panel-header anim-form">
            <h2>Welcome back</h2>
            <p>Sign in to your account to continue</p>
          </div>

          <form onSubmit={handleSubmit} className="login-form">
            {error && (
              <div className="login-error anim-error" role="alert">
                {error}
              </div>
            )}

            <div className="form-field anim-form">
              <label htmlFor="email">Email address</label>
              <div className="input-wrap">
                <span className="input-icon"><EmailIcon /></span>
                <input
                  id="email"
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="name@company.com"
                  required
                  autoFocus
                  autoComplete="email"
                />
              </div>
            </div>

            <div className="form-field anim-form">
              <label htmlFor="password">Password</label>
              <div className="input-wrap">
                <span className="input-icon"><LockIcon /></span>
                <input
                  id="password"
                  type={showPassword ? 'text' : 'password'}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter your password"
                  required
                  autoComplete="current-password"
                />
                <button
                  type="button"
                  className="input-toggle"
                  onClick={() => setShowPassword((v) => !v)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                >
                  <EyeIcon open={showPassword} />
                </button>
              </div>
            </div>

            <button type="submit" className="login-btn anim-form" disabled={submitting}>
              {submitting ? (
                <>
                  <span className="login-btn-spinner" />
                  Signing in...
                </>
              ) : (
                'Sign in'
              )}
            </button>

            <div className="login-operator-card anim-form">
              <button type="button" className="login-operator-btn" onClick={handleOperatorLogin}>
                Login as Operator
              </button>
            </div>
          </form>

          <AppFooter className="app-footer--login anim-form" />
        </div>
      </section>
    </div>
  );
}
