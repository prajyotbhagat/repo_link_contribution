import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { fetchRepos } from '../api';
import { useApp } from '../contexts/app';
import AppShell from '../components/ui/AppShell';
import RepoCard from '../components/ui/RepoCard';
import { Button, Dropdown, EmptyState, ErrorState, SkeletonCard } from '../components/ui/Primitives';
import { IconGitHub, IconRefresh, IconSearch, IconSliders, IconX } from '../components/ui/Icons';
import { daysSince } from '../utils/repos';
import { emitRadarEvent, RADAR_EVENTS } from '../utils/radarEvents';

const PAGE_SIZE = 24;

const SORT_OPTIONS = [
  { value: 'relevance', label: 'Sort: Relevance / AI Score' },
  { value: 'stars', label: 'Sort: Most Stars' },
  { value: 'last_commit', label: 'Sort: Recently Updated' },
  { value: 'popularity_score', label: 'Sort: Popularity' },
  { value: 'activity_score', label: 'Sort: Activity Score' },
  { value: 'beginner_score', label: 'Sort: Beginner Friendly' },
  { value: 'doc_score', label: 'Sort: Documentation' },
];

const STAR_OPTIONS = [
  { value: '0', label: 'Stars: Any' },
  { value: '500', label: 'Stars: 500+' },
  { value: '1000', label: 'Stars: 1k+' },
  { value: '5000', label: 'Stars: 5k+' },
  { value: '10000', label: 'Stars: 10k+' },
  { value: '50000', label: 'Stars: 50k+' },
];

const FORK_OPTIONS = [
  { value: '0', label: 'Forks: Any' },
  { value: '100', label: 'Forks: 100+' },
  { value: '500', label: 'Forks: 500+' },
  { value: '1000', label: 'Forks: 1k+' },
  { value: '5000', label: 'Forks: 5k+' },
];

const ACTIVITY_OPTIONS = [
  { value: 'any', label: 'Activity: Any' },
  { value: '7d', label: 'Commit in last 7d' },
  { value: '30d', label: 'Commit in last 30d' },
  { value: 'recent_issues', label: 'Has 5d open issues' },
];

export default function Discover() {
  const [searchParams, setSearchParams] = useSearchParams();
  return (
    <DiscoverContent
      key={searchParams.toString()}
      searchParams={searchParams}
      setSearchParams={setSearchParams}
    />
  );
}

