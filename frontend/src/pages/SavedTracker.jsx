import { useEffect, useState } from 'react';
import AppNav from '../components/AppNav';
import { fetchSavedIssues, updateSavedIssue } from '../api';

export default function SavedTracker({ initial = 'saved' }) {
  const [items, setItems] = useState([]); const [tab, setTab] = useState(initial); const [error, setError] = useState('');
  const load = () => fetchSavedIssues().then((r) => setItems(r.results)).catch((e) => setError(e.message));
  useEffect(load, []);
  const move = async (item, status) => { await updateSavedIssue(item.id, { status }); load(); };
  const groups = ['saved', 'in_progress', 'merged'];
  return <div className="app-shell"><AppNav authMsg={null} setAuthMsg={() => {}}/><main className="for-you"><header className="for-you-head"><div><p className="eyebrow">MY WORK</p><h1>{initial === 'saved' ? 'Saved issues' : 'Contribution tracker'}</h1><p>Keep a clear record of what you plan, start, and ship.</p></div></header><div className="tracker-tabs">{groups.map((status) => <button className={tab === status ? 'active' : ''} key={status} onClick={() => setTab(status)}>{status.replace('_', ' ')}</button>)}</div>{error && <p className="form-error">{error}</p>}<div className="tracker-list">{items.filter((x) => x.status === tab).map((item) => <article key={item.id} className="tracker-item"><div><p className="match-repo">{item.issue.repository_name}</p><h2>{item.issue.title}</h2><p className="match-facts">Difficulty {item.issue.difficulty}/5 · ~{item.issue.est_hours} hours</p></div><select aria-label={`Change status for ${item.issue.title}`} value={item.status} onChange={(e) => move(item, e.target.value)}>{groups.map((status) => <option key={status} value={status}>{status.replace('_', ' ')}</option>)}</select></article>)}</div>{!items.some((x) => x.status === tab) && <div className="empty-state"><h2>No {tab.replace('_', ' ')} issues yet</h2></div>}</main></div>;
}
