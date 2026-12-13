import { Link } from 'react-router-dom';
import { getLanguageColor } from '../utils/repos';
import { IconX } from './ui/Icons';

export default function MatchCard({ item, onOpen, onSave, onDismiss }) {
  const { issue, repo, match, reasons = [], difficulty, est_hours } = item;
  const hasMatch = typeof match === 'number';
  const diffLabel = ['Beginner', 'Intermediate', 'Advanced'][Math.min(2, Math.floor((Number(difficulty || 2) - 1) / 2))];

  return (
    <article className="rr-match-card">
      <div className="rr-match-head">
        {hasMatch && (
          <div
            className="rr-match-ring"
            style={{ '--match': `${Math.min(100, Math.max(0, match)) * 3.6}deg` }}
            role="img"
            aria-label={`${match}% match`}
            title="Backend match score"
          >
            <span className="rr-mono">{match}</span>
          </div>
        )}

        <div className="rr-match-titles">
          <Link to={`/repo/${repo.id}`} className="rr-match-repo rr-mono">
            {repo.language && (
              <span className="rr-lang-dot" style={{ backgroundColor: getLanguageColor(repo.language) }} />
            )}
            <span>{repo.full_name}</span>
          </Link>
          <h3>{issue.title}</h3>
        </div>

        <button
          type="button"
          className="rr-icon-btn"
          aria-label="Dismiss issue as not relevant"
          title="Not relevant"
          onClick={() => onDismiss(issue.id)}
        >
          <IconX size={14} />
        </button>
      </div>

      {reasons.length > 0 && (
        <ul className="rr-match-reasons">
          {reasons.map((reason) => (
            <li key={reason}>✓ {reason}</li>
          ))}
        </ul>
      )}

      <p className="rr-match-facts rr-mono">
        {diffLabel} · ~{est_hours}h · {issue.comment_count || 0} comments · {issue.days_ago ?? 0}d ago
      </p>

      <div className="rr-match-actions">
        <button
          type="button"
          className="rr-btn rr-btn-primary rr-btn-sm"
          aria-label={`Start guide for ${issue.title}`}
          onClick={() => onOpen(item)}
        >
          Open guide
        </button>
        <button
          type="button"
          className="rr-btn rr-btn-outline rr-btn-sm"
          aria-label={`Save ${issue.title}`}
          onClick={() => onSave(issue)}
        >
          {issue.is_saved ? 'Saved ✓' : 'Save'}
        </button>
      </div>
    </article>
  );
}