function DiscoverContent({ searchParams, setSearchParams }) {
  const navigate = useNavigate();
  const { repos: catalogRepos, languageStats, topicStats, recordSearch } = useApp();

  const initialQuery = searchParams.get('q') || '';
  const initialLang = searchParams.get('language') || '';
  const initialTopic = searchParams.get('topic') || '';
  const initialActivity = searchParams.get('activity') || 'any';
  const initialBeginner = searchParams.get('filter') === 'beginner';

  const [queryInput, setQueryInput] = useState(initialQuery);
  const [debouncedQuery, setDebouncedQuery] = useState(initialQuery);
  const [language, setLanguage] = useState(initialLang);
  const [topic, setTopic] = useState(initialTopic);
  const [minStars, setMinStars] = useState('0');
  const [minForks, setMinForks] = useState('0');
  const [activity, setActivity] = useState(initialActivity);
  const [beginnerOnly, setBeginnerOnly] = useState(initialBeginner);
  const [sortBy, setSortBy] = useState('relevance');
  const [visibleCount, setVisibleCount] = useState(PAGE_SIZE);

  const [backendState, setBackendState] = useState({ items: [], loading: false, error: '' });
  const abortRef = useRef(null);

  // Debounce search input
  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedQuery(queryInput);
      setVisibleCount(PAGE_SIZE);
    }, 300);
    return () => clearTimeout(timer);
  }, [queryInput]);

  const loadFromBackend = useCallback(async (q, lang) => {
    if (abortRef.current) abortRef.current.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setBackendState((prev) => ({ ...prev, loading: true, error: '' }));
    try {
      const data = await fetchRepos(q, lang, 250, controller.signal);
      if (abortRef.current === controller) {
        setBackendState({ items: Array.isArray(data) ? data : [], loading: false, error: '' });
        if (q.trim()) recordSearch(q.trim());
      }
    } catch (err) {
      if (err.name !== 'AbortError' && abortRef.current === controller) {
        setBackendState({ items: [], loading: false, error: err.message || 'Search failed.' });
      }
    }
  }, [recordSearch]);

  const needsBackendQuery = Boolean(debouncedQuery.trim() || language || catalogRepos.length === 0);

  useEffect(() => {
    if (!needsBackendQuery) return undefined;
    const timer = setTimeout(() => {
      loadFromBackend(debouncedQuery, language);
    }, 0);
    return () => {
      clearTimeout(timer);
      abortRef.current?.abort();
    };
  }, [needsBackendQuery, debouncedQuery, language, loadFromBackend]);

  const results = needsBackendQuery ? backendState.items : catalogRepos;
  const loading = needsBackendQuery ? backendState.loading : false;
  const error = needsBackendQuery ? backendState.error : '';

  const languageOptions = useMemo(
    () => [
      { value: '', label: 'All Languages' },
      ...languageStats.map((l) => ({ value: l.language, label: `${l.language} (${l.count})` })),
    ],
    [languageStats]
  );

  const topicOptions = useMemo(
    () => [
      { value: '', label: 'All Topics' },
      ...topicStats.slice(0, 40).map((t) => ({ value: t.topic, label: `#${t.topic} (${t.count})` })),
    ],
    [topicStats]
  );

  const filteredAndSorted = useMemo(() => {
    const minS = Number(minStars);
    const minF = Number(minForks);
    const qLower = debouncedQuery.trim().toLowerCase();

    const filtered = results.filter((repo) => {
      if (minS > 0 && Number(repo.stars || 0) < minS) return false;
      if (minF > 0 && Number(repo.forks || 0) < minF) return false;
      if (topic && !(repo.topics || []).some((t) => String(t).toLowerCase() === topic.toLowerCase())) {
        return false;
      }
      if (beginnerOnly && Number(repo.good_first_issues_count || 0) <= 0 && Number(repo.beginner_score || 0) <= 0) {
        return false;
      }
      if (activity === '7d' && daysSince(repo.last_commit) > 7) return false;
      if (activity === '30d' && daysSince(repo.last_commit) > 30) return false;
      if (activity === 'recent_issues' && Number(repo.recent_issues_count || 0) <= 0) return false;
      return true;
    });

    if (sortBy === 'relevance') {
      // Preserve backend semantic order when a query is active; otherwise AI score
      if (qLower) return filtered;
      return [...filtered].sort((a, b) => (b.final_score || 0) - (a.final_score || 0));
    }

    if (sortBy === 'last_commit') {
      return [...filtered].sort((a, b) => {
        const ta = a.last_commit ? new Date(a.last_commit).getTime() : 0;
        const tb = b.last_commit ? new Date(b.last_commit).getTime() : 0;
        return tb - ta;
      });
    }

    return [...filtered].sort((a, b) => Number(b[sortBy] || 0) - Number(a[sortBy] || 0));
  }, [results, minStars, minForks, topic, beginnerOnly, activity, sortBy, debouncedQuery]);

  const syncParams = useCallback(
    (overrides = {}) => {
      const next = {
        q: overrides.q !== undefined ? overrides.q : debouncedQuery,
        language: overrides.language !== undefined ? overrides.language : language,
        topic: overrides.topic !== undefined ? overrides.topic : topic,
        activity: overrides.activity !== undefined ? overrides.activity : activity,
        beginner: overrides.beginner !== undefined ? overrides.beginner : beginnerOnly,
      };
      const params = new URLSearchParams();
      if (next.q.trim()) params.set('q', next.q.trim());
      if (next.language) params.set('language', next.language);
      if (next.topic) params.set('topic', next.topic);
      if (next.activity && next.activity !== 'any') params.set('activity', next.activity);
      if (next.beginner) params.set('filter', 'beginner');
      setSearchParams(params, { replace: true });
    },
    [debouncedQuery, language, topic, activity, beginnerOnly, setSearchParams]
  );

  const visibleRepos = useMemo(
    () => filteredAndSorted.slice(0, visibleCount),
    [filteredAndSorted, visibleCount]
  );

  const activeFilters = [
    debouncedQuery && { key: 'q', label: `Search: "${debouncedQuery}"`, clear: () => { setQueryInput(''); setDebouncedQuery(''); } },
    language && { key: 'lang', label: `Language: ${language}`, clear: () => setLanguage('') },
    topic && { key: 'topic', label: `Topic: #${topic}`, clear: () => setTopic('') },
    minStars !== '0' && { key: 'stars', label: `Stars ≥ ${minStars}`, clear: () => setMinStars('0') },
    minForks !== '0' && { key: 'forks', label: `Forks ≥ ${minForks}`, clear: () => setMinForks('0') },
    activity !== 'any' && { key: 'act', label: `Activity: ${activity}`, clear: () => setActivity('any') },
    beginnerOnly && { key: 'gfi', label: 'Good First Issues', clear: () => setBeginnerOnly(false) },
  ].filter(Boolean);

  const resetAll = () => {
    setQueryInput('');
    setDebouncedQuery('');
    setLanguage('');
    setTopic('');
    setMinStars('0');
    setMinForks('0');
    setActivity('any');
    setBeginnerOnly(false);
    setSortBy('relevance');
    setVisibleCount(PAGE_SIZE);
    setSearchParams({});
  };

  return (
    <AppShell
      title="Discover Repositories"
      subtitle="Semantic AI search and precision filtering across indexed open-source repositories."
    >
      <div className="rr-discover-controls">
        <div className="rr-discover-search-row">
          <div className="rr-input-wrap">
            <IconSearch size={16} />
            <input
              type="search"
              value={queryInput}
              onChange={(e) => setQueryInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') setDebouncedQuery(queryInput);
              }}
              placeholder="Search by repository name, description, language, or semantic intent…"
              aria-label="Search repositories"
            />
            {queryInput && (
              <button type="button" className="rr-icon-btn" onClick={() => { setQueryInput(''); setDebouncedQuery(''); }} aria-label="Clear search">
                <IconX size={14} />
              </button>
            )}
          </div>
          <Dropdown value={sortBy} options={SORT_OPTIONS} onChange={setSortBy} ariaLabel="Sort repositories" />
        </div>

        <div className="rr-filter-bar">
          <span className="rr-filter-prefix"><IconSliders size={14} /> Filters</span>
          <Dropdown
            value={language}
            options={languageOptions}
            onChange={(val) => { setLanguage(val); setVisibleCount(PAGE_SIZE); syncParams({ language: val }); }}
            ariaLabel="Filter by language"
          />
          <Dropdown
            value={topic}
            options={topicOptions}
            onChange={(val) => { setTopic(val); setVisibleCount(PAGE_SIZE); syncParams({ topic: val }); }}
            ariaLabel="Filter by topic"
          />
          <Dropdown
            value={minStars}
            options={STAR_OPTIONS}
            onChange={(val) => { setMinStars(val); setVisibleCount(PAGE_SIZE); }}
            ariaLabel="Minimum stars"
          />
          <Dropdown
            value={minForks}
            options={FORK_OPTIONS}
            onChange={(val) => { setMinForks(val); setVisibleCount(PAGE_SIZE); }}
            ariaLabel="Minimum forks"
          />
          <Dropdown
            value={activity}
            options={ACTIVITY_OPTIONS}
            onChange={(val) => { setActivity(val); setVisibleCount(PAGE_SIZE); syncParams({ activity: val }); }}
            ariaLabel="Activity filter"
          />
          <button
            type="button"
            className={`rr-toggle-chip ${beginnerOnly ? 'is-active' : ''}`}
            onClick={() => {
              const next = !beginnerOnly;
              setBeginnerOnly(next);
              setVisibleCount(PAGE_SIZE);
              syncParams({ beginner: next });
              if (next) emitRadarEvent(RADAR_EVENTS.SEARCH_GFI, { targetId: 'beginner-filter' });
            }}
          >
            Beginner Friendly
          </button>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => loadFromBackend(debouncedQuery, language)}
            title="Refresh repository results"
          >
            <IconRefresh size={14} /> Refresh
          </Button>
        </div>

        <div className="rr-results-bar">
          <div className="rr-results-count">
            <strong className="rr-mono">{filteredAndSorted.length}</strong> repositories found
            {debouncedQuery.trim() && (
              <span className="rr-mode-pill">AI / Keyword Match</span>
            )}
          </div>

          {activeFilters.length > 0 && (
            <div className="rr-active-chips">
              {activeFilters.map((f) => (
                <button key={f.key} type="button" className="rr-active-chip" onClick={f.clear}>
                  <span>{f.label}</span>
                  <IconX size={12} />
                </button>
              ))}
              <button type="button" className="rr-clear-all" onClick={resetAll}>
                Clear all
              </button>
            </div>
          )}
        </div>
      </div>

      {error ? (
        <ErrorState message={error} onRetry={() => loadFromBackend(debouncedQuery, language)} />
      ) : loading ? (
        <div className="rr-grid">
          {[1, 2, 3, 4, 5, 6].map((n) => <SkeletonCard key={n} />)}
        </div>
      ) : visibleRepos.length === 0 ? (
        <EmptyState
          title="No matching repositories"
          description="Try broadening your search query, lowering star thresholds, or fetching fresh data directly from GitHub."
          action={
            <div className="rr-cta-actions" style={{ justifyContent: 'center' }}>
              {debouncedQuery.trim() && (
                <Button onClick={() => navigate(`/live-search?name=${encodeURIComponent(debouncedQuery.trim())}`)}>
                  <IconGitHub size={14} /> Search GitHub Live
                </Button>
              )}
              <Button variant="outline" onClick={resetAll}>Reset filters</Button>
            </div>
          }
        />
      ) : (
        <>
          <div className="rr-grid">
            {visibleRepos.map((repo) => (
              <RepoCard
                key={repo.id}
                repo={repo}
                onTopicClick={(t) => { setTopic(t); setVisibleCount(PAGE_SIZE); syncParams({ topic: t }); }}
                onLanguageClick={(lang) => { setLanguage(lang); setVisibleCount(PAGE_SIZE); syncParams({ language: lang }); }}
              />
            ))}
          </div>

          {visibleCount < filteredAndSorted.length && (
            <div className="rr-load-more">
              <Button variant="outline" onClick={() => setVisibleCount((c) => c + PAGE_SIZE)}>
                Load more ({filteredAndSorted.length - visibleCount} remaining)
              </Button>
            </div>
          )}
        </>
      )}
    </AppShell>
  );
}
