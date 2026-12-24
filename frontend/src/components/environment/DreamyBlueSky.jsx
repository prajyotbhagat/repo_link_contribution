import { useMemo } from 'react';

function CloudShape({ className, variant = 'a', uid }) {
  const gradId = `rr-cloud-grad-${variant}-${uid}`;
  if (variant === 'b') {
    return (
      <svg className={className} viewBox="0 0 340 120" xmlns="http://www.w3.org/2000/svg" focusable="false">
        <defs>
          <linearGradient id={gradId} x1="50%" y1="0%" x2="50%" y2="100%">
            <stop offset="0%" stopColor="#ffffff" stopOpacity="0.96" />
            <stop offset="68%" stopColor="#f2f8ff" stopOpacity="0.88" />
            <stop offset="100%" stopColor="#d4e8ff" stopOpacity="0.72" />
          </linearGradient>
        </defs>
        <path
          fill={`url(#${gradId})`}
          d="M66 102h206c24 0 42-16 42-36 0-18-14-33-33-35-7-17-25-28-46-28-19 0-36 9-44 23-6-3-13-4-20-4-23 0-42 15-47 35-3-1-7-1-10-1-16 0-30 10-34 24-2 0-4-1-6-1-17 0-30 10-30 23h22z"
        />
      </svg>
    );
  }
  if (variant === 'c') {
    return (
      <svg className={className} viewBox="0 0 260 96" xmlns="http://www.w3.org/2000/svg" focusable="false">
        <defs>
          <linearGradient id={gradId} x1="50%" y1="0%" x2="50%" y2="100%">
            <stop offset="0%" stopColor="#ffffff" stopOpacity="0.92" />
            <stop offset="72%" stopColor="#eef6ff" stopOpacity="0.82" />
            <stop offset="100%" stopColor="#cce4ff" stopOpacity="0.62" />
          </linearGradient>
        </defs>
        <path
          fill={`url(#${gradId})`}
          d="M42 82h176c19 0 32-13 32-28 0-14-11-26-26-28-6-14-21-24-39-24-18 0-34 10-40 24-5-2-10-3-16-3-18 0-33 11-37 26-2-1-4-1-7-1-14 0-26 9-29 20-8 1-14 6-14 14z"
        />
      </svg>
    );
  }
  return (
    <svg className={className} viewBox="0 0 420 140" xmlns="http://www.w3.org/2000/svg" focusable="false">
      <defs>
        <linearGradient id={gradId} x1="50%" y1="0%" x2="50%" y2="100%">
          <stop offset="0%" stopColor="#ffffff" stopOpacity="0.98" />
          <stop offset="65%" stopColor="#f5faff" stopOpacity="0.9" />
          <stop offset="100%" stopColor="#d5e9ff" stopOpacity="0.72" />
        </linearGradient>
      </defs>
      <path
        fill={`url(#${gradId})`}
        d="M58 122h302c26 0 46-17 46-38 0-19-16-35-38-38-8-22-30-38-57-38-20 0-38 9-49 23-8-5-18-8-28-8-26 0-48 16-55 38-6-2-12-3-19-3-22 0-41 13-47 31-5-2-11-3-17-3-21 0-38 15-38 36z"
      />
    </svg>
  );
}

