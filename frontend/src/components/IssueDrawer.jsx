import { useEffect } from 'react';
import { sendIssueFeedback, updateSavedIssue, saveIssue } from '../api';

export default function IssueDrawer({ item, onClose, onToast, savedId }) {
  useEffect(() => { const close = (e) => e.key === 'Escape' && onClose(); window.addEventListener('keydown', close); return () => window.removeEventListener('keydown', close); }, [onClose]);
  if (!item) return null;
  const { issue, repo, reasons } = item;
  const feedback = async (kind) => { await sendIssueFeedback(issue.id, kind); onToast('Thanks for the feedback.'); };
  const progress = async () => { if (savedId) await updateSavedIssue(savedId, { status: 'in_progress' }); else await saveIssue(issue.id, 'in_progress'); onToast('Marked in progress.'); };
  return <div className="drawer-scrim" onClick={(e) => e.currentTarget === e.target && onClose()}><aside className="issue-drawer" role="dialog" aria-modal="true" aria-label="Issue details"><button className="drawer-close" aria-label="Close issue details" onClick={onClose}>×</button><p className="match-repo">{repo.full_name}</p><h2>{issue.title}</h2><section><h3>Summary</h3><p>{issue.ai_summary || 'No AI summary is available yet.'}</p></section><section><h3>Why this matches you</h3><ul className="match-reasons">{reasons.map((r) => <li key={r}>✓ {r}</li>)}</ul></section><section><h3>Learn with Bugs</h3><div className="guide-tabs"><button>Concepts</button><button>Where to look</button><button>Steps</button></div><div className="guide-copy">{issue.ai_learning_guide || 'Generate a guide from the issue page to explore implementation steps.'}</div></section><div className="drawer-actions"><a className="btn btn-outline" href={issue.issue_url} target="_blank" rel="noreferrer">Open on GitHub</a><button className="btn" onClick={progress}>Mark in progress</button></div><div className="feedback-row"><span>Was this guide useful?</span><button aria-label="Guide helpful" onClick={() => feedback('guide_helpful')}>👍</button><button aria-label="Guide unhelpful" onClick={() => feedback('guide_unhelpful')}>👎</button></div></aside></div>;
}
