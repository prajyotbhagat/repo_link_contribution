import { useEffect, useState } from 'react';
import { useApp } from '../../contexts/app';
import CosmicNightSky from './CosmicNightSky';
import DreamyBlueSky from './DreamyBlueSky';

export default function UniverseBackdrop() {
  const { theme } = useApp();
  const [tabHidden, setTabHidden] = useState(
    typeof document !== 'undefined' ? document.hidden : false
  );

  useEffect(() => {
    const onVisibilityChange = () => setTabHidden(document.hidden);
    document.addEventListener('visibilitychange', onVisibilityChange);
    return () => document.removeEventListener('visibilitychange', onVisibilityChange);
  }, []);

  const isDark = theme !== 'light';

  return (
    <div
      className={`rr-universe-backdrop ${isDark ? 'is-dark' : 'is-light'} ${tabHidden ? 'is-paused' : ''}`}
      aria-hidden="true"
    >
      <CosmicNightSky active={isDark} />
      <DreamyBlueSky active={!isDark} />
    </div>
  );
}
