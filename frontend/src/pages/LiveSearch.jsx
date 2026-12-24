import { useCallback, useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  fetchLiveRepoCommits,
  fetchLiveRepoContributors,
  searchLiveRepository,
  suggestLiveRepositories,
} from '../api';
import { useApp } from '../contexts/app';
import AppShell from '../components/ui/AppShell';
import LiveRepoResult from '../components/live/LiveRepoResult';
import { Button, EmptyState, SkeletonCard } from '../components/ui/Primitives';
import { IconClock, IconGitHub, IconRefresh, IconSearch, IconStar, IconX } from '../components/ui/Icons';
import { formatCompactNumber } from '../utils/repos';

const EXAMPLE_REPOS = ['facebook/react', 'vercel/next.js', 'microsoft/vscode'];
const HISTORY_KEY = 'reporadar:live-repo-history';

function readHistory() {
  try {
    const raw = localStorage.getItem(HISTORY_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function saveHistory(list) {
  try {
    localStorage.setItem(HISTORY_KEY, JSON.stringify(list));
  } catch {
    // ignore storage errors
  }
}

function LiveSearchSkeleton() {
  return (
    <div className="rr-live-result" aria-busy="true" aria-label="Fetching live repository data">
      <div className="rr-live-hero rr-skeleton-card">
        <div className="rr-skel-row">
          <div className="rr-skel" style={{ width: 64, height: 64, borderRadius: 16 }} />
          <div className="rr-skel-col">
            <div className="rr-skel rr-skel-title" style={{ width: '42%' }} />
            <div className="rr-skel rr-skel-sub" style={{ width: '68%' }} />
          </div>
        </div>
        <div className="rr-skel rr-skel-line" style={{ width: '80%' }} />
      </div>
      <div className="rr-live-stats-grid">
        {[1, 2, 3, 4, 5, 6].map((n) => (
          <div key={n} className="rr-live-stat-card">
            <div className="rr-skel rr-skel-sub" style={{ width: '55%' }} />
            <div className="rr-skel rr-skel-title" style={{ width: '70%' }} />
          </div>
        ))}
      </div>
      <div className="rr-live-body-grid">
        <SkeletonCard />
        <SkeletonCard />
      </div>
    </div>
  );
}

export default function LiveSearch() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { addToast } = useApp();

  const initialName = searchParams.get('name') || '';
  const [input, setInput] = useState(initialName);
  const [history, setHistory] = useState(() => readHistory());

  const [repo, setRepo] = useState(null);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState(null);

  const [commits, setCommits] = useState([]);
  const [commitsPage, setCommitsPage] = useState(1);
  const [commitsHasMore, setCommitsHasMore] = useState(false);
  const [commitsLoading, setCommitsLoading] = useState(false);

  const [contributors, setContributors] = useState([]);
  const [contributorsPage, setContributorsPage] = useState(1);
  const [contributorsHasMore, setContributorsHasMore] = useState(false);
  const [contributorsLoading, setContributorsLoading] = useState(false);

  const [suggestions, setSuggestions] = useState([]);
  const [suggestOpen, setSuggestOpen] = useState(false);
  const [suggestLoading, setSuggestLoading] = useState(false);
  const [activeIdx, setActiveIdx] = useState(-1);

  const searchBoxRef = useRef(null);
  const abortRef = useRef(null);
  const suggestAbortRef = useRef(null);
  const lastFetchedKeyRef = useRef('');
  const inFlightKeyRef = useRef('');

  // Close autocomplete on outside click
  useEffect(() => {
    const onDown = (e) => {
      if (searchBoxRef.current && !searchBoxRef.current.contains(e.target)) {
        setSuggestOpen(false);
      }
    };
    document.addEventListener('mousedown', onDown);
    return () => document.removeEventListener('mousedown', onDown);
  }, []);

  // Debounced autocomplete suggestions
  useEffect(() => {
    const q = input.trim();
    if (!suggestOpen || q.length < 2) {
      return undefined;
    }
    const timer = setTimeout(async () => {
      suggestAbortRef.current?.abort();
      const controller = new AbortController();
      suggestAbortRef.current = controller;
      setSuggestLoading(true);
      try {
        const res = await suggestLiveRepositories(q, controller.signal);
        if (suggestAbortRef.current === controller) {
          setSuggestions(Array.isArray(res?.results) ? res.results : []);
          setActiveIdx(-1);
        }
      } catch (err) {
        if (err.name !== 'AbortError' && suggestAbortRef.current === controller) {
          setSuggestions([]);
        }
      } finally {
        if (suggestAbortRef.current === controller) {
          setSuggestLoading(false);
        }
      }
    }, 300);
    return () => {
      clearTimeout(timer);
      suggestAbortRef.current?.abort();
    };
  }, [input, suggestOpen]);

  const showSuggestions = suggestOpen && input.trim().length >= 2 && (suggestLoading || suggestions.length > 0);

  const recordHistory = useCallback((fullName) => {
    setHistory((prev) => {
      const next = [fullName, ...prev.filter((item) => item.toLowerCase() !== fullName.toLowerCase())].slice(0, 6);
      saveHistory(next);
      return next;
    });
  }, []);

  const runSearch = useCallback(
    async (rawName, { refresh = false, updateUrl = true } = {}) => {
      const target = String(rawName || '').trim();
      if (!target) {
        setError({
          status: 400,
          title: 'Enter a repository name',
          message: 'Use the format "owner/repository" — for example, facebook/react or vercel/next.js.',
        });
        return;
      }

      const normalizedKey = target.toLowerCase();
      // Prevent duplicate concurrent or identical back-to-back searches unless explicitly refreshing.
      if (!refresh && (inFlightKeyRef.current === normalizedKey || (lastFetchedKeyRef.current === normalizedKey && repo))) {
        return;
      }

      setSuggestOpen(false);
      setInput(target);
      if (updateUrl) {
        setSearchParams({ name: target }, { replace: true });
      }

      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      inFlightKeyRef.current = normalizedKey;

      setError(null);
      if (refresh && repo) setRefreshing(true);
      else setLoading(true);

      try {
        const data = await searchLiveRepository(target, { refresh, signal: controller.signal });
        if (abortRef.current !== controller) return;

        setRepo(data);
        setCommits(data.commits?.items || []);
        setCommitsPage(data.commits?.page || 1);
        setCommitsHasMore(Boolean(data.commits?.has_more));
        setContributors(data.contributors?.items || []);
        setContributorsPage(data.contributors?.page || 1);
        setContributorsHasMore(Boolean(data.contributors?.has_more));

        lastFetchedKeyRef.current = (data.full_name || target).toLowerCase();
        if (data.full_name) {
          recordHistory(data.full_name);
        }
        if (refresh) {
          addToast(`Refreshed ${data.full_name} directly from GitHub.`, 'success');
        }
      } catch (err) {
        if (err.name === 'AbortError' || abortRef.current !== controller) return;
        const status = err.status || 500;
        let title = 'Unable to fetch repository';
        if (status === 400) title = 'Invalid repository format';
        else if (status === 403) title = 'Access restricted';
        else if (status === 404) title = 'Repository not found';
        else if (status === 429) title = 'GitHub rate limit reached';
        else if (status === 504) title = 'Request timed out';
        else if (status >= 500) title = 'GitHub temporarily unavailable';

        setError({
          status,
          title,
          message: err.message || 'An unexpected error occurred while contacting GitHub.',
          retryAfter: err.retryAfter,
        });
        if (!refresh) setRepo(null);
      } finally {
        if (abortRef.current === controller) {
          inFlightKeyRef.current = '';
          setLoading(false);
          setRefreshing(false);
        }
      }
    },
    [addToast, recordHistory, repo, setSearchParams]
  );

  // Trigger initial search if URL includes ?name=...
  useEffect(() => {
    if (!initialName) return;
    if (lastFetchedKeyRef.current === initialName.trim().toLowerCase()) return;
    const timer = setTimeout(() => {
      runSearch(initialName, { refresh: false, updateUrl: false });
    }, 0);
    return () => clearTimeout(timer);
  }, [initialName, runSearch]);

  const handleLoadMoreCommits = async () => {
    if (!repo || commitsLoading || !commitsHasMore) return;
    setCommitsLoading(true);
    try {
      const nextPage = commitsPage + 1;
      const res = await fetchLiveRepoCommits(repo.full_name, nextPage, 10);
      setCommits((prev) => {
        const seen = new Set(prev.map((c) => c.sha));
        return [...prev, ...(res.items || []).filter((c) => !seen.has(c.sha))];
      });
      setCommitsPage(nextPage);
      setCommitsHasMore(Boolean(res.has_more));
    } catch (err) {
      addToast(err.message || 'Could not load more commits.', 'error');
    } finally {
      setCommitsLoading(false);
    }
  };

  const handleLoadMoreContributors = async () => {
    if (!repo || contributorsLoading || !contributorsHasMore) return;
    setContributorsLoading(true);
    try {
      const nextPage = contributorsPage + 1;
      const res = await fetchLiveRepoContributors(repo.full_name, nextPage, 12);
      setContributors((prev) => {
        const seen = new Set(prev.map((c) => c.login));
        return [...prev, ...(res.items || []).filter((c) => !seen.has(c.login))];
      });
      setContributorsPage(nextPage);
      setContributorsHasMore(Boolean(res.has_more));
    } catch (err) {
      addToast(err.message || 'Could not load more contributors.', 'error');
    } finally {
      setContributorsLoading(false);
    }
  };

  const handleKeyDown = (e) => {
    if (e.key === 'ArrowDown' && suggestOpen && suggestions.length > 0) {
      e.preventDefault();
      setActiveIdx((i) => (i + 1) % suggestions.length);
    } else if (e.key === 'ArrowUp' && suggestOpen && suggestions.length > 0) {
      e.preventDefault();
      setActiveIdx((i) => (i <= 0 ? suggestions.length - 1 : i - 1));
    } else if (e.key === 'Escape') {
      setSuggestOpen(false);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (suggestOpen && activeIdx >= 0 && suggestions[activeIdx]) {
        runSearch(suggestions[activeIdx].full_name);
      } else {
        runSearch(input);
      }
    }
  };

  return (
    <AppShell
      title="Live GitHub Search"
      subtitle="Fetch fresh repository metadata, statistics, languages, commits, and contributors directly from the GitHub REST API."
    >
      {/* Prominent Live Search Panel */}
      <section className="rr-live-search-panel">
        <div className="rr-hero-search-wrap" ref={searchBoxRef}>
          <div className="rr-hero-search rr-live-search-bar">
            <IconGitHub size={18} className="rr-search-icon" />
            <input
              type="search"
              value={input}
              onFocus={() => setSuggestOpen(true)}
              onChange={(e) => {
                setInput(e.target.value);
                setSuggestOpen(true);
              }}
              onKeyDown={handleKeyDown}
              placeholder="Enter owner/repository (e.g. facebook/react, vercel/next.js)…"
              aria-label="Search live GitHub repository"
              autoComplete="off"
            />
            {input && (
              <button
                type="button"
                className="rr-icon-btn"
                onClick={() => {
                  setInput('');
                  setSuggestions([]);
                  setActiveIdx(-1);
                }}
                aria-label="Clear repository input"
              >
                <IconX size={14} />
              </button>
            )}
            <Button onClick={() => runSearch(input)} disabled={loading || refreshing}>
              <IconSearch size={14} /> {loading ? 'Fetching…' : 'Search'}
            </Button>
          </div>

          {showSuggestions && (
            <div className="rr-search-dropdown" role="listbox" aria-label="Repository suggestions">
              <div className="rr-suggest-group">
                <div className="rr-suggest-head">
                  <span>{suggestLoading ? 'Searching suggestions…' : 'Suggestions'}</span>
                </div>
                {suggestions.map((item, idx) => (
                  <button
                    key={item.full_name}
                    type="button"
                    role="option"
                    aria-selected={idx === activeIdx}
                    className={`rr-suggest-row ${idx === activeIdx ? 'is-active' : ''}`}
                    onMouseEnter={() => setActiveIdx(idx)}
                    onClick={() => runSearch(item.full_name)}
                  >
                    <div className="rr-live-suggest-left">
                      {item.avatar_url ? (
                        <img src={item.avatar_url} alt="" className="rr-live-suggest-avatar" />
                      ) : (
                        <IconGitHub size={14} />
                      )}
                      <div>
                        <span className="rr-suggest-name">{item.full_name}</span>
                        {item.description && (
                          <span className="rr-live-suggest-desc">{item.description}</span>
                        )}
                      </div>
                    </div>
                    <span className="rr-mono rr-suggest-meta">
                      {item.language ? `${item.language} · ` : ''}
                      <IconStar size={11} /> {formatCompactNumber(item.stargazers_count)}
                    </span>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>

        <div className="rr-live-quick-row">
          <div className="rr-hero-chips" style={{ justifyContent: 'flex-start', marginTop: 0 }}>
            <span className="rr-chips-label">Try live:</span>
            {EXAMPLE_REPOS.map((name) => (
              <button
                key={name}
                type="button"
                className="rr-quick-chip is-cyan"
                onClick={() => runSearch(name)}
              >
                {name}
              </button>
            ))}
          </div>

          {history.length > 0 && (
            <div className="rr-hero-chips" style={{ justifyContent: 'flex-start', marginTop: 0 }}>
              <span className="rr-chips-label"><IconClock size={12} /> Recent:</span>
              {history.map((name) => (
                <button
                  key={name}
                  type="button"
                  className="rr-quick-chip"
                  onClick={() => runSearch(name)}
                >
                  {name}
                </button>
              ))}
            </div>
          )}
        </div>
      </section>

      {/* Error Banner */}
      {error && (
        <div className={`rr-live-error-card ${error.status === 429 ? 'is-rate-limit' : ''}`} role="alert">
          <div>
            <h3>{error.title}</h3>
            <p>{error.message}</p>
            {error.retryAfter && (
              <small className="rr-mono">Suggested retry wait: {error.retryAfter}s</small>
            )}
          </div>
          {input.trim() && (
            <Button variant="outline" size="sm" onClick={() => runSearch(input, { refresh: true })}>
              <IconRefresh size={14} /> Try again
            </Button>
          )}
        </div>
      )}

      {/* Results / Loading / Empty State */}
      {loading ? (
        <LiveSearchSkeleton />
      ) : repo ? (
        <LiveRepoResult
          repo={repo}
          refreshing={refreshing}
          onRefresh={() => runSearch(repo.full_name, { refresh: true })}
          commits={commits}
          commitsHasMore={commitsHasMore}
          commitsLoading={commitsLoading}
          onLoadMoreCommits={handleLoadMoreCommits}
          contributors={contributors}
          contributorsHasMore={contributorsHasMore}
          contributorsLoading={contributorsLoading}
          onLoadMoreContributors={handleLoadMoreContributors}
        />
      ) : !error ? (
        <EmptyState
          icon={<IconGitHub size={26} />}
          title="Explore any public GitHub repository live"
          description="Type a repository name like facebook/react, vercel/next.js, or paste a GitHub URL to inspect real-time stats, languages, commits, and contributors."
          action={
            <div className="rr-cta-actions" style={{ justifyContent: 'center' }}>
              {EXAMPLE_REPOS.map((name) => (
                <Button key={name} variant="outline" size="sm" onClick={() => runSearch(name)}>
                  {name}
                </Button>
              ))}
            </div>
          }
        />
      ) : null}
    </AppShell>
  );
}
