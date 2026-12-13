import { useMemo } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useApp } from '../contexts/app';
import AppShell from '../components/ui/AppShell';
import RepoCard from '../components/ui/RepoCard';
import { Button, EmptyState, ErrorState, SkeletonCard } from '../components/ui/Primitives';
import { IconClock, IconExternal } from '../components/ui/Icons';
import { formatRelativeDate } from '../utils/repos';

export function RecentlyViewed() {
  const navigate = useNavigate();
  const { recentRepos, clearRecentRepos } = useApp();

  return (
    <AppShell
      title="Recently Viewed"
      subtitle="Repositories you inspected or previewed recently in this workspace."
      actions={
        recentRepos.length > 0 && (
          <Button variant="outline" size="sm" onClick={clearRecentRepos}>
            Clear history
          </Button>
        )
      }
    >
      {recentRepos.length === 0 ? (
        <EmptyState
          title="No recently viewed repositories"
          description="Explore repositories and open any detail page or preview drawer to resume here later."
          action={<Button onClick={() => navigate('/discover')}>Discover repositories</Button>}
        />
      ) : (
        <div className="rr-grid">
          {recentRepos.map((repo) => (
            <RepoCard key={repo.id} repo={repo} />
          ))}
        </div>
      )}
    </AppShell>
  );
}

export function ActivityPage() {
  const { repos, reposLoading, reposError, refreshCatalog } = useApp();

  const recentCommitRepos = useMemo(
    () =>
      [...repos]
        .filter((r) => r.last_commit)
        .sort((a, b) => new Date(b.last_commit).getTime() - new Date(a.last_commit).getTime())
        .slice(0, 15),
    [repos]
  );

  const recentIssuesFeed = useMemo(() => {
    const items = [];
    for (const repo of repos) {
      for (const issue of repo.recent_issues || []) {
        items.push({ ...issue, repoId: repo.id, repoName: repo.full_name, language: repo.language });
      }
    }
    return items
      .sort((a, b) => new Date(b.created_at || 0).getTime() - new Date(a.created_at || 0).getTime())
      .slice(0, 20);
  }, [repos]);

  return (
    <AppShell
      title="Ecosystem Activity"
      subtitle="Live commit timestamps and newly opened issues across indexed repositories."
    >
      {reposError ? (
        <ErrorState message={reposError} onRetry={() => refreshCatalog()} />
      ) : reposLoading ? (
        <div className="rr-grid">{[1, 2, 3, 4].map((n) => <SkeletonCard key={n} />)}</div>
      ) : (
        <div className="rr-tech-grid">
          <section className="rr-panel">
            <div className="rr-panel-head">
              <h3>Latest Repository Commits</h3>
              <span className="rr-mono rr-muted-copy">Sorted by last_commit</span>
            </div>
            {recentCommitRepos.length === 0 ? (
              <p className="rr-muted-copy">No commit timestamps available.</p>
            ) : (
              <div className="rr-activity-list">
                {recentCommitRepos.map((r) => (
                  <Link key={r.id} to={`/repo/${r.id}`} className="rr-activity-row">
                    <div>
                      <strong>{r.full_name}</strong>
                      <span className="rr-muted-copy">{r.language || 'Open source'} · Activity score {Number(r.activity_score || 0).toFixed(0)}</span>
                    </div>
                    <span className="rr-mono rr-activity-time">
                      <IconClock size={12} /> {formatRelativeDate(r.last_commit)}
                    </span>
                  </Link>
                ))}
              </div>
            )}
          </section>

          <section className="rr-panel">
            <div className="rr-panel-head">
              <h3>Recent Open Issues (5d)</h3>
              <span className="rr-mono rr-muted-copy">{recentIssuesFeed.length} shown</span>
            </div>
            {recentIssuesFeed.length === 0 ? (
              <p className="rr-muted-copy">No open issues recorded in the last 5 days.</p>
            ) : (
              <div className="rr-activity-list">
                {recentIssuesFeed.map((iss) => (
                  <div key={iss.id} className="rr-activity-row">
                    <div>
                      <Link to={`/repo/${iss.repoId}`} className="rr-mono rr-activity-repo">
                        {iss.repoName} #{iss.github_issue_number}
                      </Link>
                      <strong>{iss.title}</strong>
                    </div>
                    <a
                      href={iss.issue_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="rr-icon-btn"
                      title="Open on GitHub"
                    >
                      <IconExternal size={14} />
                    </a>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      )}
    </AppShell>
  );
}
