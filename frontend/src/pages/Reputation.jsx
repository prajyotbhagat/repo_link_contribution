import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { connectGitHub, fetchDeveloper, fetchDeveloperContributions, fetchGitHubProfile, fetchLeaderboard, syncGitHub } from '../api';
import { useAuth } from '../contexts/auth';
import { useApp } from '../contexts/app';
import AppShell from '../components/ui/AppShell';
import { Button, EmptyState, ErrorState, SkeletonCard } from '../components/ui/Primitives';

const Stat = ({ label, value }) => <div className="rr-rep-stat"><small>{label}</small><strong>{value ?? '—'}</strong></div>;

function ProfileContent({ data, mine = false }) {
  const { addToast } = useApp();
  const [contribs, setContribs] = useState([]);
  const [busy, setBusy] = useState(false);
  const d = data.developer; const r = data.reputation;
  useEffect(() => { fetchDeveloperContributions(d.username).then(x => setContribs(x.results || [])).catch(() => {}); }, [d.username]);
  const sync = async () => { setBusy(true); try { await syncGitHub(); addToast('GitHub sync queued.', 'success'); } catch (e) { addToast(e.message, 'error'); } finally { setBusy(false); } };
  return <>
    <section className="rr-rep-hero">
      <img className="rr-rep-avatar" src={d.avatar_url || '/favicon.svg'} alt="" />
      <div><p className="rr-eyebrow">Developer reputation</p><h1>{d.display_name || d.username}</h1><p className="rr-muted">@{d.username} · Level {r.level} {r.level_title}</p>{d.bio && <p>{d.bio}</p>}</div>
      {mine && <div className="rr-rep-actions"><Button onClick={sync} disabled={busy}>{busy ? 'Syncing…' : 'Sync GitHub'}</Button></div>}
    </section>
    <section className="rr-rep-stats"><Stat label="Reputation XP" value={r.total_xp}/><Stat label="Global rank" value={data.ranks.global_rank && `#${data.ranks.global_rank}`}/><Stat label="This month" value={r.monthly_xp}/><Stat label="90 days" value={r.rolling_90d_xp}/><Stat label="Verified work" value={r.verified_contributions_count}/></section>
    <section className="rr-rep-grid"><article className="rr-rep-panel"><h2>Contribution activity</h2>{contribs.length ? <div className="rr-rep-list">{contribs.map(c => <a key={c.id} href={c.github_url || '#'} target="_blank" rel="noreferrer"><span><b>{c.title}</b><small>{c.repository_full_name} · {c.contribution_type.replaceAll('_', ' ')}</small></span><em className={c.verification_status}>{c.verification_status}</em><strong>+{c.points_earned} XP</strong></a>)}</div> : <EmptyState title="No tracked contributions yet" description="Verified GitHub activity will appear here."/>}</article>
    <article className="rr-rep-panel"><h2>Expertise</h2><div className="rr-chip-row">{Object.entries(r.language_xp || {}).map(([k,v]) => <span className="rr-quick-chip" key={k}>{k} · {v} XP</span>) || 'No languages yet'}</div><h2>Badges</h2><div className="rr-chip-row">{(data.badges || []).map(b => <span className="rr-quick-chip" key={b.slug}>{b.name}</span>)}</div></article></section>
  </>;
}

export function ReputationDashboard() {
  const { user } = useAuth(); const [data, setData] = useState(null); const [connected, setConnected] = useState(false); const [err, setErr] = useState(''); const { addToast } = useApp();
  useEffect(() => { if (user) fetchGitHubProfile().then(x => { setConnected(x.connected); if (x.connected) setData(x); }).catch(e => setErr(e.message)); }, [user]);
  useEffect(() => { const q = new URLSearchParams(window.location.search); const code = q.get('code'); const state = q.get('state'); if (!user || !code || !state) return; connectGitHub({ code, state }).then(x => { setData(x); setConnected(true); window.history.replaceState({}, '', window.location.pathname + window.location.hash); addToast('GitHub connected. Historical sync queued.', 'success'); }).catch(e => setErr(e.message)); }, [user, addToast]);
  const start = async () => { try { const r = await connectGitHub(); window.location.assign(r.authorize_url); } catch (e) { addToast(e.message, 'error'); } };
  return <AppShell title="Developer reputation" subtitle="Verified open-source impact, earned automatically.">{!user ? <EmptyState title="Connect your developer identity" description="Sign in, then connect GitHub to start building verified reputation."/> : err ? <ErrorState message={err}/> : connected && !data ? <SkeletonCard/> : data ? <ProfileContent data={data} mine/> : <EmptyState title="Connect GitHub to start earning XP" description="RepoRadar uses your immutable GitHub identity and public contribution data."/>}<div className="rr-rep-connect">{user && !connected && <Button onClick={start}>Connect GitHub</Button>}</div></AppShell>;
}

export function PublicDeveloperProfile() { const { username } = useParams(); const [data, setData] = useState(null); const [err, setErr] = useState(''); useEffect(() => { fetchDeveloper(username).then(setData).catch(e => setErr(e.message)); }, [username]); return <AppShell>{err ? <ErrorState message={err}/> : !data ? <SkeletonCard/> : <ProfileContent data={data}/>}</AppShell>; }

export function Leaderboard() { const [scope, setScope] = useState('global'); const [data, setData] = useState(null); const [search, setSearch] = useState(''); const [page, setPage] = useState(1); useEffect(() => { setData(null); fetchLeaderboard({scope, search, page}).then(setData).catch(() => setData({results:[]})); }, [scope, search, page]); return <AppShell title="Developer leaderboard" subtitle="Verified contribution rankings across open source."><section className="rr-rep-toolbar">{[['global','Global'],['monthly','Monthly'],['90d','90 days']].map(([v,l]) => <button className={scope===v?'is-active':''} onClick={() => {setScope(v);setPage(1)}} key={v}>{l}</button>)}<input value={search} onChange={e=>{setSearch(e.target.value);setPage(1)}} placeholder="Search developers"/></section>{!data ? <SkeletonCard/> : <section className="rr-rep-panel rr-leaderboard">{data.results.length ? data.results.map(row => <Link key={row.github_user_id} to={`/developers/${row.username}`}><b>#{row.rank}</b><img src={row.avatar_url || '/favicon.svg'} alt=""/><span><strong>{row.username}</strong><small>Level {row.level} · {row.verified_contributions_count} verified</small></span><em>{row.primary_technologies.join(' · ')}</em><strong>{row.reputation_xp} XP</strong></Link>) : <EmptyState title="No ranking data yet" description="Rankings appear as verified contributions are processed."/>}</section>}{data?.total_pages > 1 && <div className="rr-rep-pagination"><Button disabled={page===1} onClick={()=>setPage(page-1)}>Previous</Button><span>{page} / {data.total_pages}</span><Button disabled={page===data.total_pages} onClick={()=>setPage(page+1)}>Next</Button></div>}</AppShell>; }
