import { useNavigate } from 'react-router-dom';
import { formatCompactNumber, formatRelativeDate, getLanguageColor } from '../../utils/repos';
import { Button } from '../ui/Primitives';
import {
  IconActivity,
  IconClock,
  IconExternal,
  IconEye,
  IconFork,
  IconGitHub,
  IconIssue,
  IconRefresh,
  IconShield,
  IconStar,
  IconUsers,
} from '../ui/Icons';

function formatSizeKb(kb) {
  const num = Number(kb || 0);
  if (num <= 0) return '—';
  if (num < 1024) return `${num} KB`;
  if (num < 1024 * 1024) return `${(num / 1024).toFixed(1)} MB`;
  return `${(num / (1024 * 1024)).toFixed(2)} GB`;
}

function formatDate(iso) {
  if (!iso) return '—';
  try {
    return new Date(iso).toLocaleDateString(undefined, {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
    });
  } catch {
    return '—';
  }
}

export default function LiveRepoResult({
  repo,
  refreshing = false,
  onRefresh,
  commits = [],
  commitsHasMore = false,
  commitsLoading = false,
  onLoadMoreCommits,
  contributors = [],
  contributorsHasMore = false,
  contributorsLoading = false,
  onLoadMoreContributors,
}) {
  const navigate = useNavigate();
  if (!repo) return null;

  const isCached = Boolean(repo.meta?.cached);
  const fetchedLabel = repo.meta?.fetched_at ? formatRelativeDate(repo.meta.fetched_at) : '';
  const languages = Array.isArray(repo.languages) ? repo.languages : [];
  const topics = Array.isArray(repo.topics) ? repo.topics : [];
  const activity = Array.isArray(repo.recent_activity) ? repo.recent_activity : [];
  const contributorsCount =
    repo.contributors_count ??
    repo.contributors?.total_count ??
    (contributors.length > 0 ? contributors.length : null);

  return (
    <div className="rr-live-result">
      {/* Repository Header Card */}
      <section className="rr-live-hero">
        <div className="rr-live-hero-top">
          <div className="rr-live-identity">
            {repo.owner?.avatar_url ? (
              <img
                src={repo.owner.avatar_url}
                alt={`${repo.owner.login} avatar`}
                className="rr-live-avatar"
                loading="lazy"
              />
            ) : (
              <div className="rr-live-avatar rr-live-avatar-fallback" aria-hidden="true">
                {(repo.owner?.login || '?')[0].toUpperCase()}
              </div>
            )}

            <div className="rr-live-title-group">
              <div className="rr-live-badges">
                <a
                  href={repo.owner?.html_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="rr-live-owner-link"
                >
                  {repo.owner?.login}
                </a>
                <span className="rr-live-badge is-vis">
                  {repo.visibility || (repo.private ? 'private' : 'public')}
                </span>
                {repo.archived && <span className="rr-live-badge is-warn">Archived</span>}
                {repo.fork && <span className="rr-live-badge">Fork</span>}
                <span className={`rr-live-badge ${isCached ? 'is-cached' : 'is-fresh'}`}>
                  <span className="rr-live-dot" />
                  {isCached ? 'Cached' : 'Live from GitHub'}
                </span>
              </div>

              <h2 className="rr-live-name">{repo.full_name}</h2>
              {repo.description && <p className="rr-live-desc">{repo.description}</p>}
            </div>
          </div>

          <div className="rr-live-actions">
            <Button
              variant="outline"
              size="sm"
              onClick={onRefresh}
              disabled={refreshing}
              title="Bypass cache and fetch latest data from GitHub"
            >
              <IconRefresh size={14} className={refreshing ? 'rr-spin' : ''} />
              {refreshing ? 'Refreshing…' : 'Refresh'}
            </Button>
            {repo.homepage && (
              <a
                href={repo.homepage}
                target="_blank"
                rel="noopener noreferrer"
                className="rr-btn rr-btn-outline rr-btn-sm"
              >
                <IconExternal size={14} /> Website
              </a>
            )}
            <a
              href={repo.html_url}
              target="_blank"
              rel="noopener noreferrer"
              className="rr-btn rr-btn-primary rr-btn-sm"
            >
              <IconGitHub size={14} /> View on GitHub
            </a>
          </div>
        </div>

        {/* Metadata Strip */}
        <div className="rr-live-meta-strip">
          {repo.language && (
            <span className="rr-live-meta-item">
              <span className="rr-lang-dot" style={{ backgroundColor: getLanguageColor(repo.language) }} />
              {repo.language}
            </span>
          )}
          <span className="rr-live-meta-item">
            <IconClock size={13} /> Updated {formatRelativeDate(repo.updated_at || repo.pushed_at)}
          </span>
          <span className="rr-live-meta-item rr-mono">
            branch: {repo.default_branch || 'main'}
          </span>
          <span className="rr-live-meta-item">
            Created {formatDate(repo.created_at)}
          </span>
          {repo.license?.name && (
            <span className="rr-live-meta-item">
              <IconShield size={13} /> {repo.license.spdx_id && repo.license.spdx_id !== 'NOASSERTION' ? repo.license.spdx_id : repo.license.name}
            </span>
          )}
          {fetchedLabel && (
            <span className="rr-live-meta-item rr-muted-copy">
              Fetched {fetchedLabel}
            </span>
          )}
          {typeof repo.meta?.rate_limit_remaining === 'number' && (
            <span className="rr-live-meta-item rr-mono rr-muted-copy">
              API quota: {repo.meta.rate_limit_remaining}
            </span>
          )}
        </div>

        {/* Topics */}
        {topics.length > 0 && (
          <div className="rr-live-topics">
            {topics.map((topic) => (
              <button
                key={topic}
                type="button"
                className="rr-topic-chip"
                onClick={() => navigate(`/discover?topic=${encodeURIComponent(topic)}`)}
              >
                #{topic}
              </button>
            ))}
          </div>
        )}
      </section>

      {/* Statistics Metric Cards */}
      <section className="rr-live-stats-grid" aria-label="Repository statistics">
        <div className="rr-live-stat-card">
          <span className="rr-live-stat-label"><IconStar size={14} /> Stars</span>
          <strong className="rr-mono">{formatCompactNumber(repo.stargazers_count)}</strong>
          <small>{Number(repo.stargazers_count || 0).toLocaleString()}</small>
        </div>
        <div className="rr-live-stat-card">
          <span className="rr-live-stat-label"><IconFork size={14} /> Forks</span>
          <strong className="rr-mono">{formatCompactNumber(repo.forks_count)}</strong>
          <small>{Number(repo.forks_count || 0).toLocaleString()}</small>
        </div>
        <div className="rr-live-stat-card">
          <span className="rr-live-stat-label"><IconEye size={14} /> Watchers</span>
          <strong className="rr-mono">{formatCompactNumber(repo.watchers_count)}</strong>
          <small>{Number(repo.watchers_count || 0).toLocaleString()}</small>
        </div>
        <div className="rr-live-stat-card">
          <span className="rr-live-stat-label"><IconIssue size={14} /> Open Issues</span>
          <strong className="rr-mono">{formatCompactNumber(repo.open_issues_count)}</strong>
          <small>Issues &amp; PRs</small>
        </div>
        <div className="rr-live-stat-card">
          <span className="rr-live-stat-label"><IconActivity size={14} /> Size</span>
          <strong className="rr-mono">{formatSizeKb(repo.size_kb)}</strong>
          <small>Repository footprint</small>
        </div>
        <div className="rr-live-stat-card">
          <span className="rr-live-stat-label"><IconUsers size={14} /> Contributors</span>
          <strong className="rr-mono">
            {contributorsCount != null ? `${formatCompactNumber(contributorsCount)}+` : '—'}
          </strong>
          <small>Active community</small>
        </div>
      </section>

      {/* Main Content Grid: Commits + Languages/Activity/Contributors */}
      <div className="rr-live-body-grid">
        {/* Left column: Commits Timeline */}
        <section className="rr-panel rr-live-panel">
          <div className="rr-panel-head">
            <h3>Recent Commits</h3>
            <span className="rr-mono rr-muted-copy">{commits.length} loaded</span>
          </div>

          {commits.length === 0 ? (
            <p className="rr-muted-copy">No recent commits available from GitHub for this repository.</p>
          ) : (
            <ol className="rr-commit-timeline">
              {commits.map((commit) => (
                <li key={commit.sha} className="rr-commit-item">
                  <span className="rr-commit-node" aria-hidden="true" />
                  <div className="rr-commit-content">
                    <div className="rr-commit-top">
                      <a
                        href={commit.html_url || repo.html_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="rr-commit-msg"
                      >
                        {commit.message}
                      </a>
                      <a
                        href={commit.html_url || repo.html_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="rr-commit-sha rr-mono"
                      >
                        {commit.short_sha}
                      </a>
                    </div>
                    <div className="rr-commit-meta">
                      {commit.author?.avatar_url && (
                        <img
                          src={commit.author.avatar_url}
                          alt={commit.author.login || commit.author.name}
                          className="rr-commit-avatar"
                          loading="lazy"
                        />
                      )}
                      <span>{commit.author?.login || commit.author?.name || 'Unknown'}</span>
                      <span>·</span>
                      <span>{formatRelativeDate(commit.date)}</span>
                    </div>
                  </div>
                </li>
              ))}
            </ol>
          )}

          {commitsHasMore && (
            <div className="rr-live-panel-foot">
              <Button variant="outline" size="sm" onClick={onLoadMoreCommits} disabled={commitsLoading}>
                {commitsLoading ? 'Loading commits…' : 'Load more commits'}
              </Button>
            </div>
          )}
        </section>

        {/* Right column: Language Breakdown & Recent Activity */}
        <div className="rr-live-side-stack">
          <section className="rr-panel rr-live-panel">
            <div className="rr-panel-head">
              <h3>Language Distribution</h3>
              <span className="rr-mono rr-muted-copy">
                {languages.length} language{languages.length === 1 ? '' : 's'}
              </span>
            </div>

            {languages.length === 0 ? (
              <p className="rr-muted-copy">Language breakdown unavailable.</p>
            ) : (
              <>
                <div className="rr-lang-stack-bar" role="img" aria-label="Language distribution">
                  {languages.map((lang) => (
                    <span
                      key={lang.name}
                      style={{
                        width: `${Math.max(1.5, lang.percentage)}%`,
                        backgroundColor: getLanguageColor(lang.name),
                      }}
                      title={`${lang.name}: ${lang.percentage}%`}
                    />
                  ))}
                </div>
                <div className="rr-lang-legend">
                  {languages.map((lang) => (
                    <div key={lang.name} className="rr-lang-legend-item">
                      <span className="rr-lang-dot" style={{ backgroundColor: getLanguageColor(lang.name) }} />
                      <span className="rr-lang-legend-name">{lang.name}</span>
                      <span className="rr-mono rr-muted-copy">{lang.percentage}%</span>
                    </div>
                  ))}
                </div>
              </>
            )}
          </section>

          <section className="rr-panel rr-live-panel">
            <div className="rr-panel-head">
              <h3>Recent Activity</h3>
              <span className="rr-mono rr-muted-copy">Latest signals</span>
            </div>

            {activity.length === 0 ? (
              <p className="rr-muted-copy">No recent public activity events reported.</p>
            ) : (
              <div className="rr-live-activity-list">
                {activity.map((ev, idx) => (
                  <div key={ev.id || idx} className="rr-live-activity-item">
                    {ev.actor?.avatar_url ? (
                      <img
                        src={ev.actor.avatar_url}
                        alt={ev.actor.login}
                        className="rr-activity-avatar"
                        loading="lazy"
                      />
                    ) : (
                      <span className="rr-activity-avatar rr-live-avatar-fallback" aria-hidden="true">
                        {(ev.actor?.login || '•')[0].toUpperCase()}
                      </span>
                    )}
                    <div className="rr-live-activity-body">
                      <p>
                        <strong>{ev.actor?.login}</strong> {ev.summary}
                      </p>
                      <small>{formatRelativeDate(ev.created_at)}</small>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      </div>

      {/* Contributors Section */}
      <section className="rr-panel rr-live-panel">
        <div className="rr-panel-head">
          <h3>Top Contributors</h3>
          <span className="rr-mono rr-muted-copy">
            {contributors.length} shown{contributorsCount ? ` · ~${formatCompactNumber(contributorsCount)} total` : ''}
          </span>
        </div>

        {contributors.length === 0 ? (
          <p className="rr-muted-copy">Contributor details are currently unavailable from GitHub.</p>
        ) : (
          <div className="rr-contributors-grid">
            {contributors.map((person) => (
              <a
                key={`${person.id || person.login}`}
                href={person.html_url || `https://github.com/${person.login}`}
                target="_blank"
                rel="noopener noreferrer"
                className="rr-contributor-card"
              >
                {person.avatar_url ? (
                  <img
                    src={person.avatar_url}
                    alt={`${person.login} avatar`}
                    className="rr-contributor-avatar"
                    loading="lazy"
                  />
                ) : (
                  <span className="rr-contributor-avatar rr-live-avatar-fallback">
                    {(person.login || '?')[0].toUpperCase()}
                  </span>
                )}
                <div className="rr-contributor-info">
                  <strong>@{person.login}</strong>
                  <small className="rr-mono">
                    {formatCompactNumber(person.contributions)} commit{person.contributions === 1 ? '' : 's'}
                  </small>
                </div>
              </a>
            ))}
          </div>
        )}

        {contributorsHasMore && (
          <div className="rr-live-panel-foot">
            <Button
              variant="outline"
              size="sm"
              onClick={onLoadMoreContributors}
              disabled={contributorsLoading}
            >
              {contributorsLoading ? 'Loading contributors…' : 'Load more contributors'}
            </Button>
          </div>
        )}
      </section>
    </div>
  );
}
