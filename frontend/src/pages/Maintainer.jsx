import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { apiFetch } from '../api';
import { fetchMaintainerStats, updateGuide } from '../api';

export default function Maintainer() {
  const [repos, setRepos] = useState([]); const [stats, setStats] = useState({}); const [message, setMessage] = useState('');
  const load = () => apiFetch('/maintainer/repositories/')
    .then((r) => {
      setRepos(r.repositories);
      r.repositories.filter((x) => x.status === 'approved').forEach((x) => {
        fetchMaintainerStats(x.id).then((s) => setStats((old) => ({ ...old, [x.id]: s })));
      });
    })
    .catch((e) => setMessage(e.message));
  useEffect(load, []);
  const edit = async (issue, guide) => { try { await updateGuide(issue.id, guide); setMessage('Guide updated.'); load(); } catch (e) { setMessage(e.message); } };
  return <main className="workspace page"><Link className="legal-back" to="/">← Explore repositories</Link><h1>Maintainer view</h1><p className="workspace-message">{message}</p>{repos.length ? repos.map(repo => <section className="workspace-card" key={repo.id}><h2>{repo.full_name}</h2><p>Claim status: <strong>{repo.status}</strong></p>{repo.status === 'approved' && <><div className="stats-mini">{Object.entries(stats[repo.id] || {}).map(([k, v]) => <span key={k}>{k.replaceAll('_', ' ')}: <b>{v}</b></span>)}</div>{repo.issues.map(issue => <GuideEditor key={issue.id} issue={issue} onSave={edit}/>)}</>}</section>) : <p>Claim a repository from its detail page. Claims are reviewed before maintainer tools unlock.</p>}</main>;
}
function GuideEditor({ issue, onSave }) { const [guide, setGuide] = useState(issue.ai_learning_guide || ''); return <div className="guide-editor"><strong>#{issue.github_issue_number} {issue.title}</strong><textarea value={guide} onChange={e => setGuide(e.target.value)} placeholder="AI guide"/><button className="btn btn-sm" onClick={() => onSave(issue, guide)}>Save guide</button></div>; }
