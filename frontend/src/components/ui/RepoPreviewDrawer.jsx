import { useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { useApp } from '../../contexts/app';
import { useAuth } from '../../contexts/auth';
import { clampScore, formatCompactNumber, formatRelativeDate } from '../../utils/repos';
import { Button, LanguageBadge, ScorePill } from './Primitives';
import { IconClock, IconExternal, IconFolder, IconFork, IconIssue, IconStar, IconUsers, IconX } from './Icons';

export default function RepoPreviewDrawer() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const { previewRepo, setPreviewRepo, starredIds, toggleStarRepo, collections, toggleCollectionRepo } = useApp();

  useEffect(() => {
    if (!previewRepo) return undefined;
    const onKeyDown = (e) => {
      if (e.key === 'Escape') setPreviewRepo(null);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [previewRepo, setPreviewRepo]);

  if (!previewRepo) return null;

  const starred = !!user && starredIds.has(previewRepo.id);
  const scores = [
    { label: 'Activity', value: previewRepo.activity_score, cls: 'bar-cyan' },
    { label: 'Documentation', value: previewRepo.doc_score, cls: 'bar-violet' },
    { label: 'Popularity', value: previewRepo.popularity_score, cls: 'bar-green' },
    { label: 'Maintenance', value: previewRepo.maintenance_score, cls: 'bar-amber' },
    { label: 'Beginner Friendly', value: previewRepo.beginner_score, cls: 'bar-cyan' },
  ];

  return (
    <div className="rr-drawer-backdrop" onClick={(e) => e.target === e.currentTarget && setPreviewRepo(null)}>
      <aside className="rr-preview-drawer" role="dialog" aria-modal="true" aria-label={`Preview ${previewRepo.full_name}`}>
        <div className="rr-preview-head">
          <div>
            <span className="rr-eyebrow">{previewRepo.owner}</span>
            <h2>{previewRepo.full_name}</h2>
          </div>
          <div className="rr-preview-head-right">
            <ScorePill score={previewRepo.final_score} label="AI Score" />
            <button type="button" className="rr-icon-btn" onClick={() => setPreviewRepo(null)} aria-label="Close preview">
              <IconX size={16} />
            </button>
          </div>
        </div>

        <p className="rr-preview-desc">{previewRepo.description || 'No description provided.'}</p>

        <div className="rr-preview-stats">
          <div className="rr-stat-box">
            <span>Stars</span>
            <strong><IconStar size={14} /> {formatCompactNumber(previewRepo.stars)}</strong>
          </div>
          <div className="rr-stat-box">
            <span>Forks</span>
            <strong><IconFork size={14} /> {formatCompactNumber(previewRepo.forks)}</strong>
          </div>
          <div className="rr-stat-box">
            <span>Open Issues</span>
            <strong><IconIssue size={14} /> {formatCompactNumber(previewRepo.open_issues)}</strong>
          </div>
          <div className="rr-stat-box">
            <span>Contributors</span>
            <strong><IconUsers size={14} /> {formatCompactNumber(previewRepo.contributors_count)}</strong>
          </div>
        </div>

        <div className="rr-preview-meta-row">
          <LanguageBadge language={previewRepo.language} />
          {previewRepo.last_commit && (
            <span className="rr-mono-stat">
              <IconClock size={13} /> Last commit {formatRelativeDate(previewRepo.last_commit)}
            </span>
          )}
        </div>

        <div className="rr-preview-section">
          <h3>Intelligence Breakdown</h3>
          <div className="rr-score-bars">
            {scores.map((s) => (
              <div key={s.label} className="rr-score-bar-row">
                <div className="rr-score-bar-head">
                  <span>{s.label}</span>
                  <span className="rr-mono">{clampScore(s.value).toFixed(1)}</span>
                </div>
                <div className="rr-score-track">
                  <div className={`rr-score-fill ${s.cls}`} style={{ width: `${clampScore(s.value)}%` }} />
                </div>
              </div>
            ))}
          </div>
        </div>

        {(previewRepo.topics || []).length > 0 && (
          <div className="rr-preview-section">
            <h3>Topics</h3>
            <div className="rr-topic-row">
              {previewRepo.topics.map((topic) => (
                <button
                  key={topic}
                  type="button"
                  className="rr-topic-chip"
                  onClick={() => {
                    setPreviewRepo(null);
                    navigate(`/discover?topic=${encodeURIComponent(topic)}`);
                  }}
                >
                  {topic}
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="rr-preview-section">
          <h3>Save to Local Collection</h3>
          <div className="rr-topic-row">
            {Object.entries(collections).map(([name, ids]) => {
              const inList = ids.includes(previewRepo.id);
              return (
                <button
                  key={name}
                  type="button"
                  className={`rr-topic-chip ${inList ? 'is-active' : ''}`}
                  onClick={() => toggleCollectionRepo(name, previewRepo.id)}
                >
                  <IconFolder size={12} /> {name} {inList ? '✓' : '+'}
                </button>
              );
            })}
          </div>
        </div>

        {Array.isArray(previewRepo.recent_issues) && previewRepo.recent_issues.length > 0 && (
          <div className="rr-preview-section">
            <h3>Recent Issues ({previewRepo.recent_issues_count})</h3>
            <div className="rr-mini-issues">
              {previewRepo.recent_issues.slice(0, 4).map((iss) => (
                <a key={iss.id} href={iss.issue_url} target="_blank" rel="noopener noreferrer" className="rr-mini-issue">
                  <span className="rr-mono">#{iss.github_issue_number}</span>
                  <span>{iss.title}</span>
                </a>
              ))}
            </div>
          </div>
        )}

        <div className="rr-preview-actions">
          <Button
            variant={starred ? 'outline' : 'secondary'}
            onClick={() => toggleStarRepo(previewRepo)}
          >
            <IconStar size={14} filled={starred} /> {starred ? 'Watching' : 'Star for alerts'}
          </Button>
          {previewRepo.repo_url && (
            <a
              href={previewRepo.repo_url}
              target="_blank"
              rel="noopener noreferrer"
              className="rr-btn rr-btn-outline rr-btn-md"
            >
              <IconExternal size={14} /> GitHub
            </a>
          )}
          <Button
            onClick={() => {
              const targetId = previewRepo.id;
              setPreviewRepo(null);
              navigate(`/repo/${targetId}`);
            }}
          >
            Open Deep Analysis
          </Button>
        </div>
      </aside>
    </div>
  );
}
