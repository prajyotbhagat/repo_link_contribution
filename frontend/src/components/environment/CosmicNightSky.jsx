import { useMemo } from 'react';

function createRng(seed) {
  let state = seed >>> 0;
  return () => {
    state = (state * 1664525 + 1013904223) >>> 0;
    return state / 4294967296;
  };
}

const STAR_TINTS = ['#ffffff', '#e6f4ff', '#d8f9ff', '#ebe4ff', '#fff4dc', '#c7f9ee'];

function buildStarLayer(seed, count, width, height, minR, maxR, minO, maxO) {
  const rand = createRng(seed);
  const stars = [];
  for (let i = 0; i < count; i++) {
    stars.push({
      cx: Number((rand() * width).toFixed(1)),
      cy: Number((rand() * height).toFixed(1)),
      r: Number((minR + rand() * (maxR - minR)).toFixed(2)),
      opacity: Number((minO + rand() * (maxO - minO)).toFixed(2)),
      fill: STAR_TINTS[Math.floor(rand() * STAR_TINTS.length)],
    });
  }
  return stars;
}

export default function CosmicNightSky({ active }) {
  const { farStars, midStars, nearStars, twinkleA, twinkleB, heroStars, dustMotes } = useMemo(() => {
    return {
      // Three prime-sized tiled SVG patterns render ~2,400+ crisp stars with minimal DOM nodes
      farStars: buildStarLayer(101, 210, 520, 480, 0.45, 0.95, 0.25, 0.65),
      midStars: buildStarLayer(202, 130, 610, 530, 0.65, 1.25, 0.38, 0.82),
      nearStars: buildStarLayer(303, 75, 470, 410, 0.85, 1.6, 0.52, 0.95),
      twinkleA: buildStarLayer(404, 52, 640, 460, 0.75, 1.5, 0.4, 0.95),
      twinkleB: buildStarLayer(505, 44, 590, 510, 0.7, 1.45, 0.35, 0.9),
      heroStars: Array.from({ length: 18 }, (_, i) => {
        const rand = createRng(700 + i * 37);
        return {
          id: i,
          left: `${(4 + rand() * 92).toFixed(2)}%`,
          top: `${(4 + rand() * 88).toFixed(2)}%`,
          size: `${(2 + rand() * 2.6).toFixed(1)}px`,
          delay: `${(-rand() * 7).toFixed(2)}s`,
          duration: `${(3.2 + rand() * 4.2).toFixed(2)}s`,
          color: STAR_TINTS[Math.floor(rand() * STAR_TINTS.length)],
        };
      }),
      dustMotes: Array.from({ length: 14 }, (_, i) => {
        const rand = createRng(900 + i * 29);
        return {
          id: i,
          left: `${(5 + rand() * 90).toFixed(1)}%`,
          top: `${(10 + rand() * 82).toFixed(1)}%`,
          size: `${(1.5 + rand() * 2.5).toFixed(1)}px`,
          delay: `${(-rand() * 14).toFixed(2)}s`,
          duration: `${(16 + rand() * 14).toFixed(2)}s`,
          hue: i % 3 === 0 ? 'aurora' : i % 3 === 1 ? 'cyan' : 'violet',
        };
      }),
    };
  }, []);

  return (
    <div className={`rr-env-layer rr-cosmic ${active ? 'is-active' : 'is-inactive'}`} aria-hidden="true">
      {/* Base midnight-blue & cosmic-purple gradient */}
      <div className="rr-cosmic-base" />

      {/* Subtle Nebula Clouds & Cosmic Dust */}
      <div className="rr-nebula rr-nebula-1" />
      <div className="rr-nebula rr-nebula-2" />
      <div className="rr-nebula rr-nebula-3" />

      {/* Parallax Starfields (thousands of crisp stars via tiled SVG patterns) */}
      <svg className="rr-starfield-svg" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg" focusable="false">
        <defs>
          <pattern id="rr-stars-far" width="520" height="480" patternUnits="userSpaceOnUse">
            {farStars.map((s, idx) => (
              <circle key={idx} cx={s.cx} cy={s.cy} r={s.r} fill={s.fill} opacity={s.opacity} />
            ))}
          </pattern>
          <pattern id="rr-stars-mid" width="610" height="530" patternUnits="userSpaceOnUse">
            {midStars.map((s, idx) => (
              <circle key={idx} cx={s.cx} cy={s.cy} r={s.r} fill={s.fill} opacity={s.opacity} />
            ))}
          </pattern>
          <pattern id="rr-stars-near" width="470" height="410" patternUnits="userSpaceOnUse">
            {nearStars.map((s, idx) => (
              <circle key={idx} cx={s.cx} cy={s.cy} r={s.r} fill={s.fill} opacity={s.opacity} />
            ))}
          </pattern>
          <pattern id="rr-stars-twinkle-a" width="640" height="460" patternUnits="userSpaceOnUse">
            {twinkleA.map((s, idx) => (
              <circle key={idx} cx={s.cx} cy={s.cy} r={s.r} fill={s.fill} opacity={s.opacity} />
            ))}
          </pattern>
          <pattern id="rr-stars-twinkle-b" width="590" height="510" patternUnits="userSpaceOnUse">
            {twinkleB.map((s, idx) => (
              <circle key={idx} cx={s.cx} cy={s.cy} r={s.r} fill={s.fill} opacity={s.opacity} />
            ))}
          </pattern>
        </defs>

        <rect className="rr-star-plane rr-star-plane-far" width="110%" height="110%" x="-5%" y="-5%" fill="url(#rr-stars-far)" />
        <rect className="rr-star-plane rr-star-plane-mid" width="110%" height="110%" x="-5%" y="-5%" fill="url(#rr-stars-mid)" />
        <rect className="rr-star-plane rr-star-plane-near" width="110%" height="110%" x="-5%" y="-5%" fill="url(#rr-stars-near)" />
        <rect className="rr-star-twinkle rr-star-twinkle-a" width="100%" height="100%" fill="url(#rr-stars-twinkle-a)" />
        <rect className="rr-star-twinkle rr-star-twinkle-b" width="100%" height="100%" fill="url(#rr-stars-twinkle-b)" />
      </svg>

      {/* Individually twinkling bright sparkle stars */}
      <div className="rr-hero-stars">
        {heroStars.map((star) => (
          <span
            key={star.id}
            className="rr-hero-star"
            style={{
              left: star.left,
              top: star.top,
              width: star.size,
              height: star.size,
              backgroundColor: star.color,
              boxShadow: `0 0 8px 1px ${star.color}`,
              animationDelay: star.delay,
              animationDuration: star.duration,
            }}
          />
        ))}
      </div>

      {/* Flowing Aurora Borealis (Northern Lights) */}
      <div className="rr-aurora-wrap">
        <div className="rr-aurora-ribbon rr-aurora-emerald" />
        <div className="rr-aurora-ribbon rr-aurora-cyan" />
        <div className="rr-aurora-ribbon rr-aurora-violet" />
        <div className="rr-aurora-curtain" />
      </div>

      {/* Subtle Realistic Planets with Atmospheric Glows & Rings */}
      <div className="rr-planets">
        {/* Ringed Saturn-like gas giant (upper right) */}
        <svg className="rr-planet rr-planet-saturn" viewBox="0 0 320 220" xmlns="http://www.w3.org/2000/svg" focusable="false">
          <defs>
            <radialGradient id="rr-saturn-halo" cx="50%" cy="50%" r="50%">
              <stop offset="35%" stopColor="#6366f1" stopOpacity="0.22" />
              <stop offset="68%" stopColor="#22d3ee" stopOpacity="0.08" />
              <stop offset="100%" stopColor="#090c22" stopOpacity="0" />
            </radialGradient>
            <radialGradient id="rr-saturn-body" cx="34%" cy="32%" r="72%">
              <stop offset="0%" stopColor="#d9e7ff" />
              <stop offset="22%" stopColor="#8da8f7" />
              <stop offset="48%" stopColor="#4c4598" />
              <stop offset="76%" stopColor="#1e1b4b" />
              <stop offset="100%" stopColor="#090c20" />
            </radialGradient>
            <linearGradient id="rr-saturn-ring" x1="0%" y1="50%" x2="100%" y2="50%">
              <stop offset="0%" stopColor="#67e8f9" stopOpacity="0.06" />
              <stop offset="22%" stopColor="#a5b4fc" stopOpacity="0.45" />
              <stop offset="45%" stopColor="#e0e7ff" stopOpacity="0.34" />
              <stop offset="72%" stopColor="#34d399" stopOpacity="0.28" />
              <stop offset="100%" stopColor="#818cf8" stopOpacity="0.06" />
            </linearGradient>
            <clipPath id="rr-saturn-clip">
              <circle cx="160" cy="110" r="56" />
            </clipPath>
          </defs>

          <circle cx="160" cy="110" r="96" fill="url(#rr-saturn-halo)" />

          {/* Back half of ring */}
          <g transform="rotate(-17 160 110)">
            <path
              d="M 38 110 A 122 30 0 0 1 282 110"
              fill="none"
              stroke="url(#rr-saturn-ring)"
              strokeWidth="18"
              opacity="0.72"
            />
            <path
              d="M 58 110 A 102 24 0 0 1 262 110"
              fill="none"
              stroke="#c7d2fe"
              strokeWidth="1.5"
              opacity="0.35"
            />
          </g>

          {/* Planet sphere */}
          <circle cx="160" cy="110" r="56" fill="url(#rr-saturn-body)" />
          {/* Atmospheric cloud bands */}
          <g clipPath="url(#rr-saturn-clip)" opacity="0.22">
            <ellipse cx="152" cy="88" rx="70" ry="7" fill="#67e8f9" transform="rotate(-8 152 88)" />
            <ellipse cx="158" cy="108" rx="72" ry="9" fill="#c4b5fd" transform="rotate(-8 158 108)" />
            <ellipse cx="164" cy="128" rx="68" ry="6" fill="#2dd4bf" transform="rotate(-8 164 128)" />
          </g>
          {/* Rim glow */}
          <circle cx="160" cy="110" r="56" fill="none" stroke="#93c5fd" strokeOpacity="0.25" strokeWidth="1.4" />

          {/* Front half of ring */}
          <g transform="rotate(-17 160 110)">
            <path
              d="M 282 110 A 122 30 0 0 1 38 110"
              fill="none"
              stroke="url(#rr-saturn-ring)"
              strokeWidth="18"
              opacity="0.88"
            />
            <path
              d="M 262 110 A 102 24 0 0 1 58 110"
              fill="none"
              stroke="#e0f2fe"
              strokeWidth="1.4"
              opacity="0.45"
            />
          </g>
        </svg>

        {/* Amethyst moon (left mid-upper sky) */}
        <svg className="rr-planet rr-planet-moon" viewBox="0 0 140 140" xmlns="http://www.w3.org/2000/svg" focusable="false">
          <defs>
            <radialGradient id="rr-moon-halo" cx="50%" cy="50%" r="50%">
              <stop offset="40%" stopColor="#a78bfa" stopOpacity="0.26" />
              <stop offset="78%" stopColor="#4f46e5" stopOpacity="0.06" />
              <stop offset="100%" stopColor="#090c22" stopOpacity="0" />
            </radialGradient>
            <radialGradient id="rr-moon-body" cx="30%" cy="28%" r="74%">
              <stop offset="0%" stopColor="#ede9fe" />
              <stop offset="28%" stopColor="#a78bfa" />
              <stop offset="62%" stopColor="#3b2f73" />
              <stop offset="100%" stopColor="#0c0e24" />
            </radialGradient>
          </defs>
          <circle cx="70" cy="70" r="62" fill="url(#rr-moon-halo)" />
          <circle cx="70" cy="70" r="30" fill="url(#rr-moon-body)" />
          <circle cx="61" cy="60" r="4.2" fill="#2e235c" opacity="0.3" />
          <circle cx="79" cy="73" r="5.5" fill="#1e1b4b" opacity="0.26" />
          <circle cx="64" cy="80" r="2.8" fill="#1e1b4b" opacity="0.25" />
          <circle cx="70" cy="70" r="30" fill="none" stroke="#ddd6fe" strokeOpacity="0.28" strokeWidth="1" />
        </svg>

        {/* Distant cyan exoplanet (lower right) */}
        <svg className="rr-planet rr-planet-exo" viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg" focusable="false">
          <defs>
            <radialGradient id="rr-exo-halo" cx="50%" cy="50%" r="50%">
              <stop offset="38%" stopColor="#22d3ee" stopOpacity="0.22" />
              <stop offset="76%" stopColor="#10b981" stopOpacity="0.06" />
              <stop offset="100%" stopColor="#060918" stopOpacity="0" />
            </radialGradient>
            <radialGradient id="rr-exo-body" cx="35%" cy="28%" r="72%">
              <stop offset="0%" stopColor="#cffafe" />
              <stop offset="32%" stopColor="#2dd4bf" />
              <stop offset="68%" stopColor="#164e63" />
              <stop offset="100%" stopColor="#061224" />
            </radialGradient>
          </defs>
          <circle cx="60" cy="60" r="54" fill="url(#rr-exo-halo)" />
          <circle cx="60" cy="60" r="22" fill="url(#rr-exo-body)" />
          <circle cx="60" cy="60" r="22" fill="none" stroke="#a5f3fc" strokeOpacity="0.28" strokeWidth="1" />
        </svg>
      </div>

      {/* Occasional Shooting Stars */}
      <div className="rr-shooting-stars">
        <span className="rr-meteor rr-meteor-1" />
        <span className="rr-meteor rr-meteor-2" />
        <span className="rr-meteor rr-meteor-3" />
        <span className="rr-meteor rr-meteor-4" />
      </div>

      {/* Slow drifting cosmic dust motes */}
      <div className="rr-cosmic-dust">
        {dustMotes.map((mote) => (
          <span
            key={mote.id}
            className={`rr-dust-mote is-${mote.hue}`}
            style={{
              left: mote.left,
              top: mote.top,
              width: mote.size,
              height: mote.size,
              animationDelay: mote.delay,
              animationDuration: mote.duration,
            }}
          />
        ))}
      </div>
    </div>
  );
}
