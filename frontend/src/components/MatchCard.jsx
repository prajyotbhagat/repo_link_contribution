export default function MatchCard({ item, onOpen, onSave, onDismiss }) {
  const { issue, repo, match, reasons, difficulty, est_hours } = item;
  return <article className="match-card"><div className="match-card-top"><div className="match-ring" style={{ '--match': `${match * 3.6}deg` }} role="img" aria-label={`${match}% match`}><span>{match}</span></div><div><p className="match-repo">{repo.full_name} · {repo.language || 'Open source'}</p><h2>{issue.title}</h2></div><button className="more-button" aria-label="More issue actions" onClick={() => onDismiss(issue.id)}>⋯</button></div>
    <ul className="match-reasons">{reasons.map((reason) => <li key={reason}>✓ {reason}</li>)}</ul>
    <p className="match-facts">{['Beginner', 'Intermediate', 'Advanced'][Math.min(2, Math.floor((difficulty - 1) / 2))]} · ~{est_hours}h · {issue.comment_count || 0} comments · {issue.days_ago ?? 0}d ago</p>
    <div className="match-actions"><button className="btn" aria-label={`Start guide for ${issue.title}`} onClick={() => onOpen(item)}>Start with guide</button><button className="btn btn-outline" aria-label={`Save ${issue.title}`} onClick={() => onSave(issue)}>{issue.is_saved ? 'Saved' : 'Save'}</button></div>
  </article>;
}
