import { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useApp } from '../../contexts/app';
import { formatCompactNumber } from '../../utils/repos';
import {
  IconActivity,
  IconBookmark,
  IconClock,
  IconCode,
  IconCompass,
  IconFlame,
  IconGitHub,
  IconHome,
  IconSearch,
  IconSettings,
  IconSparkles,
  IconStar,
  IconTag,
  IconX,
} from './Icons';

const NAV_COMMANDS = [
  { id: 'nav-home', label: 'Go to Overview', hint: 'Dashboard', to: '/', icon: IconHome },
  { id: 'nav-discover', label: 'Go to Discover', hint: 'Search & Filter', to: '/discover', icon: IconCompass },
  { id: 'nav-live', label: 'Live GitHub Search', hint: 'Fetch Fresh Repo', to: '/live-search', icon: IconGitHub },
  { id: 'nav-trending', label: 'Go to Trending', hint: 'Top Ranked', to: '/trending', icon: IconFlame },
  { id: 'nav-rec', label: 'Go to Recommendations', hint: 'Personalized Issues', to: '/recommendations', icon: IconSparkles },
  { id: 'nav-lang', label: 'Explore by Language', hint: 'Language Analytics', to: '/languages', icon: IconCode },
  { id: 'nav-topics', label: 'Explore by Topics', hint: 'Topic Directory', to: '/topics', icon: IconTag },
  { id: 'nav-saved', label: 'Saved Repositories & Issues', hint: 'Watchlist', to: '/saved', icon: IconBookmark },
  { id: 'nav-recent', label: 'Recently Viewed', hint: 'History', to: '/recent', icon: IconClock },
  { id: 'nav-activity', label: 'Activity Stream', hint: 'Recent Commits & Issues', to: '/activity', icon: IconActivity },
  { id: 'nav-settings', label: 'Profile & Settings', hint: 'Preferences', to: '/settings', icon: IconSettings },
];

export default function CommandPalette() {
  const { commandOpen } = useApp();
  if (!commandOpen) return null;
  return <CommandPaletteDialog />;
}

