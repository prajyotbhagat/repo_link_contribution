import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  completeLearningMilestone,
  fetchLearningMilestones,
  retryGitHubSync,
  syncGitHub,
} from '../api';
import { useAuth } from '../contexts/auth';
import { useApp } from '../contexts/app';
import AppShell from '../components/ui/AppShell';
import { Button, EmptyState, ErrorState, SkeletonCard } from '../components/ui/Primitives';
import {
  IconCheck,
  IconExternal,
  IconFlame,
  IconGitHub,
  IconRefresh,
  IconSparkles,
  IconUser,
} from '../components/ui/Icons';

function formatTimestamp(iso) {
  if (!iso) return '—';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return '—';
  return dt.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
}

export default function LearnGuide() {
  const { user } = useAuth();
  const { addToast, setAuthModalOpen, syncVersion, refreshSyncSnapshot } = useApp();

  const [state, setState] = useState({ loading: false, error: '', data: null });
  const [busySlug, setBusySlug] = useState('');
  const [syncBusy, setSyncBusy] = useState(false);

  const loadJourney = useCallback(() => {
    if (!user) return undefined;
    let active = true;
    fetchLearningMilestones()
      .then((res) => {
        if (active) setState({ loading: false, error: '', data: res });
      })
      .catch((err) => {
        if (active) setState((prev) => ({ ...prev, loading: false, error: err.message || 'Could not load learning guide.' }));
      });
    return () => {
      active = false;
    };
  }, [user]);

  useEffect(() => loadJourney(), [loadJourney, syncVersion]);

  const handleManualComplete = async (slug) => {
    setBusySlug(slug);
    try {
      const updated = await completeLearningMilestone(slug);
      setState({ loading: false, error: '', data: updated });
      addToast('Learning milestone completed!', 'success');
      refreshSyncSnapshot?.({ announce: false });
    } catch (err) {
      addToast(err.message || 'Could not complete milestone.', 'error');
    } finally {
      setBusySlug('');
    }
  };

  const handleSync = async (isRetry = false) => {
    setSyncBusy(true);
    try {
      if (isRetry) await retryGitHubSync();
      else await syncGitHub(true);
      addToast('GitHub sync queued. Verifying your latest contributions…', 'success');
      setTimeout(() => {
        loadJourney(true);
        refreshSyncSnapshot?.({ announce: true });
      }, 1500);
    } catch (err) {
      addToast(err.message || 'Could not queue GitHub sync.', 'error');
    } finally {
      setSyncBusy(false);
    }
  };

  const data = state.data;
  const summary = data?.summary || {};
  const milestones = data?.milestones || [];
  const syncStatus = data?.sync_status || 'disconnected';

  return (
    <AppShell
      title="Learn with Guide"
      subtitle="Your open-source learning path automatically stays in sync with verified GitHub activity."
      actions={
        user && data?.github_connected ? (
          <Button
            variant={syncStatus === 'error' ? 'primary' : 'outline'}
            size="sm"
            onClick={() => handleSync(syncStatus === 'error')}
            disabled={syncBusy}
          >
            <IconRefresh size={14} /> {syncBusy ? 'Syncing…' : syncStatus === 'error' ? 'Retry Sync' : 'Sync GitHub'}
          </Button>
        ) : (
          <Link to="/reputation" className="rr-btn rr-btn-primary rr-btn-sm">
            <IconGitHub size={14} /> Connect GitHub
          </Link>
        )
      }
    >
      {!user ? (
        <EmptyState
          icon={<IconUser size={28} />}
          title="Sign in to track your Learn with Guide journey"
          description="Connect GitHub once and RepoRadar will automatically verify commits, pushes, PRs, code reviews, issues, and discussions."
          action={<Button onClick={() => setAuthModalOpen(true)}>Sign in</Button>}
        />
      ) : state.error ? (
        <ErrorState message={state.error} onRetry={() => loadJourney(false)} />
      ) : state.loading && !data ? (
        <div className="rr-grid"><SkeletonCard /><SkeletonCard /><SkeletonCard /></div>
      ) : data ? (
        <div className="rr-learn-stack">
          {/* Overall Progress Header Card */}
          <section className="rr-panel rr-learn-overview">
            <div className="rr-learn-overview-top">
              <div>
                <div className="rr-section-kicker"><IconSparkles size={14} /> AUTOMATED LEARNING PATH</div>
                <h2 className="rr-learn-pct-title">{summary.progress_pct ?? 0}% Complete</h2>
                <p className="rr-muted-copy">
                  {summary.completed_count ?? 0} of {summary.total_milestones ?? 0} milestones completed ·{' '}
                  {summary.auto_completed_count ?? 0} auto-verified from GitHub
                </p>
              </div>

              <div className="rr-learn-stats-row">
                <div className="rr-rep-stat">
                  <small>Streak</small>
                  <strong className="rr-mono"><IconFlame size={14} /> {summary.streak_days ?? 0}d</strong>
                </div>
                <div className="rr-rep-stat">
                  <small>Pending</small>
                  <strong className="rr-mono">{summary.pending_count ?? 0}</strong>
                </div>
                <div className="rr-rep-stat">
                  <small>Locked</small>
                  <strong className="rr-mono">{summary.locked_count ?? 0}</strong>
                </div>
                <div className="rr-rep-stat">
                  <small>Sync Status</small>
                  <strong className={`rr-sync-label st-${syncStatus}`}>{syncStatus.replace('_', ' ')}</strong>
                  {data.last_synced_at && (
                    <span className="rr-rep-stat-hint">{formatTimestamp(data.last_synced_at)}</span>
                  )}
                </div>
              </div>
            </div>

            <div className="rr-level-track rr-learn-track">
              <div className="rr-level-fill" style={{ width: `${summary.progress_pct ?? 0}%` }} />
            </div>

            {!data.github_connected && (
              <div className="rr-learn-connect-banner">
                <div>
                  <strong>Connect GitHub to enable automatic milestone verification</strong>
                  <p className="rr-muted-copy">
                    Historical commits, repositories, PRs, reviews, issues, and discussions will be synced automatically.
                  </p>
                </div>
                <Link to="/reputation" className="rr-btn rr-btn-primary rr-btn-sm">
                  <IconGitHub size={14} /> Connect GitHub
                </Link>
              </div>
            )}
          </section>

          {/* Milestones Timeline */}
          <section className="rr-learn-list" aria-label="Learning milestones">
            {milestones.map((m) => {
              const isAuto = m.verification_mode === 'automatic';
              const isDone = m.status === 'completed';
              const isLocked = m.status === 'locked';
              return (
                <article
                  key={m.slug}
                  className={`rr-panel rr-milestone-card is-${m.status}`}
                >
                  <div className="rr-milestone-index" aria-hidden="true">
                    {isDone ? <IconCheck size={16} /> : m.order}
                  </div>

                  <div className="rr-milestone-body">
                    <div className="rr-milestone-head">
                      <div className="rr-milestone-title-wrap">
                        <h3>{m.title}</h3>
                        <div className="rr-milestone-badges">
                          <span className={`rr-status-pill st-${isDone ? 'verified' : isLocked ? 'rejected' : 'pending'}`}>
                            {isDone ? 'Completed' : isLocked ? 'Locked' : 'Pending'}
                          </span>
                          <span className={`rr-mode-pill ${isAuto ? 'is-auto' : 'is-manual'}`}>
                            {isAuto ? (
                              m.completed_via === 'auto_github' ? 'Auto-verified on GitHub' : 'GitHub Verified'
                            ) : (
                              'Educational step'
                            )}
                          </span>
                          {m.xp_reward > 0 && (
                            <span className="rr-mono rr-lang-chip">+{m.xp_reward} XP base</span>
                          )}
                        </div>
                      </div>

                      {!isDone && !isLocked && !isAuto && (
                        <Button
                          size="sm"
                          disabled={busySlug === m.slug}
                          onClick={() => handleManualComplete(m.slug)}
                        >
                          {busySlug === m.slug ? 'Saving…' : 'Mark as Completed'}
                        </Button>
                      )}
                    </div>

                    <p className="rr-milestone-desc">{m.description}</p>
                    {m.guide_tip && !isDone && (
                      <p className="rr-milestone-tip">{m.guide_tip}</p>
                    )}

                    {/* Verified GitHub Evidence */}
                    {isDone && m.evidence && (
                      <div className="rr-milestone-evidence">
                        <div>
                          <span className="rr-evidence-label">GitHub Evidence</span>
                          <strong>{m.evidence.title}</strong>
                          <small className="rr-mono">
                            {m.evidence.repository || 'GitHub'} · Completed {formatTimestamp(m.completed_at)}
                          </small>
                        </div>
                        <a
                          href={m.evidence.url}
                          target="_blank"
                          rel="noreferrer"
                          className="rr-btn rr-btn-outline rr-btn-sm"
                        >
                          View on GitHub <IconExternal size={13} />
                        </a>
                      </div>
                    )}

                    {isDone && !m.evidence && (
                      <small className="rr-mono rr-muted-copy">
                        Completed {formatTimestamp(m.completed_at)}
                        {m.completed_via === 'manual' ? ' · Marked complete manually' : ''}
                      </small>
                    )}

                    {!isDone && isAuto && !isLocked && (
                      <div className="rr-milestone-waiting">
                        <span>
                          {data.github_connected
                            ? 'Waiting for verified GitHub activity — completes automatically once detected via webhook or sync.'
                            : 'Connect your GitHub account so RepoRadar can verify this activity automatically.'}
                        </span>
                      </div>
                    )}

                    {isLocked && m.prerequisite_slug && (
                      <small className="rr-muted-copy">
                        Unlocks after completing the previous step.
                      </small>
                    )}
                  </div>
                </article>
              );
            })}
          </section>
        </div>
      ) : null}
    </AppShell>
  );
}
