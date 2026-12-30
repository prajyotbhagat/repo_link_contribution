import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { fetchMatches, saveIssue, sendIssueFeedback, syncGitHub } from '../api';
import { useAuth } from '../contexts/auth';
import { useApp } from '../contexts/app';
import AppShell from '../components/ui/AppShell';
import RepoCard from '../components/ui/RepoCard';
import MatchCard from '../components/MatchCard';
import IssueDrawer from '../components/IssueDrawer';
import { Button, EmptyState, ErrorState, SkeletonCard } from '../components/ui/Primitives';
import {
  IconActivity,
  IconArrowRight,
  IconClock,
  IconCode,
  IconExternal,
  IconFlame,
  IconGitHub,
  IconRefresh,
  IconSearch,
  IconSparkles,
  IconTag,
  IconX,
} from '../components/ui/Icons';
import { formatCompactNumber } from '../utils/repos';

export default function Dashboard() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const {
    repos,
    reposLoading,
    reposError,
    refreshCatalog,
    languageStats,
    topicStats,
    recentRepos,
    searchHistory,
    recordSearch,
    clearSearchHistory,
    setAuthModalOpen,
    addToast,
    syncSnapshot,
    refreshSyncSnapshot,
  } = useApp();

  const [quickSyncBusy, setQuickSyncBusy] = useState(false);

  const handleQuickSync = async () => {
    setQuickSyncBusy(true);
    try {
      await syncGitHub(false);
      addToast('GitHub sync queued. Updating your dashboard…', 'success');
      setTimeout(() => refreshSyncSnapshot?.({ announce: true }), 1500);
    } catch (err) {
      addToast(err.message || 'Could not queue GitHub sync.', 'error');
    } finally {
      setQuickSyncBusy(false);
    }
  };

  const [query, setQuery] = useState('');
  const [suggestOpen, setSuggestOpen] = useState(false);
  const searchRef = useRef(null);

  // Personalized issue recommendations when signed in
  const [matchesState, setMatchesState] = useState({ items: [], loading: false, error: '', cold: false });
  const [selectedIssue, setSelectedIssue] = useState(null);

  useEffect(() => {
    const onPointerDown = (e) => {
      if (searchRef.current && !searchRef.current.contains(e.target)) {
        setSuggestOpen(false);
      }
    };
    document.addEventListener('mousedown', onPointerDown);
    return () => document.removeEventListener('mousedown', onPointerDown);
  }, []);

  useEffect(() => {
    if (!user) return undefined;
    const controller = new AbortController();
    Promise.resolve()
      .then(() => {
        if (!controller.signal.aborted) {
          setMatchesState((prev) => ({ ...prev, loading: true, error: '' }));
        }
        return fetchMatches({ limit: 6 }, controller.signal);
      })
      .then((res) => {
        if (!controller.signal.aborted) {
          setMatchesState({
            items: res.results || [],
            loading: false,
            error: '',
            cold: !!res.cold_start,
          });
        }
      })
      .catch((err) => {
        if (err.name !== 'AbortError') {
          setMatchesState({
            items: [],
            loading: false,
            error: err.message || 'Could not load recommendations.',
            cold: false,
          });
        }
      });
    return () => controller.abort();
  }, [user]);

  const matches = user ? matchesState.items : [];
  const matchesLoading = !!user && matchesState.loading;
  const matchesError = user ? matchesState.error : '';
  const coldStart = !!user && matchesState.cold;

  const submitSearch = (term = query) => {
    const clean = term.trim();
    if (clean) recordSearch(clean);
    setSuggestOpen(false);
    if (/^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?\/[A-Za-z0-9._-]{1,100}$/.test(clean) || /^https?:\/\/(www\.)?github\.com\/[^/]+\/[^/]+/i.test(clean)) {
      navigate(`/live-search?name=${encodeURIComponent(clean)}`);
      return;
    }
    navigate(clean ? `/discover?q=${encodeURIComponent(clean)}` : '/discover');
  };

  const suggestions = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return { repos: [], langs: [], topics: [] };
    return {
      repos: repos
        .filter((r) => (r.full_name || '').toLowerCase().includes(q) || (r.description || '').toLowerCase().includes(q))
        .slice(0, 4),
      langs: languageStats.filter((l) => l.language.toLowerCase().includes(q)).slice(0, 3),
      topics: topicStats.filter((t) => t.topic.toLowerCase().includes(q)).slice(0, 3),
    };
  }, [query, repos, languageStats, topicStats]);

  const trendingRepos = useMemo(() => {
    return [...repos]
      .sort((a, b) => (b.final_score || 0) - (a.final_score || 0))
      .slice(0, 6);
  }, [repos]);

  const beginnerFriendlyRepos = useMemo(() => {
    return [...repos]
      .filter((r) => (r.beginner_score || 0) > 0 || (r.good_first_issues_count || 0) > 0)
      .sort((a, b) => (b.beginner_score || 0) - (a.beginner_score || 0))
      .slice(0, 3);
  }, [repos]);

  const trendingSearchTerms = useMemo(() => {
    const topLangs = languageStats.slice(0, 3).map((l) => ({ label: l.language, kind: 'language', value: l.language }));
    const topTopics = topicStats.slice(0, 4).map((t) => ({ label: `#${t.topic}`, kind: 'topic', value: t.topic }));
    return [...topLangs, ...topTopics];
  }, [languageStats, topicStats]);

  const catalogMetrics = useMemo(() => {
    const totalStars = repos.reduce((acc, r) => acc + Number(r.stars || 0), 0);
    const active7d = repos.filter((r) => (r.recent_issues_count || 0) > 0).length;
    return {
      totalRepos: repos.length,
      totalStars,
      languagesCount: languageStats.length,
      activeRecentCount: active7d,
    };
  }, [repos, languageStats]);

  const handleSaveMatch = async (issue) => {
    try {
      await saveIssue(issue.id, 'saved');
      setMatchesState((prev) => ({
        ...prev,
        items: prev.items.map((m) =>
          m.issue.id === issue.id ? { ...m, issue: { ...m.issue, is_saved: true } } : m
        ),
      }));
      addToast('Issue saved to your list.', 'success');
    } catch (err) {
      addToast(err.message || 'Could not save issue.', 'error');
    }
  };

  const handleDismissMatch = async (issueId) => {
    try {
      await sendIssueFeedback(issueId, 'not_relevant');
      setMatchesState((prev) => ({
        ...prev,
        items: prev.items.filter((m) => m.issue.id !== issueId),
      }));
      addToast('Marked not relevant. Matches refined.', 'info');
    } catch (err) {
      addToast(err.message || 'Failed to record feedback.', 'error');
    }
  };

  return (
    <AppShell>
      {/* Hero Section */}
      <section className="rr-hero">
        <div className="rr-hero-badge">
          <span className="rr-status-dot is-online" />
          <span>Developer Intelligence Platform</span>
          {catalogMetrics.totalRepos > 0 && (
            <span className="rr-mono">· {catalogMetrics.totalRepos} indexed repos</span>
          )}
        </div>

        <h1 className="rr-hero-title">Find your next favorite repository.</h1>
        <p className="rr-hero-sub">
          Explore the open-source universe. Discover projects, track innovation, and find tools worth building with.
        </p>

        {/* Interactive Search Bar */}
        <div className="rr-hero-search-wrap" ref={searchRef}>
          <div className="rr-hero-search">
            <IconSearch size={18} className="rr-search-icon" />
            <input
              type="search"
              value={query}
              onFocus={() => setSuggestOpen(true)}
              onChange={(e) => {
                setQuery(e.target.value);
                setSuggestOpen(true);
              }}
              onKeyDown={(e) => {
                if (e.key === 'Enter') submitSearch();
                else if (e.key === 'Escape') setSuggestOpen(false);
              }}
              placeholder="Search repositories, stacks, or describe what you want to build…"
              aria-label="Search repositories"
            />
            {query && (
              <button
                type="button"
                className="rr-icon-btn"
                onClick={() => setQuery('')}
                aria-label="Clear search"
              >
                <IconX size={14} />
              </button>
            )}
            <Button onClick={() => submitSearch()}>Search</Button>
          </div>

          {suggestOpen &&
            (suggestions.repos.length > 0 ||
              suggestions.langs.length > 0 ||
              suggestions.topics.length > 0 ||
              (!query.trim() && searchHistory.length > 0)) && (
              <div className="rr-search-dropdown">
                {!query.trim() && searchHistory.length > 0 && (
                  <div className="rr-suggest-group">
                    <div className="rr-suggest-head">
                      <span>Recent Searches</span>
                      <button type="button" onClick={clearSearchHistory}>Clear</button>
                    </div>
                    <div className="rr-chip-row">
                      {searchHistory.map((term) => (
                        <button
                          key={term}
                          type="button"
                          className="rr-quick-chip"
                          onClick={() => submitSearch(term)}
                        >
                          <IconClock size={12} /> {term}
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                {suggestions.repos.length > 0 && (
                  <div className="rr-suggest-group">
                    <div className="rr-suggest-head"><span>Repositories</span></div>
                    {suggestions.repos.map((r) => (
                      <button
                        key={r.id}
                        type="button"
                        className="rr-suggest-row"
                        onClick={() => {
                          setSuggestOpen(false);
                          navigate(`/repo/${r.id}`);
                        }}
                      >
                        <span className="rr-suggest-name">{r.full_name}</span>
                        <span className="rr-mono rr-suggest-meta">
                          {r.language || 'Repo'} · ★ {formatCompactNumber(r.stars)}
                        </span>
                      </button>
                    ))}
                  </div>
                )}

                {(suggestions.langs.length > 0 || suggestions.topics.length > 0) && (
                  <div className="rr-suggest-group">
                    <div className="rr-suggest-head"><span>Languages &amp; Topics</span></div>
                    <div className="rr-chip-row">
                      {suggestions.langs.map((l) => (
                        <button
                          key={l.language}
                          type="button"
                          className="rr-quick-chip"
                          onClick={() => navigate(`/discover?language=${encodeURIComponent(l.language)}`)}
                        >
                          <IconCode size={12} /> {l.language} ({l.count})
                        </button>
                      ))}
                      {suggestions.topics.map((t) => (
                        <button
                          key={t.topic}
                          type="button"
                          className="rr-quick-chip"
                          onClick={() => navigate(`/discover?topic=${encodeURIComponent(t.topic)}`)}
                        >
                          <IconTag size={12} /> #{t.topic}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
        </div>

        {/* Trending terms & quick discovery filters */}
        <div className="rr-hero-chips">
          <span className="rr-chips-label">Quick discovery:</span>
          <button
            type="button"
            className="rr-quick-chip is-accent"
            onClick={() => navigate('/discover?filter=beginner')}
          >
            Good First Issues
          </button>
          <button
            type="button"
            className="rr-quick-chip is-cyan"
            onClick={() => navigate('/discover?activity=recent_issues')}
          >
            Active Issues (5d)
          </button>
          <button
            type="button"
            className="rr-quick-chip"
            onClick={() => navigate('/live-search')}
          >
            <IconGitHub size={12} /> Live GitHub Lookup
          </button>
          {trendingSearchTerms.map((term) => (
            <button
              key={`${term.kind}-${term.value}`}
              type="button"
              className="rr-quick-chip"
              onClick={() =>
                navigate(
                  term.kind === 'language'
                    ? `/discover?language=${encodeURIComponent(term.value)}`
                    : `/discover?topic=${encodeURIComponent(term.value)}`
                )
              }
            >
              {term.label}
            </button>
          ))}
        </div>

        {/* Live Telemetry Summary Strip */}
        <div className="rr-kpi-strip">
          <div className="rr-kpi-cell">
            <span>Indexed Repositories</span>
            <strong className="rr-mono">{formatCompactNumber(catalogMetrics.totalRepos)}</strong>
          </div>
          <div className="rr-kpi-cell">
            <span>Combined Stars</span>
            <strong className="rr-mono">{formatCompactNumber(catalogMetrics.totalStars)}</strong>
          </div>
          <div className="rr-kpi-cell">
            <span>Languages Tracked</span>
            <strong className="rr-mono">{catalogMetrics.languagesCount}</strong>
          </div>
          <div className="rr-kpi-cell">
            <span>With 5d Open Issues</span>
            <strong className="rr-mono rr-text-green">{catalogMetrics.activeRecentCount}</strong>
          </div>
        </div>
      </section>

      {/* Live Contributor Pulse (synchronized automatically from GitHub events) */}
      {user && syncSnapshot && (
        <section className="rr-section">
          <div className="rr-section-head">
            <div>
              <div className="rr-section-kicker"><IconActivity size={14} /> LIVE GITHUB PULSE</div>
              <h2>Your Open-Source Ecosystem</h2>
            </div>
            <div className="rr-cta-actions">
              {syncSnapshot.connected && (
                <Button variant="outline" size="sm" onClick={handleQuickSync} disabled={quickSyncBusy}>
                  <IconRefresh size={14} /> {quickSyncBusy ? 'Syncing…' : 'Sync GitHub'}
                </Button>
              )}
              <Link to="/reputation" className="rr-link-more">
                Full reputation <IconArrowRight size={14} />
              </Link>
            </div>
          </div>

          <div className="rr-pulse-grid">
            <Link to="/reputation" className="rr-panel rr-pulse-card">
              <small>Reputation XP</small>
              <strong className="rr-mono">{syncSnapshot.reputation?.total_xp ?? 0}</strong>
              <span className="rr-muted-copy">
                {syncSnapshot.connected
                  ? `Lv.${syncSnapshot.reputation?.level ?? 1} ${syncSnapshot.reputation?.level_title || 'Explorer'}${syncSnapshot.ranks?.global_rank ? ` · Rank #${syncSnapshot.ranks.global_rank}` : ''}`
                  : 'Connect GitHub to earn XP'}
              </span>
            </Link>

            <Link to="/learn" className="rr-panel rr-pulse-card">
              <small>Learn with Guide</small>
              <strong className="rr-mono">{syncSnapshot.learning_summary?.progress_pct ?? 0}%</strong>
              <div className="rr-level-track">
                <div
                  className="rr-level-fill"
                  style={{ width: `${syncSnapshot.learning_summary?.progress_pct ?? 0}%` }}
                />
              </div>
              <span className="rr-muted-copy">
                {syncSnapshot.learning_summary?.completed_count ?? 0}/{syncSnapshot.learning_summary?.total_milestones ?? 0} milestones
                {syncSnapshot.learning_summary?.auto_completed_count > 0
                  ? ` (${syncSnapshot.learning_summary.auto_completed_count} auto-verified)`
                  : ''}
              </span>
            </Link>

            <Link to="/reputation" className="rr-panel rr-pulse-card">
              <small>Achievements</small>
              <strong className="rr-mono">{syncSnapshot.badges_count ?? 0}</strong>
              <span className="rr-muted-copy">
                {syncSnapshot.reputation?.verified_contributions_count ?? 0} verified contribution(s)
              </span>
            </Link>

            <div className="rr-panel rr-pulse-card">
              <small>GitHub Sync</small>
              <strong className={`rr-sync-label st-${syncSnapshot.sync_state?.status || 'disconnected'}`}>
                {(syncSnapshot.sync_state?.status || 'disconnected').replace('_', ' ')}
              </strong>
              <span className="rr-muted-copy">
                {syncSnapshot.connected
                  ? syncSnapshot.sync_state?.last_synced_at
                    ? `Last: ${new Date(syncSnapshot.sync_state.last_synced_at).toLocaleString()}`
                    : `@${syncSnapshot.username} ready to sync`
                  : <Link to="/reputation" className="rr-inline-link">Connect GitHub →</Link>}
              </span>
            </div>
          </div>

          {syncSnapshot.recent_contributions?.length > 0 && (
            <div className="rr-panel" style={{ marginTop: '0.85rem' }}>
              <div className="rr-panel-head">
                <h3>Latest Registered Activity</h3>
                <Link to="/reputation" className="rr-link-more">View history →</Link>
              </div>
              <div className="rr-activity-list">
                {syncSnapshot.recent_contributions.slice(0, 4).map((c) => (
                  <a
                    key={c.id}
                    href={c.github_url || `https://github.com/${c.repository_full_name}`}
                    target="_blank"
                    rel="noreferrer"
                    className="rr-activity-row"
                  >
                    <div>
                      <strong>{c.title}</strong>
                      <span className="rr-muted-copy">
                        {c.repository_full_name} · {c.contribution_type.replaceAll('_', ' ')} · {c.verification_status.replace('_', ' ')}
                      </span>
                    </div>
                    <span className="rr-mono rr-xp-delta">
                      {c.points_earned > 0 ? `+${c.points_earned} XP` : ''} <IconExternal size={12} />
                    </span>
                  </a>
                ))}
              </div>
            </div>
          )}
        </section>
      )}

      {/* Section A: Trending Repositories */}
      <section className="rr-section">
        <div className="rr-section-head">
          <div>
            <div className="rr-section-kicker"><IconFlame size={14} /> TOP SCORED</div>
            <h2>Trending Repositories</h2>
          </div>
          <Link to="/trending" className="rr-link-more">
            Explore trending <IconArrowRight size={14} />
          </Link>
        </div>

        {reposError ? (
          <ErrorState message={reposError} onRetry={() => refreshCatalog()} />
        ) : reposLoading ? (
          <div className="rr-grid">
            {[1, 2, 3, 4, 5, 6].map((n) => <SkeletonCard key={n} />)}
          </div>
        ) : trendingRepos.length === 0 ? (
          <EmptyState
            title="No repositories indexed yet"
            description="Run the GitHub crawler to populate live repository intelligence."
          />
        ) : (
          <div className="rr-grid">
            {trendingRepos.map((repo, index) => (
              <RepoCard key={repo.id} repo={repo} rank={index + 1} />
            ))}
          </div>
        )}
      </section>

      {/* Section B: Recommended for You */}
      <section className="rr-section">
        <div className="rr-section-head">
          <div>
            <div className="rr-section-kicker"><IconSparkles size={14} /> PERSONALIZED INTELLIGENCE</div>
            <h2>Recommended for You</h2>
          </div>
          <Link to="/recommendations" className="rr-link-more">
            All recommendations <IconArrowRight size={14} />
          </Link>
        </div>

        {!user ? (
          <div className="rr-split-panel">
            <div className="rr-cta-card">
              <h3>Unlock tailored issue &amp; repository matches</h3>
              <p>
                Sign in and share your languages, experience level, and interests so RepoRadar can match you with real open issues and explain why each fits.
              </p>
              <div className="rr-cta-actions">
                <Button onClick={() => setAuthModalOpen(true)}>Sign in to personalize</Button>
                <Button variant="outline" onClick={() => navigate('/discover?filter=beginner')}>
                  Browse beginner-friendly repos
                </Button>
              </div>
            </div>

            <div className="rr-mini-stack">
              <div className="rr-mini-stack-title">Beginner-friendly repositories from catalog</div>
              {beginnerFriendlyRepos.length > 0 ? (
                beginnerFriendlyRepos.map((r) => <RepoCard key={r.id} repo={r} compact />)
              ) : (
                <p className="rr-muted-copy">Explore Discover to filter repositories by activity and documentation.</p>
              )}
            </div>
          </div>
        ) : matchesLoading ? (
          <div className="rr-grid">
            {[1, 2, 3].map((n) => <SkeletonCard key={n} />)}
          </div>
        ) : matchesError ? (
          <ErrorState message={matchesError} onRetry={() => navigate('/recommendations')} />
        ) : matches.length === 0 ? (
          <EmptyState
            title={coldStart ? 'Complete your contributor profile' : 'No personalized matches yet'}
            description="Add your skills and interests to rank open issues tailored to your stack."
            action={<Button onClick={() => navigate('/onboarding')}>Set up skills</Button>}
          />
        ) : (
          <div className="rr-match-grid">
            {matches.slice(0, 6).map((item) => (
              <MatchCard
                key={item.issue.id}
                item={item}
                onOpen={setSelectedIssue}
                onSave={handleSaveMatch}
                onDismiss={handleDismissMatch}
              />
            ))}
          </div>
        )}
      </section>

      {/* Section C: Trending Technologies */}
      <section className="rr-section">
        <div className="rr-section-head">
          <div>
            <div className="rr-section-kicker"><IconActivity size={14} /> ECOSYSTEM SIGNALS</div>
            <h2>Trending Technologies</h2>
          </div>
          <Link to="/languages" className="rr-link-more">
            Explore all languages <IconArrowRight size={14} />
          </Link>
        </div>

        <div className="rr-tech-grid">
          <div className="rr-panel">
            <div className="rr-panel-head">
              <h3>Language Distribution</h3>
              <span className="rr-mono rr-muted-copy">Live from {repos.length} repos</span>
            </div>
            <div className="rr-lang-bars">
              {languageStats.slice(0, 8).map((lang) => (
                <button
                  key={lang.language}
                  type="button"
                  className="rr-lang-bar-row"
                  onClick={() => navigate(`/discover?language=${encodeURIComponent(lang.language)}`)}
                >
                  <div className="rr-lang-bar-meta">
                    <span className="rr-lang-name">
                      <span className="rr-lang-dot" style={{ backgroundColor: lang.color }} />
                      {lang.language}
                    </span>
                    <span className="rr-mono rr-muted-copy">
                      {lang.count} repos · {lang.share}%
                    </span>
                  </div>
                  <div className="rr-score-track">
                    <div
                      className="rr-score-fill"
                      style={{ width: `${Math.max(4, lang.share)}%`, backgroundColor: lang.color }}
                    />
                  </div>
                </button>
              ))}
            </div>
          </div>

          <div className="rr-panel">
            <div className="rr-panel-head">
              <h3>Popular Topics</h3>
              <Link to="/topics" className="rr-link-more">View directory →</Link>
            </div>
            {topicStats.length === 0 ? (
              <p className="rr-muted-copy">Topics will appear once repositories with GitHub topics are crawled.</p>
            ) : (
              <div className="rr-topic-cloud">
                {topicStats.slice(0, 24).map((t) => (
                  <button
                    key={t.topic}
                    type="button"
                    className="rr-topic-pill"
                    onClick={() => navigate(`/discover?topic=${encodeURIComponent(t.topic)}`)}
                  >
                    <span>#{t.topic}</span>
                    <span className="rr-mono">{t.count}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
      </section>

      {/* Section D: Recently Discovered */}
      <section className="rr-section">
        <div className="rr-section-head">
          <div>
            <div className="rr-section-kicker"><IconClock size={14} /> CONTINUE EXPLORING</div>
            <h2>Recently Discovered</h2>
          </div>
          {recentRepos.length > 0 && (
            <Link to="/recent" className="rr-link-more">
              View history <IconArrowRight size={14} />
            </Link>
          )}
        </div>

        {recentRepos.length === 0 ? (
          <EmptyState
            title="No recently viewed repositories yet"
            description="Open any repository card or quick preview to build your exploration trail."
            action={<Button variant="outline" onClick={() => navigate('/discover')}>Browse Discover</Button>}
          />
        ) : (
          <div className="rr-grid">
            {recentRepos.slice(0, 3).map((repo) => (
              <RepoCard key={repo.id} repo={repo} compact />
            ))}
          </div>
        )}
      </section>

      <IssueDrawer
        item={selectedIssue}
        onClose={() => setSelectedIssue(null)}
        onToast={(msg) => addToast(msg, 'success')}
      />
    </AppShell>
  );
}
