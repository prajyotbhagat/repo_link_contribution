import { useEffect, useRef, useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { fetchRepo, fetchRecentIssues, starRepo, unstarRepo, saveIssue, unsaveIssue, claimRepository } from '../api';
import { useAuth } from '../contexts/auth';
import AuthPanel from '../components/AuthPanel';
import ChatDrawer from '../components/ChatDrawer';
import SiteFooter from '../components/SiteFooter';
import LearnWithBugsGuide from '../components/LearnWithBugsGuide';

function fmt(n) { return n >= 1000 ? (n / 1000).toFixed(1) + 'k' : String(n ?? 0); }


function issueAge(days) {
  if (days === 0) return 'opened today';
  if (days === 1) return 'opened 1 day ago';
  return `opened ${days} days ago`;
}

export default function RepoDetail() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { user } = useAuth();
  const [repo, setRepo] = useState(null);
  const [issues, setIssues] = useState([]);
  const [loading, setLoading] = useState(true);
  const [authMsg, setAuthMsg] = useState({ text: '', type: '' });
  const [chatIssue, setChatIssue] = useState(null);
  const [openGuideIds, setOpenGuideIds] = useState(() => new Set());
  const [mountedGuideIds, setMountedGuideIds] = useState(() => new Set());
  const issueCardRefs = useRef({});
  const prevUserIdRef = useRef(undefined);

  useEffect(() => {
    Promise.all([fetchRepo(id), fetchRecentIssues(id)])
      .then(([r, i]) => { setRepo(r); setIssues(i.issues || []); })
      .catch(console.error)
      .finally(() => setLoading(false));
  }, [id]);

  useEffect(() => {
    if (user === undefined) return;
    const nextUserId = user?.id ?? null;
    if (prevUserIdRef.current === undefined) {
      prevUserIdRef.current = nextUserId;
      return;
    }
    if (prevUserIdRef.current === nextUserId) return;
    prevUserIdRef.current = nextUserId;

    if (nextUserId === null) return;

    fetchRepo(id).then(setRepo).catch(console.error);
  }, [user, id]);

  const toggleStar = async () => {
    if (!user) { setAuthMsg({ text: 'Please login first to star this repository.', type: 'error' }); return; }
    try {
      if (repo.is_starred) { await unstarRepo(id); setRepo(r => ({ ...r, is_starred: false })); setAuthMsg({ text: 'Removed from notifications.', type: 'success' }); }
      else { await starRepo(id); setRepo(r => ({ ...r, is_starred: true })); setAuthMsg({ text: 'Added to notifications!', type: 'success' }); }
    } catch (e) { setAuthMsg({ text: e.message, type: 'error' }); }
  };

  const openChat = (issue) => {
    if (!user) { setAuthMsg({ text: 'Please login first to use the Beginner Guide.', type: 'error' }); return; }
    setChatIssue(issue);
  };
  const save = async (issue) => { try { issue.is_saved ? await unsaveIssue(repo.id, issue.id) : await saveIssue(issue.id, 'saved'); setIssues(items => items.map(i => i.id === issue.id ? { ...i, is_saved: !issue.is_saved } : i)); } catch (e) { setAuthMsg({ text: e.message, type: 'error' }); } };
  const track = async (issue) => { try { await saveIssue(issue.id, 'in_progress'); setAuthMsg({ text: 'Marked in progress in your tracker.', type: 'success' }); } catch (e) { setAuthMsg({ text: e.message, type: 'error' }); } };
  const claim = async () => { try { const r = await claimRepository(repo.id); setAuthMsg({ text: `Maintainer claim: ${r.status}.`, type: 'success' }); } catch (e) { setAuthMsg({ text: e.message, type: 'error' }); } };
  const toggleGuide = (issueId) => {
    setOpenGuideIds((current) => {
      const next = new Set(current);
      if (next.has(issueId)) next.delete(issueId);
      else {
        next.add(issueId);
        setMountedGuideIds((mounted) => new Set(mounted).add(issueId));
      }
      return next;
    });
  };
  const collapseGuide = (issueId) => {
    setOpenGuideIds((current) => { const next = new Set(current); next.delete(issueId); return next; });
    requestAnimationFrame(() => issueCardRefs.current[issueId]?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }));
  };
  const collapseAllGuides = () => setOpenGuideIds(new Set());



  if (loading) return (
    <div className="page-shell">
      <div className="hero-backdrop" aria-hidden="true" />
      <main className="page"><div className="loader"><div className="spinner" /><p>Loading…</p></div></main>
    </div>
  );

  return (
    <div className="page-shell">
      <div className="hero-backdrop" aria-hidden="true" />
      <nav className="top-nav">
        <div className="top-nav-inner">
          <div className="top-nav-left">
            <a className="nav-brand" href="#/" onClick={e => { e.preventDefault(); navigate('/'); }}>
              <span className="nav-brand-dot" />
              <span>RepoRadar</span>
            </a>
            <button className="nav-pill-btn" onClick={() => navigate('/')}>← Back to search</button>
          </div>
          <AuthPanel authMsg={authMsg} setAuthMsg={setAuthMsg} />
        </div>
      </nav>
      <main className="page">

        {repo && (
          <section className="hero">
            <div className="hero-top">
              <div>
                <div className="repo-kicker">Repository Overview</div>
                <h1 className="repo-name">{repo.full_name}</h1>
                <div className="repo-owner">{repo.owner}</div>
              </div>
              <div className="score-badge">
                <strong>{Number(repo.final_score || 0).toFixed(1)}</strong>
                <span>AI Score</span>
              </div>
            </div>
            <p className="repo-description">{repo.description || 'No description available.'}</p>
            <div className="hero-actions">
              <button className={`detail-star-btn ${user && repo.is_starred ? 'active' : ''}`} onClick={toggleStar}>
                {user && repo.is_starred ? '★ Watching for issue emails' : '☆ Star for issue emails'}
              </button>
              <a className="btn btn-sm btn-outline" href={repo.repo_url} target="_blank" rel="noopener noreferrer"
                style={{ textDecoration: 'none', whiteSpace: 'nowrap', marginLeft: '0.5rem' }}>Open on GitHub</a>
              {user && <button className="btn btn-sm btn-outline" onClick={claim}>Claim maintainer access</button>}
            </div>
            <div className="meta-row" style={{ marginTop: '1rem' }}>
              {repo.language && <span className="pill">⚙ {repo.language}</span>}
              <span className="pill">⭐ {fmt(repo.stars)}</span>
              <span className="pill">🍴 {fmt(repo.forks)}</span>
              <span className="pill">👥 {fmt(repo.contributors_count)}</span>
              <span className="pill">🐛 {fmt(repo.open_issues)} open issues</span>
            </div>
            <div className="topics" style={{ marginTop: '0.75rem' }}>
              {(repo.topics || []).map(t => <span key={t} className="topic">{t}</span>)}
            </div>
          </section>
        )}

        <section className="section">
          <div className="section-head">
            <div>
              <h2>Recent Issues</h2>
              <p>Open issues from the last 5 days for this repository.</p>
            </div>
            {openGuideIds.size > 0 && <button type="button" className="collapse-all-guides" onClick={collapseAllGuides}>Collapse all</button>}
          </div>
          {issues.length === 0 ? (
            <div className="empty">No open issues were created in the last 5 days.</div>
          ) : (
            <div className="issues-list">
              {issues.map(issue => (
                <article key={issue.id} className="issue-card" ref={(node) => { issueCardRefs.current[issue.id] = node; }}>
                  <div className="issue-card-header">
                    <a className="issue-title" href={issue.issue_url} target="_blank" rel="noopener noreferrer">
                      #{issue.github_issue_number} {issue.title}
                    </a>
                    <button
                      type="button"
                      className="chat-btn"
                      aria-expanded={openGuideIds.has(issue.id)}
                      aria-controls={`guide-${issue.id}`}
                      onClick={() => toggleGuide(issue.id)}
                    >
                      {openGuideIds.has(issue.id) ? 'Hide guide ▲' : 'Guide for Beginner ▼'}
                    </button>
                  </div>
                  <div className="issue-meta">
                    <span className="issue-age">{issueAge(issue.days_ago)}</span>
                    {(issue.labels || []).map(label => {
                      const cls = label.toLowerCase().includes('bug') ? 'bug' : label.toLowerCase().includes('good first') ? 'gfi' : '';
                      return <span key={label} className={`label-chip ${cls}`}>{label}</span>;
                    })}
                  </div>
                  <div className="issue-actions"><span className={`difficulty difficulty-${issue.difficulty_label?.toLowerCase()}`}>{issue.difficulty_label}</span><button onClick={() => save(issue)}>{issue.is_saved ? 'Saved' : 'Save issue'}</button><button onClick={() => track(issue)}>Track contribution</button></div>
                  {issue.ai_summary && <div className="summary">{issue.ai_summary}</div>}
                  {mountedGuideIds.has(issue.id) && <div id={`guide-${issue.id}`} className={`issue-guide-panel ${openGuideIds.has(issue.id) ? 'is-open' : ''}`} aria-hidden={!openGuideIds.has(issue.id)}><div className="issue-guide-panel-inner"><LearnWithBugsGuide issue={issue} guide={issue.ai_learning_guide} onRegenerate={() => openChat(issue)} onCollapse={() => collapseGuide(issue.id)} /></div></div>}
                </article>
              ))}
            </div>
          )}
        </section>
      </main>
      <SiteFooter />
      {chatIssue && <ChatDrawer issue={chatIssue} onClose={() => setChatIssue(null)} />}
    </div>
  );
}
