import { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useApp } from '../contexts/app';
import AppShell from '../components/ui/AppShell';
import RepoCard from '../components/ui/RepoCard';
import { BarChart, EmptyState, ErrorState, SkeletonCard } from '../components/ui/Primitives';
import { IconSearch } from '../components/ui/Icons';
import { formatCompactNumber } from '../utils/repos';

export function LanguagesPage() {
  const navigate = useNavigate();
  const { repos, languageStats, reposLoading, reposError, refreshCatalog } = useApp();
  const [selectedLang, setSelectedLang] = useState('');

  const activeLang = selectedLang || languageStats[0]?.language || '';
  const filteredRepos = useMemo(
    () =>
      repos
        .filter((r) => !activeLang || r.language === activeLang)
        .sort((a, b) => (b.final_score || 0) - (a.final_score || 0)),
    [repos, activeLang]
  );

  return (
    <AppShell
      title="Explore by Language"
      subtitle="Browse repository distribution, aggregate stars, and average AI health scores across languages."
    >
      {reposError ? (
        <ErrorState message={reposError} onRetry={() => refreshCatalog()} />
      ) : reposLoading ? (
        <div className="rr-grid">{[1, 2, 3, 4].map((n) => <SkeletonCard key={n} />)}</div>
      ) : languageStats.length === 0 ? (
        <EmptyState title="No language data available" />
      ) : (
        <>
          <section className="rr-panel" style={{ marginBottom: '1rem' }}>
            <div className="rr-panel-head">
              <h3>Top Languages by Indexed Repositories</h3>
              <span className="rr-mono rr-muted-copy">{languageStats.length} languages</span>
            </div>
            <BarChart
              ariaLabel="Top languages distribution"
              items={languageStats.slice(0, 8).map((l) => ({
                label: l.language,
                value: l.count,
                color: l.color,
                hint: `${l.language}: ${l.count} repos (${l.share}%)`,
              }))}
              onBarClick={(item) => setSelectedLang(item.label)}
            />
          </section>

          <div className="rr-taxonomy-grid">
            {languageStats.map((lang) => (
              <button
                key={lang.language}
                type="button"
                className={`rr-taxonomy-card ${activeLang === lang.language ? 'is-active' : ''}`}
                onClick={() => setSelectedLang(lang.language)}
              >
                <div className="rr-taxonomy-top">
                  <span className="rr-lang-name">
                    <span className="rr-lang-dot" style={{ backgroundColor: lang.color }} />
                    <strong>{lang.language}</strong>
                  </span>
                  <span className="rr-mono rr-muted-copy">{lang.share}%</span>
                </div>
                <div className="rr-taxonomy-metrics rr-mono">
                  <span>{lang.count} repos</span>
                  <span>★ {formatCompactNumber(lang.stars)}</span>
                  <span>Avg {lang.avgScore.toFixed(1)}</span>
                </div>
              </button>
            ))}
          </div>

          {activeLang && (
            <section className="rr-section">
              <div className="rr-section-head">
                <h2>{activeLang} Repositories ({filteredRepos.length})</h2>
                <button
                  type="button"
                  className="rr-link-more"
                  onClick={() => navigate(`/discover?language=${encodeURIComponent(activeLang)}`)}
                >
                  Filter in Discover →
                </button>
              </div>
              <div className="rr-grid">
                {filteredRepos.slice(0, 12).map((repo) => (
                  <RepoCard key={repo.id} repo={repo} />
                ))}
              </div>
            </section>
          )}
        </>
      )}
    </AppShell>
  );
}

export function TopicsPage() {
  const navigate = useNavigate();
  const { repos, topicStats, reposLoading, reposError, refreshCatalog } = useApp();
  const [filter, setFilter] = useState('');
  const [selectedTopic, setSelectedTopic] = useState('');

  const visibleTopics = useMemo(() => {
    const q = filter.trim().toLowerCase();
    return topicStats.filter((t) => !q || t.topic.toLowerCase().includes(q));
  }, [topicStats, filter]);

  const activeTopic = selectedTopic || visibleTopics[0]?.topic || '';
  const matchingRepos = useMemo(
    () =>
      repos
        .filter((r) => !activeTopic || (r.topics || []).includes(activeTopic))
        .sort((a, b) => (b.final_score || 0) - (a.final_score || 0)),
    [repos, activeTopic]
  );

  return (
    <AppShell
      title="Explore by Topics"
      subtitle="Discover repositories grouped by GitHub topic tags and ecosystem domains."
    >
      <div className="rr-discover-controls">
        <div className="rr-input-wrap">
          <IconSearch size={15} />
          <input
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Filter topics (e.g. machine-learning, cli, django, react)…"
            aria-label="Filter topics"
          />
        </div>
      </div>

      {reposError ? (
        <ErrorState message={reposError} onRetry={() => refreshCatalog()} />
      ) : reposLoading ? (
        <div className="rr-grid">{[1, 2, 3].map((n) => <SkeletonCard key={n} />)}</div>
      ) : visibleTopics.length === 0 ? (
        <EmptyState title="No topics found" description="No repository topics match your filter." />
      ) : (
        <>
          <div className="rr-topic-cloud rr-panel">
            {visibleTopics.slice(0, 60).map((t) => (
              <button
                key={t.topic}
                type="button"
                className={`rr-topic-pill ${activeTopic === t.topic ? 'is-active' : ''}`}
                onClick={() => setSelectedTopic(t.topic)}
              >
                <span>#{t.topic}</span>
                <span className="rr-mono">{t.count}</span>
              </button>
            ))}
          </div>

          {activeTopic && (
            <section className="rr-section">
              <div className="rr-section-head">
                <h2>#{activeTopic} ({matchingRepos.length})</h2>
                <button
                  type="button"
                  className="rr-link-more"
                  onClick={() => navigate(`/discover?topic=${encodeURIComponent(activeTopic)}`)}
                >
                  Open in Discover →
                </button>
              </div>
              <div className="rr-grid">
                {matchingRepos.slice(0, 12).map((repo) => (
                  <RepoCard key={repo.id} repo={repo} />
                ))}
              </div>
            </section>
          )}
        </>
      )}
    </AppShell>
  );
}
