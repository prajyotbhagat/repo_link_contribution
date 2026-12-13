import { useNavigate } from 'react-router-dom';
import { useAuth } from '../../contexts/auth';
import { useApp } from '../../contexts/app';
import { clampScore, formatCompactNumber, formatRelativeDate } from '../../utils/repos';
import { LanguageBadge, ScorePill } from './Primitives';
import { IconClock, IconExternal, IconEye, IconFork, IconIssue, IconStar } from './Icons';

export default function RepoCard({
  repo,
  onTopicClick,
  onLanguageClick,
  compact = false,
  rank,
}) {
  const navigate = useNavigate();
  const { user } = useAuth();
  const { starredIds, toggleStarRepo, setPreviewRepo, recordRecentRepo } = useApp();

  const starred = !!user && starredIds.has(repo.id);
  const topics = (repo.topics || []).slice(0, compact ? 2 : 3);
  const recentCount = Number(repo.recent_issues_count || 0);

  const openDetail = () => {
    recordRecentRepo(repo);
    navigate(`/repo/${repo.id}`);
  };

  return (
    <article
      className={`rr-card ${compact ? 'is-compact' : ''}`}
      onClick={openDetail}
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === 'Enter') openDetail();
      }}
    >
      <div className="rr-card-head">
        <div className="rr-card-identity">
          <div className="rr-repo-monogram" aria-hidden="true">
            {rank ? `#${rank}` : (repo.name || '?')[0].toUpperCase()}
          </div>
          <div className="rr-card-titles">
            <div className="rr-card-owner">{repo.owner}</div>
            <h3 className="rr-card-name" title={repo.full_name}>
              {repo.name}
            </h3>
          </div>
        </div>

        <div className="rr-card-actions" onClick={(e) => e.stopPropagation()}>
          <button
            type="button"
            className={`rr-star-btn ${starred ? 'is-starred' : ''}`}
            onClick={() => toggleStarRepo(repo)}
            aria-label={starred ? `Unstar ${repo.full_name}` : `Star ${repo.full_name} for issue emails`}
            title={starred ? 'Watching for issue emails (click to unstar)' : 'Star for issue email notifications'}
          >
            <IconStar size={14} filled={starred} />
          </button>
          <ScorePill score={repo.final_score} />
        </div>
      </div>

      <p className="rr-card-desc">
        {repo.description || 'No repository description provided.'}
      </p>

      {/* Subtle 4-metric health bar using real backend scores */}
      <div className="rr-health-strip" title={`Activity ${clampScore(repo.activity_score).toFixed(0)} · Docs ${clampScore(repo.doc_score).toFixed(0)} · Maintenance ${clampScore(repo.maintenance_score).toFixed(0)} · Beginner ${clampScore(repo.beginner_score).toFixed(0)}`}>
        <span style={{ width: `${clampScore(repo.activity_score)}%` }} className="seg-activity" />
        <span style={{ width: `${clampScore(repo.doc_score)}%` }} className="seg-docs" />
        <span style={{ width: `${clampScore(repo.maintenance_score)}%` }} className="seg-maint" />
      </div>

      {topics.length > 0 && (
        <div className="rr-topic-row" onClick={(e) => e.stopPropagation()}>
          {topics.map((topic) => (
            <button
              key={topic}
              type="button"
              className="rr-topic-chip"
              onClick={() => {
                if (onTopicClick) onTopicClick(topic);
                else navigate(`/discover?topic=${encodeURIComponent(topic)}`);
              }}
            >
              {topic}
            </button>
          ))}
        </div>
      )}

      <div className="rr-card-meta">
        <div className="rr-meta-items">
          <div onClick={(e) => e.stopPropagation()}>
            <LanguageBadge
              language={repo.language}
              onClick={
                onLanguageClick
                  ? () => onLanguageClick(repo.language)
                  : () => navigate(`/discover?language=${encodeURIComponent(repo.language)}`)
              }
            />
          </div>
          <span className="rr-mono-stat" title="Stars">
            <IconStar size={13} /> {formatCompactNumber(repo.stars)}
          </span>
          <span className="rr-mono-stat" title="Forks">
            <IconFork size={13} /> {formatCompactNumber(repo.forks)}
          </span>
          {typeof repo.open_issues === 'number' && (
            <span className="rr-mono-stat" title="Open issues">
              <IconIssue size={13} /> {formatCompactNumber(repo.open_issues)}
            </span>
          )}
          {repo.last_commit && (
            <span className="rr-mono-stat" title={`Last commit: ${new Date(repo.last_commit).toLocaleString()}`}>
              <IconClock size={12} /> {formatRelativeDate(repo.last_commit)}
            </span>
          )}
        </div>
      </div>

      <div className="rr-card-foot" onClick={(e) => e.stopPropagation()}>
        <span className={`rr-activity-pill ${recentCount > 0 ? 'has-recent' : ''}`}>
          <span className="rr-pulse-dot" />
          {recentCount > 0 ? `${recentCount} recent issue${recentCount > 1 ? 's' : ''}` : 'No 5d issues'}
        </span>

        <div className="rr-foot-btns">
          <button
            type="button"
            className="rr-ghost-btn"
            onClick={() => {
              recordRecentRepo(repo);
              setPreviewRepo(repo);
            }}
            title="Quick preview"
          >
            <IconEye size={13} /> Preview
          </button>
          {repo.repo_url && (
            <a
              href={repo.repo_url}
              target="_blank"
              rel="noopener noreferrer"
              className="rr-ghost-btn"
              title="Open on GitHub"
            >
              <IconExternal size={13} /> GitHub
            </a>
          )}
        </div>
      </div>
    </article>
  );
}
