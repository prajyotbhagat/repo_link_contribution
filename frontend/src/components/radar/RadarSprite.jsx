import { RADAR_SPRITE_MAP } from './radarSprites';

export default function RadarSprite({
  expression = 'idle',
  size = 76,
  className = '',
  alt = 'Radar Octocat companion',
}) {
  const safeExpr = RADAR_SPRITE_MAP[expression] ? expression : 'idle';

  if (safeExpr === 'walking') {
    return (
      <span
        className={`rr-radar-sprite-strip is-walk ${className}`}
        style={{ width: size, height: size }}
        role="img"
        aria-label={`${alt} (walking)`}
      />
    );
  }

  if (safeExpr === 'running') {
    return (
      <span
        className={`rr-radar-sprite-strip is-run ${className}`}
        style={{ width: size, height: size }}
        role="img"
        aria-label={`${alt} (running)`}
      />
    );
  }

  if (safeExpr === 'idle') {
    return (
      <span
        className={`rr-radar-sprite-strip is-idle ${className}`}
        style={{ width: size, height: size }}
        role="img"
        aria-label={`${alt} (idle)`}
      />
    );
  }

  return (
    <span
      className={`rr-radar-sprite-box state-${safeExpr} ${className}`}
      style={{ width: size, height: size }}
    >
      <img
        src={RADAR_SPRITE_MAP[safeExpr]}
        alt={`${alt} (${safeExpr})`}
        width={size}
        height={size}
        loading="lazy"
        draggable={false}
      />
      {safeExpr === 'sleeping' && (
        <img
          src="/radar/prop-zzz.png"
          alt=""
          aria-hidden="true"
          className="rr-radar-zzz-prop"
          loading="lazy"
          draggable={false}
        />
      )}
    </span>
  );
}
