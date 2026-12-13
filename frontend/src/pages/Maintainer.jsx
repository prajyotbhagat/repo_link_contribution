import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { fetchMaintainerRepos, fetchMaintainerStats, updateGuide } from '../api';
import { useAuth } from '../contexts/auth';
import { useApp } from '../contexts/app';
import AppShell from '../components/ui/AppShell';
import { Button, EmptyState, ErrorState } from '../components/ui/Primitives';

export default function Maintainer() {
  const { user } = useAuth();
  const { setAuthModalOpen, addToast } = useApp();

  const [repos, setRepos] = useState([]);
  const [stats, setStats] = useState({});
  const [error, setError] = useState('');

  const load = () => {
    if (!user) return;
    fetchMaintainerRepos()
      .then((r) => {
        const list = r.repositories || [];
        setError('');
        setRepos(list);
        list
          .filter((x) => x.status === 'approved')
          .forEach((x) => {
            fetchMaintainerStats(x.id).then((s) =>
              setStats((old) => ({ ...old, [x.id]: s }))
            );
          });
      })
      .catch((e) => setError(e.message));
  };

  useEffect(() => {
    if (!user) return undefined;
    let active = true;
    fetchMaintainerRepos()
      .then((r) => {
        if (!active) return;
        const list = r.repositories || [];
        setError('');
        setRepos(list);
        list
          .filter((x) => x.status === 'approved')
          .forEach((x) => {
            fetchMaintainerStats(x.id).then((s) => {
              if (active) setStats((old) => ({ ...old, [x.id]: s }));
            });
          });
      })
      .catch((e) => {
        if (active) setError(e.message);
      });
    return () => { active = false; };
  }, [user]);

  const edit = async (issue, guide) => {
    try {
      await updateGuide(issue.id, guide);
      addToast('Learning guide updated.', 'success');
      load();
    } catch (e) {
      addToast(e.message, 'error');
    }
  };

  return (
    <AppShell
      title="Maintainer Portal"
      subtitle="Review contributor engagement metrics and customize AI learning guides on claimed repositories."
    >
      {!user ? (
        <EmptyState
          title="Sign in to access maintainer tools"
          description="Claim a repository from its detail page after signing in."
          action={<Button onClick={() => setAuthModalOpen(true)}>Sign in</Button>}
        />
      ) : (
        <div className="rr-workspace-stack">
          {error && <ErrorState message={error} onRetry={load} />}
          {repos.length ? (
            repos.map((repo) => (
              <section className="rr-panel" key={repo.id}>
                <div className="rr-panel-head">
                  <h2>{repo.full_name}</h2>
                  <span className="rr-mode-pill">Claim: {repo.status}</span>
                </div>
                {repo.status === 'approved' && (
                  <>
                    <div className="rr-detail-stats-grid" style={{ marginTop: '0.75rem' }}>
                      {Object.entries(stats[repo.id] || {}).map(([k, v]) => (
                        <div key={k} className="rr-stat-box">
                          <span>{k.replaceAll('_', ' ')}</span>
                          <strong className="rr-mono">{v}</strong>
                        </div>
                      ))}
                    </div>
                    <div className="rr-guide-editors">
                      {(repo.issues || []).map((issue) => (
                        <GuideEditor key={issue.id} issue={issue} onSave={edit} />
                      ))}
                    </div>
                  </>
                )}
              </section>
            ))
          ) : (
            <EmptyState
              title="No claimed repositories yet"
              description="Open any repository detail page and select Claim maintainer access. Approved claims unlock analytics and guide editing."
              action={<Link to="/discover" className="rr-btn rr-btn-outline rr-btn-md">Browse repositories</Link>}
            />
          )}
        </div>
      )}
    </AppShell>
  );
}

function GuideEditor({ issue, onSave }) {
  const [guide, setGuide] = useState(issue.ai_learning_guide || '');
  return (
    <div className="rr-guide-editor">
      <strong className="rr-mono">#{issue.github_issue_number} {issue.title}</strong>
      <textarea
        rows={4}
        value={guide}
        onChange={(e) => setGuide(e.target.value)}
        placeholder="Markdown learning guide for contributors…"
      />
      <div>
        <Button size="sm" onClick={() => onSave(issue, guide)}>Save guide</Button>
      </div>
    </div>
  );
}
