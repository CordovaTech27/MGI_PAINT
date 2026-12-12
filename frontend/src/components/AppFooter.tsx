import { COPYRIGHT } from '../theme/branding';
import './AppFooter.css';

export function AppFooter({ className = '' }: { className?: string }) {
  return (
    <footer className={`app-footer ${className}`.trim()}>
      <span>{COPYRIGHT}</span>
    </footer>
  );
}