function CommandPaletteDialog() {
  const navigate = useNavigate();
  const { setCommandOpen, repos, languageStats, topicStats, recordRecentRepo, recordSearch } = useApp();
  const [query, setQuery] = useState('');
  const [activeIndex, setActiveIndex] = useState(0);

  useEffect(() => {
    const onKeyDown = (e) => {
      if (e.key === 'Escape') setCommandOpen(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [setCommandOpen]);

  const results = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = [];

    if (!q) {
      NAV_COMMANDS.slice(0, 6).forEach((item) => list.push({ type: 'nav', ...item }));
      repos.slice(0, 5).forEach((repo) => list.push({ type: 'repo', id: `repo-${repo.id}`, repo }));
      return list;
    }

    const matchedRepos = repos
      .filter(
        (r) =>
          (r.full_name || '').toLowerCase().includes(q) ||
          (r.description || '').toLowerCase().includes(q) ||
          (r.language || '').toLowerCase().includes(q) ||
          (r.topics || []).some((t) => String(t).toLowerCase().includes(q))
      )
      .slice(0, 7);

    matchedRepos.forEach((repo) => list.push({ type: 'repo', id: `repo-${repo.id}`, repo }));

    const matchedLangs = languageStats
      .filter((l) => l.language.toLowerCase().includes(q))
      .slice(0, 3);
    matchedLangs.forEach((l) =>
      list.push({
        type: 'lang',
        id: `lang-${l.language}`,
        label: `Filter language: ${l.language}`,
        hint: `${l.count} repos`,
        language: l.language,
      })
    );

    const matchedTopics = topicStats
      .filter((t) => t.topic.toLowerCase().includes(q))
      .slice(0, 3);
    matchedTopics.forEach((t) =>
      list.push({
        type: 'topic',
        id: `topic-${t.topic}`,
        label: `Explore topic: #${t.topic}`,
        hint: `${t.count} repos`,
        topic: t.topic,
      })
    );

    NAV_COMMANDS.filter((n) => n.label.toLowerCase().includes(q) || n.hint.toLowerCase().includes(q))
      .slice(0, 3)
      .forEach((item) => list.push({ type: 'nav', ...item }));

    list.push({
      type: 'live',
      id: 'live-github-search',
      label: `Fetch "${query.trim()}" live from GitHub`,
      hint: 'Live API',
      query: query.trim(),
      icon: IconGitHub,
    });

    list.push({
      type: 'search',
      id: 'ai-search',
      label: `Run AI search for "${query.trim()}"`,
      hint: 'Discover',
      query: query.trim(),
    });

    return list;
  }, [query, repos, languageStats, topicStats]);

  const executeItem = (item) => {
    if (!item) return;
    setCommandOpen(false);
    if (item.type === 'nav') {
      navigate(item.to);
    } else if (item.type === 'repo') {
      recordRecentRepo(item.repo);
      navigate(`/repo/${item.repo.id}`);
    } else if (item.type === 'lang') {
      navigate(`/discover?language=${encodeURIComponent(item.language)}`);
    } else if (item.type === 'topic') {
      navigate(`/discover?topic=${encodeURIComponent(item.topic)}`);
    } else if (item.type === 'live') {
      navigate(`/live-search?name=${encodeURIComponent(item.query)}`);
    } else if (item.type === 'search') {
      recordSearch(item.query);
      navigate(`/discover?q=${encodeURIComponent(item.query)}`);
    }
  };

  const handleKeyDown = (e) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActiveIndex((i) => Math.min(results.length - 1, i + 1));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActiveIndex((i) => Math.max(0, i - 1));
    } else if (e.key === 'Enter') {
      e.preventDefault();
      executeItem(results[activeIndex] || results[0]);
    }
  };

  return (
    <div className="rr-modal-backdrop" onClick={(e) => e.target === e.currentTarget && setCommandOpen(false)}>
      <div className="rr-cmdk" role="dialog" aria-modal="true" aria-label="Command palette">
        <div className="rr-cmdk-input-row">
          <IconSearch size={16} className="rr-cmdk-icon" />
          <input
            autoFocus
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setActiveIndex(0);
            }}
            onKeyDown={handleKeyDown}
            placeholder="Search repositories, languages, topics, or jump to a page…"
            aria-label="Command palette search"
          />
          <button
            type="button"
            className="rr-icon-btn"
            onClick={() => setCommandOpen(false)}
            aria-label="Close command palette"
          >
            <IconX size={15} />
          </button>
        </div>

        <div className="rr-cmdk-list" role="listbox">
          {results.map((item, idx) => {
            const active = idx === activeIndex;
            if (item.type === 'repo') {
              return (
                <button
                  key={item.id}
                  type="button"
                  role="option"
                  aria-selected={active}
                  className={`rr-cmdk-item ${active ? 'is-active' : ''}`}
                  onMouseEnter={() => setActiveIndex(idx)}
                  onClick={() => executeItem(item)}
                >
                  <div className="rr-cmdk-main">
                    <span className="rr-cmdk-title">{item.repo.full_name}</span>
                    <span className="rr-cmdk-sub">{item.repo.description || 'Repository'}</span>
                  </div>
                  <div className="rr-cmdk-meta rr-mono">
                    {item.repo.language && <span>{item.repo.language}</span>}
                    <span>
                      <IconStar size={12} /> {formatCompactNumber(item.repo.stars)}
                    </span>
                  </div>
                </button>
              );
            }

            const Icon = item.icon || IconSearch;
            return (
              <button
                key={item.id}
                type="button"
                role="option"
                aria-selected={active}
                className={`rr-cmdk-item ${active ? 'is-active' : ''}`}
                onMouseEnter={() => setActiveIndex(idx)}
                onClick={() => executeItem(item)}
              >
                <div className="rr-cmdk-main inline">
                  <Icon size={15} />
                  <span className="rr-cmdk-title">{item.label}</span>
                </div>
                <span className="rr-cmdk-hint">{item.hint}</span>
              </button>
            );
          })}
        </div>

        <div className="rr-cmdk-foot">
          <span><kbd>↑↓</kbd> Navigate</span>
          <span><kbd>↵</kbd> Open</span>
          <span><kbd>Esc</kbd> Close</span>
        </div>
      </div>
    </div>
  );
}
