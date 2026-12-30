import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useLocation, useParams } from 'react-router-dom';
import {
  connectGitHub,
  disconnectGitHub,
  fetchDeveloper,
  fetchDeveloperActivity,
  fetchDeveloperContributions,
  fetchGitHubAppInfo,
  fetchGitHubProfile,
  fetchLeaderboard,
  fetchLeaderboardFilters,
  fetchReputationNotifications,
  markReputationNotificationsRead,
  retryGitHubSync,
  syncGitHub,
} from '../api';
import { useAuth } from '../contexts/auth';
import { useApp } from '../contexts/app';
import AppShell from '../components/ui/AppShell';
import { Button, EmptyState, ErrorState, SkeletonCard } from '../components/ui/Primitives';
import {
  IconActivity,
  IconCheck,
  IconCode,
  IconExternal,
  IconFlame,
  IconGitHub,
  IconRefresh,
  IconShield,
  IconSparkles,
  IconUser,
} from '../components/ui/Icons';

const CONTRIB_TYPE_LABELS = {
  merged_pr: 'Merged PR',
  significant_feature_pr: 'Significant Feature',
  merged_docs_pr: 'Docs PR',
  approved_review: 'Approved Review',
  substantial_review_feedback: 'Review Feedback',
  accepted_issue_resolution: 'Issue Resolution',
  meaningful_bug_report: 'Bug Report',
  verified_release_contribution: 'Release',
  repo_created: 'Repo Created',
  discussion: 'Discussion',
  discussion_comment: 'Discussion Reply',
  pr_opened: 'Opened PR',
  commit: 'Commit',
};

const STATUS_OPTIONS = [
  ['', 'All statuses'],
  ['verified', 'Verified'],
  ['pending', 'Pending'],
  ['under_review', 'Under review'],
  ['rejected', 'Rejected'],
  ['reversed', 'Reversed'],
];

const TYPE_OPTIONS = [
  ['', 'All types'],
  ['merged_pr', 'Merged PR'],
  ['significant_feature_pr', 'Significant Feature'],
  ['merged_docs_pr', 'Docs PR'],
  ['approved_review', 'Approved Review'],
  ['substantial_review_feedback', 'Review Feedback'],
  ['accepted_issue_resolution', 'Issue Resolution'],
  ['meaningful_bug_report', 'Bug Report'],
  ['verified_release_contribution', 'Release'],
  ['repo_created', 'Repo Created'],
  ['discussion', 'Discussion'],
  ['discussion_comment', 'Discussion Reply'],
  ['pr_opened', 'Opened PR'],
  ['commit', 'Commit'],
];

function formatDate(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
}

function StatCard({ label, value, hint }) {
  return (
    <div className="rr-rep-stat">
      <small>{label}</small>
      <strong className="rr-mono">{value ?? '—'}</strong>
      {hint && <span className="rr-rep-stat-hint">{hint}</span>}
    </div>
  );
}

function ActivityGraph({ pointsByDay = {}, countByDay = {} }) {
  const days = useMemo(() => {
    const out = [];
    const today = new Date();
    for (let i = 55; i >= 0; i -= 1) {
      const dt = new Date(today);
      dt.setUTCDate(today.getUTCDate() - i);
      const key = dt.toISOString().slice(0, 10);
      out.push({
        key,
        points: Number(pointsByDay[key] || 0),
        count: Number(countByDay[key] || 0),
        label: dt.toLocaleDateString(undefined, { month: 'short', day: 'numeric' }),
      });
    }
    return out;
  }, [pointsByDay, countByDay]);

  const maxPts = Math.max(1, ...days.map((d) => d.points));
  const activeDays = days.filter((d) => d.count > 0 || d.points > 0).length;
  const totalWindowPts = days.reduce((acc, d) => acc + d.points, 0);

  return (
    <article className="rr-rep-panel">
      <div className="rr-rep-panel-head">
        <div>
          <h2>Contribution activity (8 weeks)</h2>
          <p className="rr-muted-copy">
            {activeDays} active days · {totalWindowPts} XP earned in window
          </p>
        </div>
      </div>
      <div className="rr-rep-heatmap" role="img" aria-label="8-week contribution activity chart">
        {days.map((day) => {
          const ratio = day.points / maxPts;
          const level =
            day.points <= 0 && day.count <= 0
              ? 0
              : ratio >= 0.75
                ? 4
                : ratio >= 0.45
                  ? 3
                  : ratio >= 0.15
                    ? 2
                    : 1;
          return (
            <div
              key={day.key}
              className={`rr-heat-cell lv-${level}`}
              title={`${day.label}: ${day.count} contribution(s), +${day.points} XP`}
            />
          );
        })}
      </div>
      <div className="rr-rep-heat-legend">
        <span>Less</span>
        <i className="rr-heat-cell lv-0" />
        <i className="rr-heat-cell lv-1" />
        <i className="rr-heat-cell lv-2" />
        <i className="rr-heat-cell lv-3" />
        <i className="rr-heat-cell lv-4" />
        <span>More</span>
      </div>
    </article>
  );
}