export default function DreamyBlueSky({ active }) {
  const particles = useMemo(
    () =>
      Array.from({ length: 18 }, (_, i) => {
        const seed = (i * 73 + 19) % 100;
        const seed2 = (i * 41 + 31) % 100;
        return {
          id: i,
          left: `${6 + (seed * 0.88).toFixed(1)}%`,
          top: `${12 + (seed2 * 0.78).toFixed(1)}%`,
          size: `${3 + (i % 4) * 1.4}px`,
          delay: `${-(i * 1.35).toFixed(2)}s`,
          duration: `${(10 + (i % 6) * 2.4).toFixed(1)}s`,
          tone: i % 3 === 0 ? 'sun' : i % 3 === 1 ? 'pink' : 'mint',
        };
      }),
    []
  );

  return (
    <div className={`rr-env-layer rr-daytime ${active ? 'is-active' : 'is-inactive'}`} aria-hidden="true">
      {/* Base dreamy sky-blue atmospheric gradient */}
      <div className="rr-sky-base" />

      {/* Warm sunlight glow & soft ambient rays */}
      <div className="rr-sun-system">
        <div className="rr-sun-corona" />
        <div className="rr-sun-core" />
        <div className="rr-sun-ray rr-sun-ray-1" />
        <div className="rr-sun-ray rr-sun-ray-2" />
      </div>

      {/* Subtle pastel rainbow arc blended naturally into the sky */}
      <svg className="rr-rainbow-svg" viewBox="0 0 1440 760" preserveAspectRatio="xMidYMax slice" xmlns="http://www.w3.org/2000/svg" focusable="false">
        <defs>
          <filter id="rr-rainbow-soft" x="-15%" y="-15%" width="130%" height="130%">
            <feGaussianBlur stdDeviation="14" />
          </filter>
          <linearGradient id="rr-rainbow-fade" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#fff" stopOpacity="0" />
            <stop offset="16%" stopColor="#fff" stopOpacity="0.95" />
            <stop offset="50%" stopColor="#fff" stopOpacity="1" />
            <stop offset="84%" stopColor="#fff" stopOpacity="0.95" />
            <stop offset="100%" stopColor="#fff" stopOpacity="0" />
          </linearGradient>
          <mask id="rr-rainbow-mask">
            <rect width="1440" height="760" fill="url(#rr-rainbow-fade)" />
          </mask>
        </defs>

        <g mask="url(#rr-rainbow-mask)" filter="url(#rr-rainbow-soft)">
          <path d="M 110 740 A 610 560 0 0 1 1330 740" fill="none" stroke="#fb7185" strokeWidth="22" strokeOpacity="0.34" />
          <path d="M 132 740 A 588 538 0 0 1 1308 740" fill="none" stroke="#fdba74" strokeWidth="22" strokeOpacity="0.34" />
          <path d="M 154 740 A 566 516 0 0 1 1286 740" fill="none" stroke="#fde047" strokeWidth="22" strokeOpacity="0.34" />
          <path d="M 176 740 A 544 494 0 0 1 1264 740" fill="none" stroke="#6ee7b7" strokeWidth="22" strokeOpacity="0.34" />
          <path d="M 198 740 A 522 472 0 0 1 1242 740" fill="none" stroke="#7dd3fc" strokeWidth="22" strokeOpacity="0.36" />
          <path d="M 220 740 A 500 450 0 0 1 1220 740" fill="none" stroke="#c4b5fd" strokeWidth="22" strokeOpacity="0.34" />
        </g>
      </svg>

      {/* Soft atmospheric pastel horizon mist */}
      <div className="rr-sky-mist" />

      {/* Gently drifting layered white clouds */}
      <div className="rr-clouds">
        <div className="rr-cloud-track rr-cloud-track-1">
          <CloudShape className="rr-cloud" variant="a" uid="1" />
        </div>
        <div className="rr-cloud-track rr-cloud-track-2">
          <CloudShape className="rr-cloud" variant="b" uid="2" />
        </div>
        <div className="rr-cloud-track rr-cloud-track-3">
          <CloudShape className="rr-cloud" variant="c" uid="3" />
        </div>
        <div className="rr-cloud-track rr-cloud-track-4">
          <CloudShape className="rr-cloud" variant="a" uid="4" />
        </div>
        <div className="rr-cloud-track rr-cloud-track-5">
          <CloudShape className="rr-cloud" variant="b" uid="5" />
        </div>
        <div className="rr-cloud-track rr-cloud-track-6">
          <CloudShape className="rr-cloud" variant="c" uid="6" />
        </div>
      </div>

      {/* Floating sunlit dust particles */}
      <div className="rr-sun-particles">
        {particles.map((p) => (
          <span
            key={p.id}
            className={`rr-sun-particle is-${p.tone}`}
            style={{
              left: p.left,
              top: p.top,
              width: p.size,
              height: p.size,
              animationDelay: p.delay,
              animationDuration: p.duration,
            }}
          />
        ))}
      </div>
    </div>
  );
}
