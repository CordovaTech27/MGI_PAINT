import { TraceColourSettingsCard } from './TraceColourSettingsCard';
import './SettingsPage.css';

export function ReferencePage() {
  return (
    <div className="settings-page">
      <div className="settings-page-bg" aria-hidden="true">
        <img src="/mg-img-dsc-0202.webp" alt="" className="settings-page-bg-image" />
        <div className="settings-page-overlay" />
      </div>

      <div className="settings-page-content">
        <div className="reference-page">
          <TraceColourSettingsCard />
        </div>
      </div>
    </div>
  );
}
