import { useMemo, useState } from 'react';
import { useApp } from '../contexts/app';
import AppShell from '../components/ui/AppShell';
import RepoCard from '../components/ui/RepoCard';
import { EmptyState, ErrorState, SkeletonCard } from '../components/ui/Primitives';

const TABS = [
  { id: 'final_score', label: 'Overall AI Score' },
  { id: 'activity_score', label: 'Most Active' },
  { id: 'popularity_score', label: 'Most Popular' },
  { id: 'beginner_score', label: 'Beginner Friendly' },
  { id: 'doc_score', label: 'Best Documented' },
];

export default function Trending() {
  const { repos, reposLoading, reposError, refreshCatalog } = useApp();
  const [tab, setTab] = useState('final_score');

  const ranked = useMemo(() => {
    return [...repos]
      .sort((a, b) => Number(b[tab] || 0) - Number(a[tab] || 0))
      .slice(0, 36);
  }, [repos, tab]);

  return (
    <AppShell
      title="Trending & Top Ranked"
      subtitle="Live rankings powered by RepoRadar commit recency, maintenance health, documentation NLP, and popularity scores."
    >
      <div className="rr-tabs-bar" role="tablist" aria-label="Ranking metric">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={tab === t.id}
            className={`rr-tab-btn ${tab === t.id ? 'is-active' : ''}`}
            onClick={() => setTab(t.id)}
          >
            {t.label}
          </button>
        ))}
      </div>

      {reposError ? (
        <ErrorState message={reposError} onRetry={() => refreshCatalog()} />
      ) : reposLoading ? (
        <div className="rr-grid">
          {[1, 2, 3, 4, 5, 6].map((n) => <SkeletonCard key={n} />)}
        </div>
      ) : ranked.length === 0 ? (
        <EmptyState title="No repositories ranked yet" description="Run the crawler to index repositories." />
      ) : (
        <div className="rr-grid">
          {ranked.map((repo, index) => (
            <RepoCard key={repo.id} repo={repo} rank={index + 1} />
          ))}
        </div>
      )}
    </AppShell>
  );
}
