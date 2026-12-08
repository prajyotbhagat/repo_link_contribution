import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { fetchProfile, updateProfile, fetchIssueMatches, fetchContributions, trackContribution, updateContribution } from '../api';

export default function Workspace() {
  const [profile, setProfile] = useState({ skills: [], bio: '' });
  const [skills, setSkills] = useState(''); const [matches, setMatches] = useState([]); const [contributions, setContributions] = useState([]); const [message, setMessage] = useState('');
  const load = () => Promise.all([fetchProfile(), fetchIssueMatches(), fetchContributions()]).then(([p, m, c]) => { setProfile(p); setSkills((p.skills || []).join(', ')); setMatches(m.matches || []); setContributions(c.contributions || []); }).catch(e => setMessage(e.message));
  useEffect(load, []);
  const save = async () => { const p = await updateProfile({ skills: skills.split(',').map(x => x.trim()).filter(Boolean), bio: profile.bio }); setProfile(p); setMessage('Skills saved. Matches updated when issue embeddings are available.'); load(); };
  const add = async (issue) => { await trackContribution({ issue_id: issue.id, status: 'planned' }); load(); };
  const setStatus = async (id, status) => { await updateContribution(id, { status }); load(); };
  return <main className="workspace page"><Link className="legal-back" to="/">← Explore repositories</Link><h1>My contribution workspace</h1>{message && <p className="workspace-message">{message}</p>}
    <section className="workspace-card"><h2>Your skills</h2><p>Use comma-separated skills to find issues that fit your experience.</p><input value={skills} onChange={e => setSkills(e.target.value)} placeholder="Python, React, testing"/><textarea value={profile.bio} onChange={e => setProfile({ ...profile, bio: e.target.value })} placeholder="What do you want to learn?"/><button className="btn" onClick={save}>Save profile</button></section>
    <section className="workspace-card"><h2>Recommended issues</h2>{matches.length ? matches.map(issue => <div className="workspace-row" key={issue.id}><div><strong>{issue.repository_name} · #{issue.github_issue_number} {issue.title}</strong><span>{issue.difficulty_label} · {issue.match_score}% match</span></div><button className="btn btn-sm" onClick={() => add(issue)}>Track</button></div>) : <p>Add skills to see matching open issues.</p>}</section>
    <section className="workspace-card"><h2>My contributions</h2>{contributions.length ? contributions.map(c => <div className="workspace-row" key={c.id}><div><strong>{c.issue.title}</strong><span>{c.issue.repository_name} · {c.status.replace('_', ' ')}</span></div><select value={c.status} onChange={e => setStatus(c.id, e.target.value)}>{['planned', 'in_progress', 'submitted', 'merged', 'abandoned'].map(s => <option key={s}>{s}</option>)}</select></div>) : <p>Track an issue to build your contribution history.</p>}</section>
  </main>;
}
