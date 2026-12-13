export const LANGUAGE_COLORS = {
  Python: '#3572A5',
  JavaScript: '#f1e05a',
  TypeScript: '#3178c6',
  Go: '#00ADD8',
  Rust: '#dea584',
  Java: '#b07219',
  'C++': '#f34b7d',
  C: '#555555',
  Ruby: '#701516',
  PHP: '#4F5D95',
  Shell: '#89e051',
  Markdown: '#083fa1',
  HTML: '#e34c26',
  CSS: '#563d7c',
  Swift: '#F05138',
  Kotlin: '#A97BFF',
  Dart: '#00B4AB',
};

export function getLanguageColor(language) {
  if (!language) return '#7C7C8E';
  return LANGUAGE_COLORS[language] || '#8B5CF6';
}

export function formatCompactNumber(value) {
  const n = Number(value ?? 0);
  if (Number.isNaN(n)) return '0';
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}k`;
  return String(n);
}

export function formatRelativeDate(isoString) {
  if (!isoString) return 'Unknown';
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return 'Unknown';
  const diffMs = Date.now() - date.getTime();
  const diffMins = Math.floor(diffMs / 60000);
  if (diffMins < 1) return 'just now';
  if (diffMins < 60) return `${diffMins}m ago`;
  const diffHours = Math.floor(diffMins / 60);
  if (diffHours < 24) return `${diffHours}h ago`;
  const diffDays = Math.floor(diffHours / 24);
  if (diffDays < 30) return `${diffDays}d ago`;
  const diffMonths = Math.floor(diffDays / 30);
  if (diffMonths < 12) return `${diffMonths}mo ago`;
  return `${Math.floor(diffMonths / 12)}y ago`;
}

export function daysSince(isoString) {
  if (!isoString) return Infinity;
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return Infinity;
  return Math.max(0, (Date.now() - date.getTime()) / (1000 * 60 * 60 * 24));
}

export function getScoreTone(score) {
  const s = Number(score || 0);
  if (s >= 75) return 'high';
  if (s >= 50) return 'mid';
  return 'low';
}

export function clampScore(value) {
  return Math.min(100, Math.max(0, Number(value || 0)));
}

export function computeLanguageStats(repos) {
  const map = new Map();
  for (const repo of repos || []) {
    if (!repo.language) continue;
    const entry = map.get(repo.language) || {
      language: repo.language,
      count: 0,
      stars: 0,
      scoreSum: 0,
      recentIssues: 0,
    };
    entry.count += 1;
    entry.stars += Number(repo.stars || 0);
    entry.scoreSum += Number(repo.final_score || 0);
    entry.recentIssues += Number(repo.recent_issues_count || 0);
    map.set(repo.language, entry);
  }
  const total = repos?.length || 1;
  return Array.from(map.values())
    .map((entry) => ({
      ...entry,
      avgScore: entry.count ? entry.scoreSum / entry.count : 0,
      share: Math.round((entry.count / total) * 100),
      color: getLanguageColor(entry.language),
    }))
    .sort((a, b) => b.count - a.count);
}

export function computeTopicStats(repos) {
  const map = new Map();
  for (const repo of repos || []) {
    for (const topic of repo.topics || []) {
      const clean = String(topic || '').trim();
      if (!clean) continue;
      const entry = map.get(clean) || { topic: clean, count: 0, stars: 0, scoreSum: 0 };
      entry.count += 1;
      entry.stars += Number(repo.stars || 0);
      entry.scoreSum += Number(repo.final_score || 0);
      map.set(clean, entry);
    }
  }
  return Array.from(map.values())
    .map((entry) => ({
      ...entry,
      avgScore: entry.count ? entry.scoreSum / entry.count : 0,
    }))
    .sort((a, b) => b.count - a.count || b.stars - a.stars);
}
