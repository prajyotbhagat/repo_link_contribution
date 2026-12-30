import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { deleteSavedIssue, fetchSavedIssues, updateSavedIssue } from '../api';
import { useAuth } from '../contexts/auth';
import { useApp } from '../contexts/app';
import AppShell from '../components/ui/AppShell';
import RepoCard from '../components/ui/RepoCard';
import {
  Button,
  EmptyState,
  ErrorState,
  LanguageBadge,
  SkeletonCard,
} from '../components/ui/Primitives';
import {
  IconCheckCircle,
  IconClock,
  IconCompass,
  IconExternal,
  IconFolder,
  IconFork,
  IconGitCommit,
  IconGitPullRequest,
  IconIssue,
  IconMessage,
  IconPlus,
  IconStar,
  IconTrash,
} from '../components/ui/Icons';
import { formatCompactNumber, formatRelativeDate } from '../utils/repos';
import { emitRadarEvent, RADAR_EVENTS } from '../utils/radarEvents';

const PRIMARY_STATUS_TABS = [
  { key: 'saved', label: 'Saved' },
  { key: 'in_progress', label: 'In Progress' },
  { key: 'under_review', label: 'Under Review' },
  { key: 'merged', label: 'Merged' },
];

const ALL_STATUS_OPTIONS = [
  { value: 'saved', label: 'Saved' },
  { value: 'in_progress', label: 'In Progress' },
  { value: 'under_review', label: 'Under Review' },
  { value: 'changes_requested', label: 'Changes Requested' },
  { value: 'approved', label: 'Approved' },
  { value: 'merged', label: 'Merged' },
  { value: 'closed', label: 'Closed' },
];

const STATUS_LABEL_MAP = Object.fromEntries(ALL_STATUS_OPTIONS.map((o) => [o.value, o.label]));

const ACTIVE_STATUSES = new Set(['in_progress', 'under_review', 'changes_requested', 'approved']);

function matchesTab(status, activeTab) {
  if (activeTab === 'saved') return status === 'saved';
  if (activeTab === 'in_progress') return status === 'in_progress' || status === 'changes_requested';
  if (activeTab === 'under_review') return status === 'under_review' || status === 'approved';
  if (activeTab === 'merged') return status === 'merged' || status === 'closed';
  return status === activeTab;
}

function formatAge(daysAgo, createdAt) {
  if (typeof daysAgo === 'number') {
    if (daysAgo <= 0) return 'Today';
    if (daysAgo === 1) return '1d ago';
    if (daysAgo < 30) return `${daysAgo}d ago`;
    const months = Math.floor(daysAgo / 30);
    return `${months}mo ago`;
  }
  return createdAt ? formatRelativeDate(createdAt) : 'Recent';
}

function getLabelText(lbl) {
  if (!lbl) return '';
  return typeof lbl === 'string' ? lbl : lbl.name || '';
}

