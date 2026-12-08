import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import AppNav from '../components/AppNav';
import MatchCard from '../components/MatchCard';
import IssueDrawer from '../components/IssueDrawer';
import { fetchMatches, saveIssue, sendIssueFeedback } from '../api';
import { useAuth } from '../contexts/auth';

export default function ForYou() {
  const { user } = useAuth(); const [items, setItems] = useState([]); const [filters, setFilters] = useState({ language: '', max_difficulty: 5 }); const [loading, setLoading] = useState(true); const [error, setError] = useState(''); const [cold, setCold] = useState(false); const [selected, setSelected] = useState(null); const [toast, setToast] = useState(''); const auth = [toast ? { text: toast, type: 'success' } : null, () => setToast('')];
  useEffect(() => {
    if (!user) return undefined;
    let active = true;
    const requestMatches = async () => {
      const response = await fetchMatches(filters);
      if (active) { setItems(response.results); setCold(response.cold_start); setLoading(false); }
    };
    requestMatches().catch((e) => { if (active) { setError(e.message); setLoading(false); } });
    return () => { active = false; };
  }, [user, filters]);
  const save = async (issue) => { try { await saveIssue(issue.id, 'saved'); setItems((all) => all.map((x) => x.issue.id === issue.id ? { ...x, issue: { ...x.issue, is_saved: true } } : x)); setToast('Issue saved.'); } catch (e) { setError(e.message); } };
  const dismiss = async (issueId) => { await sendIssueFeedback(issueId, 'not_relevant'); setItems((all) => all.filter((x) => x.issue.id !== issueId)); };
  return <div className="app-shell"><AppNav authMsg={auth[0]} setAuthMsg={auth[1]}/><main className="for-you"><header className="for-you-head"><div><p className="eyebrow">FOR YOU</p><h1>{user ? `Good to see you${user.email ? ',' : ''} ${user.email?.split('@')[0] || ''}` : 'Your open source starting point'}</h1><p>Specific issues matched to your skills and available time.</p></div><Link className="btn btn-outline" to="/onboarding">Edit profile</Link></header>{cold && <div className="cold-banner">Tell us your skills for better matches. <Link to="/onboarding">Set up your profile</Link></div>}<div className="match-filters"><input aria-label="Search issues" placeholder="Search matched issues"/><select aria-label="Language filter" value={filters.language} onChange={(e) => setFilters({ ...filters, language: e.target.value })}><option value="">All languages</option><option>Python</option><option>JavaScript</option><option>TypeScript</option></select><label>Max difficulty {filters.max_difficulty}<input aria-label="Maximum difficulty" type="range" min="1" max="5" value={filters.max_difficulty} onChange={(e) => setFilters({ ...filters, max_difficulty: Number(e.target.value) })}/></label></div>{error && <div className="form-error">{error}</div>}{loading ? <div className="match-grid">{[1,2,3,4,5,6].map((x) => <div key={x} className="match-skeleton"/>)}</div> : !user ? <div className="empty-state"><h2>Sign in to get personalized issue matches</h2></div> : items.length ? <div className="match-grid">{items.map((item) => <MatchCard key={item.issue.id} item={item} onOpen={setSelected} onSave={save} onDismiss={dismiss}/>)}</div> : <div className="empty-state"><h2>No matches with these filters</h2><button className="btn" onClick={() => setFilters({ language: '', max_difficulty: 5 })}>Reset filters</button></div>}</main><IssueDrawer item={selected} onClose={() => setSelected(null)} onToast={setToast}/></div>;
}
