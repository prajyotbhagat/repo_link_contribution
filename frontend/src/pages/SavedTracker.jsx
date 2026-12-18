import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { fetchSavedIssues, updateSavedIssue } from '../api';
import { useAuth } from '../contexts/auth';
import { useApp } from '../contexts/app';
import AppShell from '../components/ui/AppShell';
import RepoCard from '../components/ui/RepoCard';
import { Button, EmptyState, ErrorState } from '../components/ui/Primitives';
import { IconFolder, IconPlus } from '../components/ui/Icons';
import { emitRadarEvent, RADAR_EVENTS } from '../utils/radarEvents';

export default function SavedTracker({ initial = 'saved' }) {
  const { user } = useAuth();
  const {
    repos,
    starredRepos,
    collections,
    createCollection,
    setAuthModalOpen,
    addToast,
  } = useApp();

  const [section, setSection] = useState(initial === 'in_progress' ? 'issues' : 'repos');
  const [items, setItems] = useState([]);
  const [tab, setTab] = useState(initial);
  const [error, setError] = useState('');
  const [newCollection, setNewCollection] = useState('');

  const load = () => {
    if (!user) return;
    fetchSavedIssues()
      .then((r) => {
        setError('');
        setItems(r.results || []);
      })
      .catch((e) => setError(e.message));
  };

  useEffect(() => {
    if (!user) return undefined;
    let active = true;
    fetchSavedIssues()
      .then((r) => {
        if (!active) return;
        setError('');
        setItems(r.results || []);
      })
      .catch((e) => {
        if (active) setError(e.message);
      });
    return () => { active = false; };
  }, [user]);

  const move = async (item, status) => {
    try {
      await updateSavedIssue(item.id, { status });
      if (status === 'in_progress') {
        emitRadarEvent(RADAR_EVENTS.CONTRIBUTION_START, { targetId: String(item.issue?.id || item.id) });
      } else if (status === 'merged') {
        emitRadarEvent(RADAR_EVENTS.CONTRIBUTION_COMPLETE, { targetId: String(item.issue?.id || item.id) });
      }
      addToast(`Issue moved to ${status.replace('_', ' ')}.`, 'success');
      load();
    } catch (e) {
      addToast(e.message, 'error');
    }
  };

  const groups = ['saved', 'in_progress', 'merged'];

  const handleCreateCollection = (e) => {
    e.preventDefault();
    if (!newCollection.trim()) return;
    createCollection(newCollection);
    setNewCollection('');
  };

  return (
    <AppShell
      title={initial === 'saved' ? 'Saved Repositories & Issues' : 'Contribution Tracker'}
      subtitle="Manage watched repositories, custom collections, and issues you plan to solve."
      actions={
        <Link to="/workspace" className="rr-btn rr-btn-outline rr-btn-md">
          Full contribution workspace
        </Link>
      }
    >
      <div className="rr-tabs-bar" role="tablist">
        <button
          type="button"
          role="tab"
          aria-selected={section === 'repos'}
          className={`rr-tab-btn ${section === 'repos' ? 'is-active' : ''}`}
          onClick={() => setSection('repos')}
        >
          Watched &amp; Collections ({starredRepos.length})
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={section === 'issues'}
          className={`rr-tab-btn ${section === 'issues' ? 'is-active' : ''}`}
          onClick={() => setSection('issues')}
        >
          Saved Issues &amp; Progress ({items.length})
        </button>
      </div>

      {section === 'repos' ? (
        <div className="rr-saved-sections">
          <section className="rr-section">
            <div className="rr-section-head">
              <div>
                <h2>Starred for Issue Email Alerts</h2>
                <p className="rr-muted-copy">Synced with your RepoRadar account watchlist.</p>
              </div>
            </div>

            {!user ? (
              <EmptyState
                title="Sign in to view starred repositories"
                description="Starred repositories send email alerts when new issues open."
                action={<Button onClick={() => setAuthModalOpen(true)}>Sign in</Button>}
              />
            ) : starredRepos.length === 0 ? (
              <EmptyState
                title="No starred repositories yet"
                description="Click the star icon on any repository card to watch it."
                action={<Link to="/discover" className="rr-btn rr-btn-outline rr-btn-md">Discover repositories</Link>}
              />
            ) : (
              <div className="rr-grid">
                {starredRepos.map((repo) => (
                  <RepoCard key={repo.id} repo={repo} />
                ))}
              </div>
            )}
          </section>

          <section className="rr-section">
            <div className="rr-section-head">
              <div>
                <h2>Local Collections</h2>
                <p className="rr-muted-copy">Organize repositories locally in this browser.</p>
              </div>
              <form onSubmit={handleCreateCollection} className="rr-inline-form">
                <input
                  value={newCollection}
                  onChange={(e) => setNewCollection(e.target.value)}
                  placeholder="New collection name…"
                  aria-label="New collection name"
                />
                <Button type="submit" size="sm" variant="outline">
                  <IconPlus size={14} /> Add
                </Button>
              </form>
            </div>

            <div className="rr-collections-list">
              {Object.entries(collections).map(([name, ids]) => {
                const colRepos = repos.filter((r) => ids.includes(r.id));
                return (
                  <div key={name} className="rr-panel">
                    <div className="rr-panel-head">
                      <h3><IconFolder size={15} /> {name}</h3>
                      <span className="rr-mono rr-muted-copy">{colRepos.length} repos</span>
                    </div>
                    {colRepos.length === 0 ? (
                      <p className="rr-muted-copy">Use Quick Preview or a repository detail page to add repositories to "{name}".</p>
                    ) : (
                      <div className="rr-grid">
                        {colRepos.map((r) => <RepoCard key={r.id} repo={r} compact />)}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </section>
        </div>
      ) : (
        <section className="rr-section">
          <div className="rr-tabs-bar">
            {groups.map((status) => (
              <button
                key={status}
                type="button"
                className={`rr-tab-btn ${tab === status ? 'is-active' : ''}`}
                onClick={() => setTab(status)}
              >
                {status.replace('_', ' ')} ({items.filter((x) => x.status === status).length})
              </button>
            ))}
          </div>

          {error && <ErrorState message={error} onRetry={load} />}

          {!user ? (
            <EmptyState
              title="Sign in to track saved issues"
              action={<Button onClick={() => setAuthModalOpen(true)}>Sign in</Button>}
            />
          ) : !items.some((x) => x.status === tab) ? (
            <EmptyState
              title={`No ${tab.replace('_', ' ')} issues yet`}
              description="Save issues from Recommendations or any Repository Detail page."
              action={<Link to="/recommendations" className="rr-btn rr-btn-outline rr-btn-md">Browse recommendations</Link>}
            />
          ) : (
            <div className="rr-tracker-list">
              {items
                .filter((x) => x.status === tab)
                .map((item) => (
                  <article key={item.id} className="rr-tracker-item">
                    <div>
                      <p className="rr-mono rr-muted-copy">{item.issue.repository_name}</p>
                      <h3>
                        <a href={item.issue.issue_url} target="_blank" rel="noopener noreferrer">
                          #{item.issue.github_issue_number} {item.issue.title}
                        </a>
                      </h3>
                      <p className="rr-mono rr-muted-copy">
                        Difficulty {item.issue.difficulty}/5 · ~{item.issue.est_hours}h
                      </p>
                    </div>
                    <select
                      className="rr-native-select"
                      aria-label={`Change status for ${item.issue.title}`}
                      value={item.status}
                      onChange={(e) => move(item, e.target.value)}
                    >
                      {groups.map((status) => (
                        <option key={status} value={status}>
                          {status.replace('_', ' ')}
                        </option>
                      ))}
                    </select>
                  </article>
                ))}
            </div>
          )}
        </section>
      )}
    </AppShell>
  );
}
