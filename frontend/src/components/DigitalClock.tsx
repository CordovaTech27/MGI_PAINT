import { useState, useEffect } from 'react';
import './DigitalClock.css';

function HomeIcon() {
  return (
    <svg className="digital-clock__title-icon" width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path
        d="M4 10.5 12 4l8 6.5V19a1.5 1.5 0 0 1-1.5 1.5H15v-5.5H9V20.5H5.5A1.5 1.5 0 0 1 4 19v-8.5Z"
        stroke="currentColor"
        strokeWidth="1.75"
        strokeLinejoin="round"
      />
    </svg>
  );
}
interface DigitalClockProps {
  title?: string;
  greeting?: string;
  userName?: string;
  layout?: 'compact' | 'banner';
  showTitleIcon?: boolean;
}

export function DigitalClock({ title, greeting, userName, layout = 'compact', showTitleIcon = false }: DigitalClockProps) {
  const [now, setNow] = useState(new Date());

  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(id);
  }, []);

  const time = now.toLocaleTimeString('en-GB', {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  });

  const date = now.toLocaleDateString('en-GB', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    year: 'numeric',
  });

  const showGreetingBlock = title || greeting || userName || layout === 'banner';
  const roleLabel = userName ?? 'Operator';

  return (
    <div className={`digital-clock${layout === 'banner' ? ' digital-clock--banner' : ''}`} aria-live="polite">
      {showGreetingBlock && (
        <div className="digital-clock__greeting">
          {layout === 'banner' && title ? (
            <>
              <div className="digital-clock__title-wrap">
                {showTitleIcon && <HomeIcon />}
                <span className="digital-clock__title">{title}</span>
              </div>
              <span className="digital-clock__divider" aria-hidden="true">
                |
              </span>
              <div className="digital-clock__greeting-meta">
                {greeting && <span className="digital-clock__hello">{greeting}</span>}
                <span className="digital-clock__user">{roleLabel}</span>
              </div>
            </>
          ) : (
            <>
              {greeting && <span className="digital-clock__hello">{greeting}{userName ? ',' : ''}</span>}
              {userName && <span className="digital-clock__user">{userName}</span>}
            </>
          )}
        </div>
      )}
      <div className="digital-clock__datetime">
        <span className="digital-clock__time">{time}</span>
        <span className="digital-clock__date">{date}</span>
      </div>
      <div className="digital-clock__logo mg-logo-badge mg-logo-badge--sm">
        <img src="/logomg.webp" alt="Morris Garage" className="mg-logo" />
      </div>
    </div>
  );
}