function TrackerRepoCard({ repo, userContribCount, onUntrack }) {
  const topics = (repo.topics || []).slice(0, 3);
  const openIssuesCount = typeof repo.open_issues === 'number' ? repo.open_issues : 0;

  return (
    <article className="rr-tr-repo-card">
      <div className="rr-tr-repo-top">
        <div className="rr-tr-repo-id">
          <div className="rr-repo-monogram" aria-hidden="true">
            {(repo.name || '?')[0].toUpperCase()}
          </div>
          <div className="rr-tr-repo-titles">
            <span className="rr-tr-repo-owner rr-mono">{repo.owner}</span>
            <Link to={`/repo/${repo.id}`} className="rr-tr-repo-name" title={repo.full_name}>
              {repo.name}
            </Link>
          </div>
        </div>
        <span className="rr-tr-contrib-chip" title="Your verified GitHub contributions in this repository">
          <IconGitCommit size={12} /> {userContribCount} {userContribCount === 1 ? 'contrib' : 'contribs'}
        </span>
      </div>

      <p className="rr-tr-repo-desc">
        {repo.description || 'No repository description available.'}
      </p>

      <div className="rr-tr-repo-meta">
        {repo.language && <LanguageBadge language={repo.language} />}
        <span className="rr-mono-stat" title="Stars">
          <IconStar size={13} /> {formatCompactNumber(repo.stars)}
        </span>
        <span className="rr-mono-stat" title="Forks">
          <IconFork size={13} /> {formatCompactNumber(repo.forks)}
        </span>
        <span className="rr-mono-stat" title="Open issues">
          <IconIssue size={13} /> {formatCompactNumber(openIssuesCount)}
        </span>
        {repo.last_commit && (
          <span className="rr-mono-stat" title={`Latest activity: ${new Date(repo.last_commit).toLocaleString()}`}>
            <IconClock size={12} /> {formatRelativeDate(repo.last_commit)}
          </span>
        )}
      </div>

      {topics.length > 0 && (
        <div className="rr-tr-label-row">
          {topics.map((t) => (
            <span key={t} className="rr-tr-topic-tag">#{t}</span>
          ))}
        </div>
      )}

      <div className="rr-tr-repo-actions">
        <div className="rr-tr-action-group">
          <Link to={`/repo/${repo.id}`} className="rr-btn rr-btn-primary rr-btn-sm">
            Open Repository
          </Link>
          <Link to={`/repo/${repo.id}`} className="rr-btn rr-btn-outline rr-btn-sm">
            Explore Issues
          </Link>
          <Link to="/reputation" className="rr-btn rr-btn-ghost rr-btn-sm">
            My Contributions
          </Link>
        </div>
        <button
          type="button"
          className="rr-tr-untrack-btn"
          onClick={() => onUntrack(repo)}
          title={`Untrack ${repo.full_name}`}
          aria-label={`Untrack ${repo.full_name}`}
        >
          <IconTrash size={14} /> Untrack
        </button>
      </div>
    </article>
  );
}