function ProfileContent({
  data,
  mine = false,
  onSync,
  onDisconnect,
  syncBusy = false,
  appInfo = null,
  notifications = [],
  unreadCount = 0,
  onMarkAllRead,
  onRetrySync,
  syncVersion = 0,
}) {
  const [contribState, setContribState] = useState({
    loading: true,
    error: '',
    results: [],
    page: 1,
    totalPages: 1,
    count: 0,
  });
  const [statusFilter, setStatusFilter] = useState('');
  const [typeFilter, setTypeFilter] = useState('');
  const [sortOrder, setSortOrder] = useState('newest');
  const [contribPage, setContribPage] = useState(1);
  const [activityData, setActivityData] = useState({ points_by_day: {}, count_by_day: {} });

  const d = data.developer;
  const r = data.reputation;
  const progress = r.level_progress || {
    level: r.level,
    title: r.level_title,
    min_xp: 0,
    next_level_xp: 100,
    xp_to_next: 100,
    progress_pct: 0,
  };

  const loadContributions = useCallback(() => {
    let active = true;
    fetchDeveloperContributions(d.username, {
      page: contribPage,
      pageSize: 10,
      status: statusFilter,
      type: typeFilter,
      sort: sortOrder,
    })
      .then((res) => {
        if (!active) return;
        setContribState({
          loading: false,
          error: '',
          results: res.results || [],
          page: res.page || 1,
          totalPages: res.total_pages || 1,
          count: res.count || 0,
        });
      })
      .catch((err) => {
        if (!active) return;
        setContribState((prev) => ({
          ...prev,
          loading: false,
          error: err.message || 'Could not load contribution history.',
        }));
      });
    return () => {
      active = false;
    };
  }, [d.username, contribPage, statusFilter, typeFilter, sortOrder]);

  useEffect(() => loadContributions(), [loadContributions, syncVersion]);

  useEffect(() => {
    let active = true;
    fetchDeveloperActivity(d.username)
      .then((res) => {
        if (active) setActivityData(res || { points_by_day: {}, count_by_day: {} });
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [d.username, syncVersion]);

  const langEntries = Object.entries(r.language_xp || {}).sort((a, b) => b[1] - a[1]);
  const maxLangXp = Math.max(1, ...langEntries.map(([, v]) => v));
  const topicEntries = Object.entries(r.topic_xp || {}).sort((a, b) => b[1] - a[1]).slice(0, 12);
  const badgeCatalog = data.badge_catalog && data.badge_catalog.length
    ? data.badge_catalog
    : (data.badges || []).map((b) => ({ ...b, earned: true }));

  return (
    <div className="rr-rep-stack">
      {/* Hero */}
      <section className="rr-rep-hero">
        <img className="rr-rep-avatar" src={d.avatar_url || '/favicon.svg'} alt={d.username} />
        <div className="rr-rep-hero-info">
          <div className="rr-rep-hero-badges">
            <span className="rr-eyebrow">Verified Developer Identity</span>
            <span className="rr-level-pill">
              Lv.{r.level} · {r.level_title}
            </span>
          </div>
          <h1>{d.display_name || d.username}</h1>
          <p className="rr-muted">
            <a
              href={d.profile_url || `https://github.com/${d.username}`}
              target="_blank"
              rel="noreferrer"
              className="rr-inline-link"
            >
              <IconGitHub size={14} /> @{d.username} <IconExternal size={12} />
            </a>
            {d.company ? ` · ${d.company}` : ''}
            {d.location ? ` · ${d.location}` : ''}
            {typeof d.public_repos === 'number' && d.public_repos > 0 ? ` · ${d.public_repos} public repos` : ''}
          </p>
          {d.bio && <p className="rr-rep-bio">{d.bio}</p>}

          <div className="rr-level-progress-wrap">
            <div className="rr-level-progress-meta">
              <span>Level {r.level} Progress</span>
              <span className="rr-mono">
                {progress.next_level_xp
                  ? `${r.total_xp} / ${progress.next_level_xp} XP (${progress.xp_to_next} XP to next)`
                  : `${r.total_xp} XP (Max level)`}
              </span>
            </div>
            <div className="rr-level-track">
              <div className="rr-level-fill" style={{ width: `${progress.progress_pct}%` }} />
            </div>
          </div>
        </div>

        <div className="rr-rep-actions">
          {mine ? (
            <>
              <Button size="sm" onClick={() => onSync(false)} disabled={syncBusy}>
                <IconRefresh size={14} /> {syncBusy ? 'Syncing…' : 'Sync GitHub'}
              </Button>
              <Button variant="outline" size="sm" onClick={() => onSync(true)} disabled={syncBusy}>
                Backfill History
              </Button>
              <Link to={`/developers/${d.username}`} className="rr-btn rr-btn-outline rr-btn-sm">
                Public Profile
              </Link>
              <Button variant="ghost" size="sm" onClick={onDisconnect}>
                Disconnect
              </Button>
            </>
          ) : (
            <a
              href={d.profile_url || `https://github.com/${d.username}`}
              target="_blank"
              rel="noreferrer"
              className="rr-btn rr-btn-outline rr-btn-sm"
            >
              <IconGitHub size={14} /> GitHub Profile <IconExternal size={13} />
            </a>
          )}
        </div>
      </section>

      {/* Primary KPI Strip */}
      <section className="rr-rep-stats">
        <StatCard label="Reputation XP" value={r.total_xp} hint={`Level ${r.level} ${r.level_title}`} />
        <StatCard label="Global Rank" value={data.ranks?.global_rank ? `#${data.ranks.global_rank}` : '—'} />
        <StatCard label="Monthly Rank" value={data.ranks?.monthly_rank ? `#${data.ranks.monthly_rank}` : '—'} hint={`${r.monthly_xp} XP this month`} />
        <StatCard label="90-Day Rank" value={data.ranks?.rolling_90d_rank ? `#${data.ranks.rolling_90d_rank}` : '—'} hint={`${r.rolling_90d_xp} XP (90d)`} />
        <StatCard label="Verified Work" value={r.verified_contributions_count} hint={`${r.distinct_repositories_count} repos`} />
      </section>

      {/* Contribution Breakdown */}
      <section className="rr-rep-breakdown">
        <div className="rr-breakdown-pill">
          <small>Merged PRs</small>
          <strong className="rr-mono">{r.merged_prs_count}</strong>
        </div>
        <div className="rr-breakdown-pill">
          <small>Code Reviews</small>
          <strong className="rr-mono">{r.reviews_count}</strong>
        </div>
        <div className="rr-breakdown-pill">
          <small>Issues &amp; Fixes</small>
          <strong className="rr-mono">{r.issues_count}</strong>
        </div>
        <div className="rr-breakdown-pill">
          <small>Docs PRs</small>
          <strong className="rr-mono">{r.docs_prs_count}</strong>
        </div>
        <div className="rr-breakdown-pill">
          <small>Distinct Repos</small>
          <strong className="rr-mono">{r.distinct_repositories_count}</strong>
        </div>
        {mine && (
          <div className="rr-breakdown-pill">
            <small>Sync Status</small>
            <strong className={`rr-sync-label st-${data.sync_state?.status || d.sync_status || 'idle'}`}>
              {(data.sync_state?.status || d.sync_status || 'Ready').replace('_', ' ')}
            </strong>
            {(data.sync_state?.last_synced_at || d.last_synced_at) && (
              <span className="rr-rep-stat-hint">
                {formatDate(data.sync_state?.last_synced_at || d.last_synced_at)}
              </span>
            )}
          </div>
        )}
      </section>

      {mine && data.sync_state?.status === 'error' && (
        <div className="rr-panel rr-sync-error-banner">
          <div>
            <strong>GitHub synchronization failed</strong>
            <p className="rr-muted-copy">{data.sync_state.last_error || 'Temporary error while communicating with GitHub.'}</p>
          </div>
          <Button size="sm" onClick={onRetrySync} disabled={syncBusy}>
            <IconRefresh size={14} /> Retry Sync
          </Button>
        </div>
      )}

      {/* Activity graph + Expertise */}
      <section className="rr-rep-grid">
        <ActivityGraph pointsByDay={activityData.points_by_day} countByDay={activityData.count_by_day} />

        <article className="rr-rep-panel">
          <h2><IconCode size={15} /> Technology Expertise</h2>
          {langEntries.length ? (
            <div className="rr-lang-bars">
              {langEntries.slice(0, 7).map(([lang, xp]) => (
                <div key={lang} className="rr-lang-bar-row">
                  <div className="rr-lang-bar-head">
                    <span>{lang}</span>
                    <span className="rr-mono">{xp} XP</span>
                  </div>
                  <div className="rr-lang-bar-track">
                    <div
                      className="rr-lang-bar-fill"
                      style={{ width: `${Math.max(8, Math.round((xp / maxLangXp) * 100))}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="rr-muted-copy">Language expertise populates automatically from verified contributions.</p>
          )}

          {topicEntries.length > 0 && (
            <div style={{ marginTop: '1rem' }}>
              <small className="rr-muted-copy">Top Topics</small>
              <div className="rr-chip-row" style={{ marginTop: '0.4rem' }}>
                {topicEntries.map(([topic, xp]) => (
                  <Link key={topic} to={`/leaderboard?topic=${encodeURIComponent(topic)}`} className="rr-quick-chip">
                    #{topic} · {xp} XP
                  </Link>
                ))}
              </div>
            </div>
          )}
        </article>
      </section>

      {/* Badges */}
      <article className="rr-rep-panel">
        <div className="rr-rep-panel-head">
          <h2><IconSparkles size={15} /> Achievement Badges</h2>
          <span className="rr-muted-copy">
            {(data.badges || []).length} / {badgeCatalog.length} unlocked
          </span>
        </div>
        {badgeCatalog.length ? (
          <div className="rr-badge-grid">
            {badgeCatalog.map((b) => (
              <div key={b.slug} className={`rr-badge-card tier-${b.tier || 'bronze'} ${b.earned ? 'is-earned' : 'is-locked'}`}>
                <div className="rr-badge-top">
                  <strong>{b.name}</strong>
                  <span className={`rr-tier-tag tier-${b.tier || 'bronze'}`}>{b.tier || 'bronze'}</span>
                </div>
                <p>{b.description}</p>
                <small className="rr-mono">
                  {b.earned
                    ? `Earned ${formatDate(b.awarded_at)}`
                    : b.progress?.target
                      ? `Progress: ${Object.values(b.progress)[0]} / ${b.progress.target}`
                      : 'Locked'}
                </small>
              </div>
            ))}
          </div>
        ) : (
          <EmptyState title="No badges earned yet" description="Badges are awarded automatically as verified contributions accumulate." />
        )}
      </article>

      {/* Notifications + GitHub App installation CTA (for dashboard owner) */}
      {mine && (
        <section className="rr-rep-grid">
          <article className="rr-rep-panel">
            <div className="rr-rep-panel-head">
              <h2>
                <IconFlame size={15} /> Reputation Notifications
                {unreadCount > 0 && <span className="rr-unread-pill">{unreadCount} new</span>}
              </h2>
              {unreadCount > 0 && (
                <Button variant="outline" size="sm" onClick={onMarkAllRead}>
                  <IconCheck size={13} /> Mark all read
                </Button>
              )}
            </div>
            {notifications.length ? (
              <div className="rr-notif-feed">
                {notifications.slice(0, 12).map((n) => (
                  <div key={n.id} className={`rr-notif-row ${n.is_read ? '' : 'is-unread'}`}>
                    <span className={`rr-notif-kind kind-${n.kind}`}>{n.kind.replaceAll('_', ' ')}</span>
                    <div>
                      <strong>{n.title}</strong>
                      <p>{n.message}</p>
                    </div>
                    <small className="rr-mono">{formatDate(n.created_at)}</small>
                  </div>
                ))}
              </div>
            ) : (
              <EmptyState title="No reputation alerts yet" description="Verified PRs, XP awards, level-ups, and badges will notify you here." />
            )}
          </article>

          <article className="rr-rep-panel">
            <h2><IconShield size={15} /> Real-Time Webhook Tracking</h2>
            <p className="rr-muted-copy">
              Install the RepoRadar GitHub App on repositories you maintain to verify pull requests, code reviews, issues, and releases in real time via signed webhooks.
            </p>
            <div className="rr-app-install-box">
              <div>
                <small className="rr-muted-copy">Active Installations</small>
                <strong className="rr-mono">{appInfo?.active_installations_count ?? 0}</strong>
              </div>
              <a
                href={appInfo?.install_url || 'https://github.com/apps/reporadar/installations/new'}
                target="_blank"
                rel="noreferrer"
                className="rr-btn rr-btn-primary btn-sm rr-btn-sm"
              >
                <IconGitHub size={14} /> Install GitHub App <IconExternal size={12} />
              </a>
            </div>
            <p className="rr-muted-copy" style={{ marginTop: '0.75rem' }}>
              Contributions to public repositories without the app installed are discovered automatically via GitHub GraphQL and REST sync every 30 minutes.
            </p>
          </article>
        </section>
      )}

      {/* Filterable & Paginated Contribution History */}
      <article className="rr-rep-panel">
        <div className="rr-rep-panel-head rr-history-head">
          <div>
            <h2><IconActivity size={15} /> Contribution History</h2>
            <p className="rr-muted-copy">{contribState.count} tracked event(s)</p>
          </div>
          <div className="rr-rep-filters">
            <select
              aria-label="Filter by status"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setContribPage(1);
              }}
            >
              {STATUS_OPTIONS.map(([val, lbl]) => (
                <option key={val} value={val}>{lbl}</option>
              ))}
            </select>
            <select
              aria-label="Filter by contribution type"
              value={typeFilter}
              onChange={(e) => {
                setTypeFilter(e.target.value);
                setContribPage(1);
              }}
            >
              {TYPE_OPTIONS.map(([val, lbl]) => (
                <option key={val} value={val}>{lbl}</option>
              ))}
            </select>
            <select
              aria-label="Sort contributions"
              value={sortOrder}
              onChange={(e) => {
                setSortOrder(e.target.value);
                setContribPage(1);
              }}
            >
              <option value="newest">Newest first</option>
              <option value="oldest">Oldest first</option>
            </select>
          </div>
        </div>

        {contribState.error ? (
          <ErrorState message={contribState.error} onRetry={loadContributions} />
        ) : contribState.loading ? (
          <SkeletonCard />
        ) : contribState.results.length ? (
          <>
            <div className="rr-rep-list">
              {contribState.results.map((c) => (
                <a
                  key={c.id}
                  href={c.github_url || `https://github.com/${c.repository_full_name}`}
                  target="_blank"
                  rel="noreferrer"
                  className="rr-contrib-row"
                >
                  <div className="rr-contrib-main">
                    <div className="rr-contrib-title-row">
                      <strong>{c.title}</strong>
                      <span className="rr-type-pill">{CONTRIB_TYPE_LABELS[c.contribution_type] || c.contribution_type}</span>
                      {c.repository_language && <span className="rr-lang-chip">{c.repository_language}</span>}
                    </div>
                    <small>
                      {c.repository_full_name} · {formatDate(c.occurred_at)}
                      {c.description ? ` — ${c.description.slice(0, 110)}${c.description.length > 110 ? '…' : ''}` : ''}
                    </small>
                  </div>
                  <div className="rr-contrib-right">
                    <em className={`rr-status-pill st-${c.verification_status}`}>{c.verification_status.replace('_', ' ')}</em>
                    <strong className="rr-mono rr-xp-delta">
                      {c.points_earned > 0 ? `+${c.points_earned} XP` : `${c.points_earned} XP`}
                    </strong>
                    <IconExternal size={13} />
                  </div>
                </a>
              ))}
            </div>
            {contribState.totalPages > 1 && (
              <div className="rr-rep-pagination">
                <Button
                  variant="outline"
                  size="sm"
                  disabled={contribState.page <= 1}
                  onClick={() => setContribPage((p) => Math.max(1, p - 1))}
                >
                  Previous
                </Button>
                <span className="rr-mono">Page {contribState.page} / {contribState.totalPages}</span>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={contribState.page >= contribState.totalPages}
                  onClick={() => setContribPage((p) => p + 1)}
                >
                  Next
                </Button>
              </div>
            )}
          </>
        ) : (
          <EmptyState
            title="No contributions match this filter"
            description="Verified GitHub PRs, code reviews, issues, and releases will appear here."
          />
        )}
      </article>
    </div>
  );
}

export function ReputationDashboard() {
  const { user } = useAuth();
  const { addToast, setAuthModalOpen, syncVersion, refreshSyncSnapshot } = useApp();
  const location = useLocation();
  const [profileState, setProfileState] = useState({
    loading: false,
    connected: false,
    data: null,
    error: '',
    oauthConfigured: true,
    oauthRedirectUri: '',
  });
  const [appInfo, setAppInfo] = useState(null);
  const [notifications, setNotifications] = useState([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [syncBusy, setSyncBusy] = useState(false);

  const loadDashboard = useCallback(() => {
    if (!user) return undefined;
    let active = true;
    Promise.all([
      fetchGitHubProfile(),
      fetchReputationNotifications().catch(() => ({ results: [], unread_count: 0 })),
      fetchGitHubAppInfo().catch(() => null),
    ])
      .then(([profile, notifRes, appRes]) => {
        if (!active) return;
        setProfileState({
          loading: false,
          connected: !!profile.connected,
          data: profile.connected ? profile : null,
          error: '',
          oauthConfigured: profile.oauth_configured !== false,
          oauthRedirectUri: profile.oauth_redirect_uri || '',
        });
        setNotifications(notifRes.results || []);
        setUnreadCount(notifRes.unread_count || 0);
        if (appRes) setAppInfo(appRes);
      })
      .catch((err) => {
        if (!active) return;
        setProfileState((prev) => ({
          ...prev,
          loading: false,
          error: err.message || 'Could not load GitHub profile.',
        }));
      });
    return () => {
      active = false;
    };
  }, [user]);

  useEffect(() => loadDashboard(), [loadDashboard, syncVersion]);

  // Handle both SPA query OAuth callback (?code=...&state=...) and server-redirect (?github=connected)
  useEffect(() => {
    const searchParams = new URLSearchParams(window.location.search || location.search);
    const oauthErr = searchParams.get('oauth_error');
    if (oauthErr) {
      addToast(`GitHub connection cancelled: ${oauthErr}`, 'error');
      window.history.replaceState({}, '', window.location.pathname + '#/reputation');
      return;
    }
    if (searchParams.get('github') === 'connected') {
      addToast('GitHub connected. Historical sync queued.', 'success');
      window.history.replaceState({}, '', window.location.pathname + '#/reputation');
      return;
    }
    const code = searchParams.get('code');
    const state = searchParams.get('state');
    if (!user || !code || !state) return;

    connectGitHub({ code, state })
      .then((res) => {
        setProfileState({ loading: false, connected: true, data: res, error: '', oauthConfigured: true });
        window.history.replaceState({}, '', window.location.pathname + window.location.hash);
        addToast('GitHub connected. Historical sync queued.', 'success');
      })
      .catch((err) => {
        setProfileState((prev) => ({ ...prev, error: err.message || 'OAuth exchange failed.' }));
      });
  }, [user, location.search, addToast]);

  const startConnect = async () => {
    try {
      const res = await connectGitHub();
      window.location.assign(res.authorize_url);
    } catch (err) {
      addToast(err.message || 'GitHub OAuth is not configured.', 'error');
    }
  };

  const handleSync = async (backfill = false) => {
    setSyncBusy(true);
    try {
      await syncGitHub(backfill);
      addToast(backfill ? 'Historical GitHub backfill queued.' : 'GitHub sync queued.', 'success');
      setTimeout(() => {
        loadDashboard();
        refreshSyncSnapshot?.({ announce: true });
      }, 1500);
    } catch (err) {
      addToast(err.message, 'error');
    } finally {
      setSyncBusy(false);
    }
  };

  const handleRetrySync = async () => {
    setSyncBusy(true);
    try {
      await retryGitHubSync();
      addToast('GitHub sync retry queued.', 'success');
      setTimeout(() => {
        loadDashboard();
        refreshSyncSnapshot?.({ announce: true });
      }, 1500);
    } catch (err) {
      addToast(err.message, 'error');
    } finally {
      setSyncBusy(false);
    }
  };

  const handleDisconnect = async () => {
    try {
      await disconnectGitHub();
      setProfileState((prev) => ({ ...prev, connected: false, data: null }));
      addToast('GitHub account disconnected and OAuth token revoked.', 'info');
    } catch (err) {
      addToast(err.message, 'error');
    }
  };

  const handleMarkAllRead = async () => {
    try {
      await markReputationNotificationsRead();
      setNotifications((prev) => prev.map((n) => ({ ...n, is_read: true })));
      setUnreadCount(0);
      addToast('All reputation notifications marked as read.', 'success');
    } catch (err) {
      addToast(err.message, 'error');
    }
  };

  return (
    <AppShell
      title="Developer Reputation"
      subtitle="Automatic open-source verification, XP ledger, levels, and achievement badges."
      actions={
        <Link to="/leaderboard" className="rr-btn rr-btn-outline rr-btn-sm">
          View Leaderboard
        </Link>
      }
    >
      {!user ? (
        <EmptyState
          icon={<IconUser size={28} />}
          title="Sign in to track your developer reputation"
          description="Connect your GitHub identity to automatically earn XP for merged PRs, code reviews, accepted fixes, and documentation."
          action={<Button onClick={() => setAuthModalOpen(true)}>Sign in</Button>}
        />
      ) : profileState.error ? (
        <ErrorState message={profileState.error} onRetry={loadDashboard} />
      ) : profileState.loading ? (
        <div className="rr-grid"><SkeletonCard /><SkeletonCard /></div>
      ) : profileState.connected && profileState.data ? (
        <ProfileContent
          data={profileState.data}
          mine
          onSync={handleSync}
          onDisconnect={handleDisconnect}
          syncBusy={syncBusy}
          appInfo={appInfo}
          notifications={notifications}
          unreadCount={unreadCount}
          onMarkAllRead={handleMarkAllRead}
          onRetrySync={handleRetrySync}
          syncVersion={syncVersion}
        />
      ) : !profileState.oauthConfigured ? (
        <article className="rr-rep-panel rr-oauth-setup-card">
          <div className="rr-rep-panel-head">
            <h2><IconGitHub size={16} /> GitHub OAuth Setup Required</h2>
            <span className="rr-status-pill st-under_review">Not Configured</span>
          </div>
          <p className="rr-muted-copy">
            Your backend server does not have GitHub OAuth credentials configured yet. Add a GitHub OAuth App to your <code>.env</code> file and restart Django:
          </p>
          <pre className="rr-oauth-env-pre rr-mono">{`GITHUB_OAUTH_CLIENT_ID=your_client_id
GITHUB_OAUTH_CLIENT_SECRET=your_client_secret
GITHUB_OAUTH_REDIRECT_URI=http://localhost:8000/api/github/callback/
GITHUB_OAUTH_SUCCESS_URL=http://localhost:5173/#/reputation?github=connected`}</pre>
          <p className="rr-muted-copy">
            In GitHub Developer Settings → OAuth Apps, set the Authorization callback URL to match <code>GITHUB_OAUTH_REDIRECT_URI</code>.
          </p>
          <div style={{ marginTop: '0.85rem' }}>
            <Button variant="outline" size="sm" onClick={loadDashboard}>
              <IconRefresh size={14} /> Re-check Configuration
            </Button>
          </div>
        </article>
      ) : (
        <EmptyState
          icon={<IconGitHub size={28} />}
          title="Connect GitHub to start earning verified XP"
          description={
            profileState.oauthRedirectUri
              ? `RepoRadar links your immutable GitHub numeric ID using minimum read:user permissions. OAuth callback: ${profileState.oauthRedirectUri}`
              : 'RepoRadar links your immutable GitHub numeric ID using minimum read:user permissions. Contributions are verified and scored automatically.'
          }
          action={
            <Button onClick={startConnect}>
              <IconGitHub size={15} /> Connect GitHub
            </Button>
          }
        />
      )}
    </AppShell>
  );
}

export function PublicDeveloperProfile() {
  const { username } = useParams();
  const [state, setState] = useState({ username: '', data: null, error: '' });

  useEffect(() => {
    let active = true;
    fetchDeveloper(username)
      .then((res) => {
        if (active) setState({ username, data: res, error: '' });
      })
      .catch((err) => {
        if (active) setState({ username, data: null, error: err.message || 'Developer not found.' });
      });
    return () => {
      active = false;
    };
  }, [username]);

  const loading = state.username !== username && !state.error;

  return (
    <AppShell
      title={`@${username}`}
      subtitle="Public Open-Source Contribution Portfolio"
      actions={
        <Link to="/leaderboard" className="rr-btn rr-btn-outline rr-btn-sm">
          Back to Leaderboard
        </Link>
      }
    >
      {state.error ? (
        <ErrorState message={state.error} />
      ) : loading || !state.data ? (
        <div className="rr-grid"><SkeletonCard /><SkeletonCard /></div>
      ) : (
        <ProfileContent data={state.data} />
      )}
    </AppShell>
  );
}

export function Leaderboard() {
  const { user } = useAuth();
  const location = useLocation();
  const initialTopic = useMemo(() => new URLSearchParams(location.search).get('topic') || '', [location.search]);

  const [scope, setScope] = useState(initialTopic ? 'topic' : 'global');
  const [language, setLanguage] = useState('');
  const [topic, setTopic] = useState(initialTopic);
  const [search, setSearch] = useState('');
  const [sortBy, setSortBy] = useState('score');
  const [page, setPage] = useState(1);

  const [filters, setFilters] = useState({
    languages: ['Python', 'JavaScript', 'TypeScript', 'Java', 'C++', 'Go', 'Rust'],
    topics: [],
  });
  const [myIdentity, setMyIdentity] = useState(null);
  const [lbState, setLbState] = useState({ key: '', data: null, error: '' });

  const requestKey = `${scope}|${language}|${topic}|${search}|${sortBy}|${page}`;

  useEffect(() => {
    fetchLeaderboardFilters()
      .then((res) => {
        if (res && Array.isArray(res.languages)) setFilters(res);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!user) return undefined;
    let active = true;
    fetchGitHubProfile()
      .then((res) => {
        if (active && res.connected) setMyIdentity(res);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [user]);

  const loadLeaderboard = useCallback(() => {
    let active = true;
    fetchLeaderboard({
      scope: scope === 'language' || scope === 'topic' ? 'global' : scope,
      language: scope === 'language' ? language : '',
      topic: scope === 'topic' ? topic : '',
      search,
      sort: sortBy,
      page,
      pageSize: 25,
    })
      .then((res) => {
        if (active) setLbState({ key: requestKey, data: res, error: '' });
      })
      .catch((err) => {
        if (active) setLbState({ key: requestKey, data: null, error: err.message || 'Could not load leaderboard.' });
      });
    return () => {
      active = false;
    };
  }, [scope, language, topic, search, sortBy, page, requestKey]);

  useEffect(() => loadLeaderboard(), [loadLeaderboard]);

  const loading = lbState.key !== requestKey;
  const data = lbState.data;
  const myGithubId = myIdentity?.developer?.github_user_id;

  const activeScopeTabs = [
    ['global', 'Global'],
    ['monthly', 'Monthly'],
    ['90d', '90 Days'],
    ['language', 'By Language'],
    ['topic', 'By Topic'],
  ];

  return (
    <AppShell
      title="Developer Leaderboard"
      subtitle="Verified open-source reputation rankings across technologies, topics, and time windows."
      actions={
        <Link to="/reputation" className="rr-btn rr-btn-primary rr-btn-sm">
          My Reputation
        </Link>
      }
    >
      {/* Current User Highlight Banner */}
      {user && myIdentity?.developer && (
        <section className="rr-my-rank-banner">
          <div className="rr-my-rank-left">
            <img src={myIdentity.developer.avatar_url || '/favicon.svg'} alt={myIdentity.developer.username} />
            <div>
              <strong>@{myIdentity.developer.username}</strong>
              <small>
                Level {myIdentity.reputation.level} {myIdentity.reputation.level_title} ·{' '}
                {myIdentity.reputation.total_xp} XP
              </small>
            </div>
          </div>
          <div className="rr-my-rank-pills">
            <span>Global: <strong className="rr-mono">{myIdentity.ranks?.global_rank ? `#${myIdentity.ranks.global_rank}` : '—'}</strong></span>
            <span>Monthly: <strong className="rr-mono">{myIdentity.ranks?.monthly_rank ? `#${myIdentity.ranks.monthly_rank}` : '—'}</strong></span>
            <span>90-Day: <strong className="rr-mono">{myIdentity.ranks?.rolling_90d_rank ? `#${myIdentity.ranks.rolling_90d_rank}` : '—'}</strong></span>
          </div>
        </section>
      )}

      {/* Toolbar */}
      <section className="rr-rep-toolbar">
        <div className="rr-rep-tabs">
          {activeScopeTabs.map(([val, lbl]) => (
            <button
              key={val}
              type="button"
              className={scope === val ? 'is-active' : ''}
              onClick={() => {
                setScope(val);
                if (val === 'language' && !language) setLanguage(filters.languages[0] || 'Python');
                if (val === 'topic' && !topic) setTopic(filters.topics[0] || '');
                setPage(1);
              }}
            >
              {lbl}
            </button>
          ))}
        </div>

        <div className="rr-rep-toolbar-controls">
          {scope === 'language' && (
            <select
              aria-label="Select programming language"
              value={language}
              onChange={(e) => {
                setLanguage(e.target.value);
                setPage(1);
              }}
            >
              {filters.languages.map((lang) => (
                <option key={lang} value={lang}>{lang}</option>
              ))}
            </select>
          )}

          {scope === 'topic' && (
            <select
              aria-label="Select repository topic"
              value={topic}
              onChange={(e) => {
                setTopic(e.target.value);
                setPage(1);
              }}
            >
              {filters.topics.length ? (
                filters.topics.map((t) => (
                  <option key={t} value={t}>#{t}</option>
                ))
              ) : (
                <option value="">No topics indexed yet</option>
              )}
            </select>
          )}

          <select
            aria-label="Sort leaderboard"
            value={sortBy}
            onChange={(e) => {
              setSortBy(e.target.value);
              setPage(1);
            }}
          >
            <option value="score">Sort: Reputation XP</option>
            <option value="contributions">Sort: Verified Contributions</option>
            <option value="level">Sort: Developer Level</option>
          </select>

          <input
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search developers…"
            aria-label="Search developers"
          />
        </div>
      </section>

      {/* Leaderboard Table / Cards */}
      {lbState.error ? (
        <ErrorState message={lbState.error} onRetry={loadLeaderboard} />
      ) : loading || !data ? (
        <div className="rr-grid"><SkeletonCard /><SkeletonCard /></div>
      ) : (
        <section className="rr-rep-panel rr-leaderboard">
          {data.results?.length ? (
            data.results.map((row) => {
              const isMe = myGithubId && row.github_user_id === myGithubId;
              const delta = row.rank_delta;
              return (
                <Link
                  key={row.github_user_id}
                  to={`/developers/${row.username}`}
                  className={`rr-lb-row ${isMe ? 'is-me' : ''}`}
                >
                  <div className="rr-lb-rank">
                    <b className="rr-mono">#{row.rank}</b>
                    {delta !== null && delta !== undefined && (
                      <small className={delta > 0 ? 'delta-up' : delta < 0 ? 'delta-down' : 'delta-flat'}>
                        {delta > 0 ? `▲${delta}` : delta < 0 ? `▼${Math.abs(delta)}` : '—'}
                      </small>
                    )}
                  </div>

                  <img src={row.avatar_url || '/favicon.svg'} alt={row.username} />

                  <div className="rr-lb-dev">
                    <div className="rr-lb-name-row">
                      <strong>{row.display_name || row.username}</strong>
                      <span className="rr-muted">@{row.username}</span>
                      {isMe && <span className="rr-you-pill">You</span>}
                    </div>
                    <small>
                      Lv.{row.level} {row.level_title} · {row.verified_contributions_count} verified · {row.distinct_repositories_count} repos
                    </small>
                  </div>

                  <div className="rr-lb-techs">
                    {(row.primary_technologies || []).map((t) => (
                      <span key={t} className="rr-lang-chip">{t}</span>
                    ))}
                  </div>

                  <strong className="rr-mono rr-lb-xp">{row.reputation_xp} XP</strong>
                </Link>
              );
            })
          ) : (
            <EmptyState
              title="No ranking data yet"
              description="Rankings populate automatically as verified contributions are scored."
            />
          )}
        </section>
      )}

      {data?.total_pages > 1 && (
        <div className="rr-rep-pagination">
          <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>
            Previous
          </Button>
          <span className="rr-mono">Page {page} / {data.total_pages}</span>
          <Button variant="outline" size="sm" disabled={page >= data.total_pages} onClick={() => setPage((p) => p + 1)}>
            Next
          </Button>
        </div>
      )}
    </AppShell>
  );
}
