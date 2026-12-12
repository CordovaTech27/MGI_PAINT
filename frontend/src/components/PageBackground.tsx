import { ReactNode } from 'react';
import './PageBackground.css';

/** Same full-bleed car background + light overlay used on VIN suite pages. */
export function PageBackground({ children }: { children?: ReactNode }) {
  return (
    <div className="app-page">
      <div className="app-page-bg" aria-hidden="true">
        <img src="/mg-img-dsc-0202.webp" alt="" className="app-page-bg-image" />
        <div className="app-page-overlay" />
      </div>
      <div className="app-page-content">{children}</div>
    </div>
  );
}