function TrackerIssueCard({ item, onStatusChange, onRemove, busy }) {
  const issue = item.issue || {};
  const labels = (issue.labels || []).map(getLabelText).filter(Boolean).slice(0, 4);
  const repoFullName = issue.repository_name || 'Unknown repository';
  const difficultyLabel = issue.difficulty_label || '';
  const commentCount = Number(issue.comment_count || 0);
  const preview = issue.description_preview || issue.ai_summary || '';
  const repoId = issue.repository_id;

  return (
    <article className="rr-tr-issue-card">
      {/* Top Section */}
      <div className="rr-tr-issue-top">
        <div className="rr-tr-issue-heading">
          <div className="rr-tr-issue-meta-line">
            <span className="rr-tr-issue-repo rr-mono">{repoFullName}</span>
            <span className="rr-tr-issue-num rr-mono">#{issue.github_issue_number}</span>
            <span className={`rr-tr-gh-state is-${issue.state || 'open'}`}>
              {issue.state || 'open'}
            </span>
          </div>
          <h3 className="rr-tr-issue-title">
            <a href={issue.issue_url} target="_blank" rel="noopener noreferrer">
              {issue.title}
            </a>
          </h3>
        </div>

        <span className={`rr-tr-status-badge st-${item.status}`}>
          <i aria-hidden="true" />
          {STATUS_LABEL_MAP[item.status] || item.status.replaceAll('_', ' ')}
        </span>
      </div>

      {/* Middle Section */}
      {preview && <p className="rr-tr-issue-desc">{preview}</p>}

      <div className="rr-tr-issue-details">
        {issue.repository_language && <LanguageBadge language={issue.repository_language} />}
        {difficultyLabel && (
          <span className={`rr-tr-diff-chip lv-${String(difficultyLabel).toLowerCase()}`}>
            {difficultyLabel}
            {issue.est_hours ? ` · ~${issue.est_hours}h` : ''}
          </span>
        )}
        <span className="rr-mono-stat" title="Comments">
          <IconMessage size={12} /> {commentCount}
        </span>
        <span className="rr-mono-stat" title="Created">
          <IconClock size={12} /> {formatAge(issue.days_ago, issue.created_at)}
        </span>
        {labels.map((lbl) => (
          <span key={lbl} className="rr-tr-label-chip">{lbl}</span>
        ))}
      </div>

      {/* Bottom Section */}
      <div className="rr-tr-issue-foot">
        <div className="rr-tr-action-group">
          <a
            href={issue.issue_url}
            target="_blank"
            rel="noopener noreferrer"
            className="rr-btn rr-btn-outline rr-btn-sm"
          >
            View on GitHub <IconExternal size={12} />
          </a>
          {repoId && (
            <Link to={`/repo/${repoId}`} className="rr-btn rr-btn-ghost rr-btn-sm">
              Explore Issue
            </Link>
          )}
        </div>

        <div className="rr-tr-foot-controls">
          <label className="rr-sr-only" htmlFor={`status-${item.id}`}>
            Change status for {issue.title}
          </label>
          <select
            id={`status-${item.id}`}
            className="rr-tr-select"
            value={item.status}
            disabled={busy}
            onChange={(e) => onStatusChange(item, e.target.value)}
            aria-label={`Change status for ${issue.title}`}
          >
            {ALL_STATUS_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
          <button
            type="button"
            className="rr-icon-btn rr-tr-remove-btn"
            disabled={busy}
            onClick={() => onRemove(item)}
            title="Remove saved issue"
            aria-label={`Remove ${issue.title}`}
          >
            <IconTrash size={14} />
          </button>
        </div>
      </div>
    </article>
  );
}

export default function SavedTracker({ initial = 'saved' }) {
  const { user } = useAuth();
  const {
    repos,
    starredRepos,
    toggleStarRepo,
    collections,
    createCollection,
    setAuthModalOpen,
    addToast,
    syncVersion,
  } = useApp();

  const [section, setSection] = useState(initial === 'in_progress' ? 'issues' : 'repos');
  const [items, setItems] = useState([]);
  const [contribByRepo, setContribByRepo] = useState({});
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [tab, setTab] = useState(initial === 'in_progress' ? 'in_progress' : 'saved');
  const [busyId, setBusyId] = useState(null);
  const [newCollection, setNewCollection] = useState('');

  const loadTracker = useCallback(() => {
    if (!user) return undefined;
    let active = true;
    fetchSavedIssues()
      .then((res) => {
        if (!active) return;
        setError('');
        setItems(res.results || []);
        setContribByRepo(res.user_contributions_by_repo || {});
        setLoading(false);
      })
      .catch((err) => {
        if (!active) return;
        setError(err.message || 'Could not load tracked issues.');
        setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [user]);

  useEffect(() => {
    if (!user) return undefined;
    const cancel = loadTracker();
    return cancel;
  }, [user, loadTracker, syncVersion]);

  const handleStatusChange = async (item, status) => {
    setBusyId(item.id);
    try {
      await updateSavedIssue(item.id, { status });
      setItems((prev) => prev.map((x) => (x.id === item.id ? { ...x, status } : x)));
      if (status === 'in_progress') {
        emitRadarEvent(RADAR_EVENTS.CONTRIBUTION_START, { targetId: String(item.issue?.id || item.id) });
      } else if (status === 'merged') {
        emitRadarEvent(RADAR_EVENTS.CONTRIBUTION_COMPLETE, { targetId: String(item.issue?.id || item.id) });
      }
      addToast(`Issue moved to ${STATUS_LABEL_MAP[status] || status.replaceAll('_', ' ')}.`, 'success');
    } catch (err) {
      addToast(err.message || 'Could not update issue status.', 'error');
    } finally {
      setBusyId(null);
    }
  };

  const handleRemoveIssue = async (item) => {
    setBusyId(item.id);
    try {
      await deleteSavedIssue(item.id);
      setItems((prev) => prev.filter((x) => x.id !== item.id));
      addToast('Removed issue from your tracker.', 'info');
    } catch (err) {
      addToast(err.message || 'Could not remove issue.', 'error');
    } finally {
      setBusyId(null);
    }
  };

  const handleUntrackRepo = async (repo) => {
    await toggleStarRepo(repo);
  };

  const handleCreateCollection = (e) => {
    e.preventDefault();
    if (!newCollection.trim()) return;
    createCollection(newCollection);
    setNewCollection('');
  };

  const counts = useMemo(() => {
    const savedCount = items.filter((x) => x.status === 'saved').length;
    const activeCount = items.filter((x) => ACTIVE_STATUSES.has(x.status)).length;
    const mergedCount = items.filter((x) => x.status === 'merged').length;
    return {
      repos: starredRepos.length,
      saved: savedCount,
      active: activeCount,
      merged: mergedCount,
      totalIssues: items.length,
      tabCounts: {
        saved: items.filter((x) => matchesTab(x.status, 'saved')).length,
        in_progress: items.filter((x) => matchesTab(x.status, 'in_progress')).length,
        under_review: items.filter((x) => matchesTab(x.status, 'under_review')).length,
        merged: items.filter((x) => matchesTab(x.status, 'merged')).length,
      },
    };
  }, [items, starredRepos.length]);

  const filteredIssues = useMemo(
    () => items.filter((x) => matchesTab(x.status, tab)),
    [items, tab]
  );

  const emptyCopy = {
    saved: {
      title: 'Save interesting issues to build your contribution roadmap.',
      description: 'Browse curated beginner-friendly issues and bookmark the ones you want to tackle.',
    },
    in_progress: {
      title: 'Your active contributions will appear here once you start working on an issue.',
      description: 'Move any saved issue to "In Progress" to track active work and sync automatically with GitHub.',
    },
    under_review: {
      title: 'No pull requests under review yet.',
      description: 'Issues with submitted or approved reviews will show up here.',
    },
    merged: {
      title: 'No merged contributions tracked yet.',
      description: 'Keep shipping—merged PRs and completed issues are automatically reflected here.',
    },
  }[tab];

  return (
    <AppShell
      title="Contribution Tracker"
      subtitle="Track repositories, discover opportunities, and manage your open-source journey."
      actions={
        <div className="rr-tr-header-actions">
          <Link to="/discover" className="rr-btn rr-btn-primary rr-btn-sm">
            <IconCompass size={14} /> Explore Repositories
          </Link>
        </div>
      }
    >
      <div className="rr-tr-page">
        {/* Compact Header KPI Strip */}
        <section className="rr-tr-kpis" aria-label="Contribution summary metrics">
          <div className="rr-tr-kpi">
            <span className="rr-tr-kpi-icon is-violet"><IconStar size={16} /></span>
            <div>
              <small>Tracked Repositories</small>
              <strong className="rr-mono">{counts.repos}</strong>
            </div>
          </div>
          <div className="rr-tr-kpi">
            <span className="rr-tr-kpi-icon is-cyan"><IconIssue size={16} /></span>
            <div>
              <small>Saved Issues</small>
              <strong className="rr-mono">{counts.saved}</strong>
            </div>
          </div>
          <div className="rr-tr-kpi">
            <span className="rr-tr-kpi-icon is-amber"><IconGitPullRequest size={16} /></span>
            <div>
              <small>Active Contributions</small>
              <strong className="rr-mono">{counts.active}</strong>
            </div>
          </div>
          <div className="rr-tr-kpi">
            <span className="rr-tr-kpi-icon is-green"><IconCheckCircle size={16} /></span>
            <div>
              <small>Merged Contributions</small>
              <strong className="rr-mono">{counts.merged}</strong>
            </div>
          </div>
        </section>

        {/* Primary Segmented Tab Bar */}
        <div className="rr-tr-tabs-wrap">
          <div className="rr-tr-segmented" role="tablist" aria-label="Tracker sections">
            <button
              type="button"
              role="tab"
              aria-selected={section === 'repos'}
              className={`rr-tr-seg-btn ${section === 'repos' ? 'is-active' : ''}`}
              onClick={() => setSection('repos')}
            >
              <span>Watched Repositories</span>
              <span className="rr-tr-count rr-mono">{counts.repos}</span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={section === 'issues'}
              className={`rr-tr-seg-btn ${section === 'issues' ? 'is-active' : ''}`}
              onClick={() => setSection('issues')}
            >
              <span>Saved Issues &amp; Progress</span>
              <span className="rr-tr-count rr-mono">{counts.totalIssues}</span>
            </button>
          </div>
        </div>

        {section === 'repos' ? (
          <div className="rr-tr-content-stack">
            {!user ? (
              <EmptyState
                icon={<IconStar size={28} />}
                title="Your open-source journey starts here."
                description="Sign in to track repositories, watch for new issues, and follow your contribution impact."
                action={<Button onClick={() => setAuthModalOpen(true)}>Sign in</Button>}
              />
            ) : starredRepos.length === 0 ? (
              <EmptyState
                icon={<IconCompass size={28} />}
                title="Your open-source journey starts here."
                description="Star repositories while exploring to track activity, open issues, and your contributions."
                action={
                  <Link to="/discover" className="rr-btn rr-btn-primary rr-btn-sm">
                    <IconCompass size={14} /> Explore Repositories
                  </Link>
                }
              />
            ) : (
              <div className="rr-tr-repo-grid">
                {starredRepos.map((repo) => (
                  <TrackerRepoCard
                    key={repo.id}
                    repo={repo}
                    userContribCount={contribByRepo[(repo.full_name || '').toLowerCase()] || 0}
                    onUntrack={handleUntrackRepo}
                  />
                ))}
              </div>
            )}

            {/* Local Collections */}
            <section className="rr-tr-collections">
              <div className="rr-section-head">
                <div>
                  <h2>Collections</h2>
                  <p className="rr-muted-copy">Organize bookmarked repositories locally in your browser.</p>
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
                    <div key={name} className="rr-panel rr-tr-collection-panel">
                      <div className="rr-panel-head">
                        <h3><IconFolder size={15} /> {name}</h3>
                        <span className="rr-mono rr-muted-copy">{colRepos.length} repos</span>
                      </div>
                      {colRepos.length === 0 ? (
                        <p className="rr-muted-copy">Use Quick Preview or a repository page to add repositories to &ldquo;{name}&rdquo;.</p>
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
          <section className="rr-tr-content-stack">
            {/* Secondary Segmented Status Tabs */}
            <div className="rr-tr-subtabs-wrap">
              <div className="rr-tr-subtabs" role="tablist" aria-label="Issue status filter">
                {PRIMARY_STATUS_TABS.map((t) => (
                  <button
                    key={t.key}
                    type="button"
                    role="tab"
                    aria-selected={tab === t.key}
                    className={`rr-tr-subtab ${tab === t.key ? 'is-active' : ''}`}
                    onClick={() => setTab(t.key)}
                  >
                    <span>{t.label}</span>
                    <span className="rr-tr-count rr-mono">{counts.tabCounts[t.key] ?? 0}</span>
                  </button>
                ))}
              </div>
            </div>

            {error && <ErrorState message={error} onRetry={() => { setLoading(true); loadTracker(); }} />}

            {!user ? (
              <EmptyState
                icon={<IconIssue size={28} />}
                title="Save interesting issues to build your contribution roadmap."
                description="Sign in to save issues, track pull request status, and sync progress with GitHub."
                action={<Button onClick={() => setAuthModalOpen(true)}>Sign in</Button>}
              />
            ) : loading ? (
              <div className="rr-tr-issue-grid">
                <SkeletonCard />
                <SkeletonCard />
                <SkeletonCard />
              </div>
            ) : filteredIssues.length === 0 ? (
              <EmptyState
                icon={<IconGitPullRequest size={26} />}
                title={emptyCopy.title}
                description={emptyCopy.description}
                action={
                  <Link to="/discover" className="rr-btn rr-btn-primary rr-btn-sm">
                    <IconCompass size={14} /> Explore Repositories
                  </Link>
                }
              />
            ) : (
              <div className="rr-tr-issue-grid">
                {filteredIssues.map((item) => (
                  <TrackerIssueCard
                    key={item.id}
                    item={item}
                    busy={busyId === item.id}
                    onStatusChange={handleStatusChange}
                    onRemove={handleRemoveIssue}
                  />
                ))}
              </div>
            )}
          </section>
        )}
      </div>
    </AppShell>
  );
}
