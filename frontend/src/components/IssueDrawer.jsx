import { useEffect } from 'react';
import { Link } from 'react-router-dom';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { saveIssue, sendIssueFeedback, updateSavedIssue } from '../api';
import LearnWithBugsGuide from './LearnWithBugsGuide';
import { IconExternal, IconX } from './ui/Icons';

export default function IssueDrawer({ item, onClose, onToast, savedId }) {
  useEffect(() => {
    if (!item) return undefined;
    const close = (e) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [item, onClose]);

  if (!item) return null;
  const { issue, repo, reasons = [] } = item;

  const feedback = async (kind) => {
    try {
      await sendIssueFeedback(issue.id, kind);
      onToast('Thanks for the feedback.');
    } catch {
      onToast('Could not save feedback.');
    }
  };

  const progress = async () => {
    try {
      if (savedId) await updateSavedIssue(savedId, { status: 'in_progress' });
      else await saveIssue(issue.id, 'in_progress');
      onToast('Marked in progress.');
    } catch {
      onToast('Could not update status.');
    }
  };

  return (
    <div className="rr-drawer-backdrop" onClick={(e) => e.currentTarget === e.target && onClose()}>
      <aside className="rr-preview-drawer rr-issue-drawer" role="dialog" aria-modal="true" aria-label="Issue details">
        <div className="rr-preview-head">
          <div>
            <Link to={`/repo/${repo.id}`} className="rr-eyebrow" onClick={onClose}>
              {repo.full_name}
            </Link>
            <h2>{issue.title}</h2>
          </div>
          <button type="button" className="rr-icon-btn" aria-label="Close issue details" onClick={onClose}>
            <IconX size={16} />
          </button>
        </div>

        <div className="rr-preview-section">
          <h3>AI Summary</h3>
          <p className="rr-preview-desc">{issue.ai_summary || 'No AI summary is available yet.'}</p>
        </div>

        {reasons.length > 0 && (
          <div className="rr-preview-section">
            <h3>Why this matches you</h3>
            <ul className="rr-match-reasons">
              {reasons.map((r) => (
                <li key={r}>✓ {r}</li>
              ))}
            </ul>
          </div>
        )}

        <div className="rr-preview-section">
          <h3>Learn with Bugs</h3>
          {issue.guide_structured ? (
            <LearnWithBugsGuide issue={issue} structuredGuide={issue.guide_structured} />
          ) : issue.ai_learning_guide ? (
            <div className="rr-markdown">
              <ReactMarkdown remarkPlugins={[remarkGfm]}>{issue.ai_learning_guide}</ReactMarkdown>
            </div>
          ) : (
            <LearnWithBugsGuide issue={issue} structuredGuide={null} />
          )}
        </div>

        <div className="rr-preview-actions">
          <a className="rr-btn rr-btn-outline rr-btn-md" href={issue.issue_url} target="_blank" rel="noreferrer">
            <IconExternal size={14} /> Open on GitHub
          </a>
          <button type="button" className="rr-btn rr-btn-primary rr-btn-md" onClick={progress}>
            Mark in progress
          </button>
        </div>

        <div className="rr-feedback-row">
          <span>Was this guide useful?</span>
          <div className="rr-chip-row">
            <button type="button" className="rr-quick-chip" aria-label="Guide helpful" onClick={() => feedback('guide_helpful')}>
              👍 Helpful
            </button>
            <button type="button" className="rr-quick-chip" aria-label="Guide unhelpful" onClick={() => feedback('guide_unhelpful')}>
              👎 Not helpful
            </button>
          </div>
        </div>
      </aside>
    </div>
  );
}
