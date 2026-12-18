import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  claimRepository,
  fetchRecentIssues,
  fetchRepo,
  saveIssue,
  unsaveIssue,
} from '../api';
import { useAuth } from '../contexts/auth';
import { useApp } from '../contexts/app';
import AppShell from '../components/ui/AppShell';
import RepoCard from '../components/ui/RepoCard';
import LearnWithBugsGuide from '../components/LearnWithBugsGuide';
import ChatDrawer from '../components/ChatDrawer';
import { BarChart, Button, EmptyState, ErrorState, LanguageBadge, ScorePill, SkeletonCard } from '../components/ui/Primitives';
import {
  IconChevronLeft,
  IconClock,
  IconExternal,
  IconFolder,
  IconFork,
  IconIssue,
  IconMessage,
  IconShield,
  IconStar,
  IconUsers,
} from '../components/ui/Icons';
import { clampScore, formatCompactNumber, formatRelativeDate } from '../utils/repos';
import { emitRadarEvent, RADAR_EVENTS } from '../utils/radarEvents';

function issueAge(days) {
  if (days === null || days === undefined) return 'recent';
  if (days === 0) return 'opened today';
  if (days === 1) return 'opened 1 day ago';
  return `opened ${days} days ago`;
}

export default function RepoDetail() {
  const { id } = useParams();
  return <RepoDetailContent key={id} id={id} />;
}

function RepoDetailContent({ id }) {
  const navigate = useNavigate();
  const { user } = useAuth();
  const {
    repos,
    recordRecentRepo,
    toggleStarRepo,
    collections,
    toggleCollectionRepo,
    setAuthModalOpen,
    addToast,
  } = useApp();

  const [repo, setRepo] = useState(null);
  const [issues, setIssues] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [activeTab, setActiveTab] = useState('issues');
  const [openGuideIds, setOpenGuideIds] = useState(() => new Set());
  const [mountedGuideIds, setMountedGuideIds] = useState(() => new Set());
  const [chatIssue, setChatIssue] = useState(null);
  const issueCardRefs = useRef({});
  const prevUserIdRef = useRef(undefined);

  const loadRepo = () => {
    const controller = new AbortController();
    setLoading(true);
    setError('');
    Promise.all([fetchRepo(id, controller.signal), fetchRecentIssues(id, controller.signal)])
      .then(([r, i]) => {
        setRepo(r);
        setIssues(i.issues || []);
        recordRecentRepo(r);
      })
      .catch((err) => {
        if (err.name !== 'AbortError') setError(err.message || 'Failed to load repository.');
      })
      .finally(() => setLoading(false));
    return () => controller.abort();
  };

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([fetchRepo(id, controller.signal), fetchRecentIssues(id, controller.signal)])
      .then(([r, i]) => {
        setRepo(r);
        setIssues(i.issues || []);
        setError('');
        recordRecentRepo(r);
      })
      .catch((err) => {
        if (err.name !== 'AbortError') setError(err.message || 'Failed to load repository.');
      })
      .finally(() => setLoading(false));
    return () => controller.abort();
  }, [id, recordRecentRepo]);

  useEffect(() => {
    if (user === undefined) return;
    const nextId = user?.id ?? null;
    if (prevUserIdRef.current === undefined) {
      prevUserIdRef.current = nextId;
      return;
    }
    if (prevUserIdRef.current === nextId) return;
    prevUserIdRef.current = nextId;
    if (nextId !== null) fetchRepo(id).then(setRepo).catch(() => {});
  }, [user, id]);

  const handleStar = async () => {
    if (!repo) return;
    const nextStarred = await toggleStarRepo(repo);
    setRepo((prev) => (prev ? { ...prev, is_starred: nextStarred } : prev));
  };

  const handleSaveIssue = async (issue) => {
    if (!user) {
      setAuthModalOpen(true);
      return;
    }
    try {
      if (issue.is_saved) await unsaveIssue(repo.id, issue.id);
      else {
        await saveIssue(issue.id, 'saved');
        emitRadarEvent(RADAR_EVENTS.ISSUE_SAVE, { targetId: String(issue.id), title: issue.title });
      }
      setIssues((items) => items.map((i) => (i.id === issue.id ? { ...i, is_saved: !issue.is_saved } : i)));
      addToast(issue.is_saved ? 'Removed from saved issues.' : 'Issue saved.', 'success');
    } catch (err) {
      addToast(err.message, 'error');
    }
  };

  const handleTrackIssue = async (issue) => {
    if (!user) {
      setAuthModalOpen(true);
      return;
    }
    try {
      await saveIssue(issue.id, 'in_progress');
      setIssues((items) => items.map((i) => (i.id === issue.id ? { ...i, is_saved: true } : i)));
      emitRadarEvent(RADAR_EVENTS.CONTRIBUTION_START, { targetId: String(issue.id), title: issue.title });
      addToast('Marked in progress in your tracker.', 'success');
    } catch (err) {
      addToast(err.message, 'error');
    }
  };

  const handleClaim = async () => {
    if (!user) {
      setAuthModalOpen(true);
      return;
    }
    try {
      const res = await claimRepository(repo.id);
      addToast(`Maintainer claim status: ${res.status}.`, 'success');
    } catch (err) {
      addToast(err.message, 'error');
    }
  };

  const toggleGuide = (issueId) => {
    setOpenGuideIds((current) => {
      const next = new Set(current);
      if (next.has(issueId)) next.delete(issueId);
      else {
        next.add(issueId);
        setMountedGuideIds((mounted) => new Set(mounted).add(issueId));
      }
      return next;
    });
  };

  const collapseGuide = (issueId) => {
    setOpenGuideIds((current) => {
      const next = new Set(current);
      next.delete(issueId);
      return next;
    });
    requestAnimationFrame(() =>
      issueCardRefs.current[issueId]?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
    );
  };

  const relatedRepos = useMemo(() => {
    if (!repo) return [];
    const repoTopics = new Set((repo.topics || []).map((t) => String(t).toLowerCase()));
    return repos
      .filter((r) => r.id !== repo.id)
      .map((r) => {
        let overlap = r.language && repo.language && r.language === repo.language ? 2 : 0;
        for (const t of r.topics || []) {
          if (repoTopics.has(String(t).toLowerCase())) overlap += 3;
        }
        return { repo: r, overlap };
      })
      .filter((x) => x.overlap > 0)
      .sort((a, b) => b.overlap - a.overlap || (b.repo.final_score || 0) - (a.repo.final_score || 0))
      .slice(0, 3)
      .map((x) => x.repo);
  }, [repo, repos]);

  // Real issue creation distribution over last 5 days from actual recent_issues timestamps
  const issueTimeline = useMemo(() => {
    const counts = [0, 0, 0, 0, 0];
    for (const iss of issues) {
      const d = Number(iss.days_ago);
      if (!Number.isNaN(d) && d >= 0 && d < 5) {
        counts[4 - d] += 1;
      }
    }
    const max = Math.max(1, ...counts);
    return counts.map((count, idx) => {
      const daysAgo = 4 - idx;
      const label = daysAgo === 0 ? 'Today' : `${daysAgo}d ago`;
      return { label, count, heightPct: Math.round((count / max) * 100) };
    });
  }, [issues]);

  const metrics = repo
    ? [
        { label: 'Activity', value: clampScore(repo.activity_score), cls: 'bar-cyan' },
        { label: 'Documentation', value: clampScore(repo.doc_score), cls: 'bar-violet' },
        { label: 'Popularity', value: clampScore(repo.popularity_score), cls: 'bar-green' },
        { label: 'Maintenance', value: clampScore(repo.maintenance_score), cls: 'bar-amber' },
        { label: 'Beginner Friendly', value: clampScore(repo.beginner_score), cls: 'bar-cyan' },
      ]
    : [];

  return (
    <AppShell>
      <div className="rr-breadcrumb">
        <button type="button" className="rr-back-link" onClick={() => navigate(-1)}>
          <IconChevronLeft size={15} /> Back
        </button>
        <span className="rr-muted-copy">/</span>
        <Link to="/discover" className="rr-back-link">Discover</Link>
        {repo && (
          <>
            <span className="rr-muted-copy">/</span>
            <span className="rr-mono">{repo.full_name}</span>
          </>
        )}
      </div>

      {loading ? (
        <div className="rr-grid">
          <SkeletonCard />
          <SkeletonCard />
        </div>
      ) : error ? (
        <ErrorState message={error} onRetry={loadRepo} />
      ) : !repo ? (
        <EmptyState title="Repository not found" action={<Button onClick={() => navigate('/discover')}>Browse Discover</Button>} />
      ) : (
        <div className="rr-detail-layout">
          {/* Header Hero Card */}
          <section className="rr-detail-hero">
            <div className="rr-detail-hero-top">
              <div>
                <a
                  href={`https://github.com/${repo.owner}`}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="rr-eyebrow"
                >
                  @{repo.owner} ↗
                </a>
                <h1>{repo.full_name}</h1>
                <p className="rr-detail-desc">{repo.description || 'No description available.'}</p>
              </div>

              <div className="rr-detail-score-box">
                <ScorePill score={repo.final_score} label="AI Score" />
                <span className="rr-muted-copy">Composite index</span>
              </div>
            </div>

            <div className="rr-detail-actions">
              <Button variant={user && repo.is_starred ? 'secondary' : 'primary'} onClick={handleStar}>
                <IconStar size={15} filled={!!user && !!repo.is_starred} />
                {user && repo.is_starred ? 'Watching for issue emails' : 'Star for issue emails'}
              </Button>

              {repo.repo_url && (
                <a
                  href={repo.repo_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="rr-btn rr-btn-outline rr-btn-md"
                >
                  <IconExternal size={15} /> Open on GitHub
                </a>
              )}

              {Object.entries(collections).map(([colName, ids]) => {
                const active = ids.includes(repo.id);
                return (
                  <Button
                    key={colName}
                    variant="outline"
                    onClick={() => toggleCollectionRepo(colName, repo.id)}
                  >
                    <IconFolder size={14} /> {colName} {active ? '✓' : '+'}
                  </Button>
                );
              })}

              <Button variant="ghost" onClick={handleClaim}>
                <IconShield size={14} /> Claim maintainer access
              </Button>
            </div>

            <div className="rr-detail-stats-grid">
              <div className="rr-stat-box">
                <span>Stars</span>
                <strong className="rr-mono"><IconStar size={14} /> {formatCompactNumber(repo.stars)}</strong>
              </div>
              <div className="rr-stat-box">
                <span>Forks</span>
                <strong className="rr-mono"><IconFork size={14} /> {formatCompactNumber(repo.forks)}</strong>
              </div>
              <div className="rr-stat-box">
                <span>Open Issues</span>
                <strong className="rr-mono"><IconIssue size={14} /> {formatCompactNumber(repo.open_issues)}</strong>
              </div>
              <div className="rr-stat-box">
                <span>Contributors</span>
                <strong className="rr-mono"><IconUsers size={14} /> {formatCompactNumber(repo.contributors_count)}</strong>
              </div>
              <div className="rr-stat-box">
                <span>Good First Issues</span>
                <strong className="rr-mono">{formatCompactNumber(repo.good_first_issues_count)}</strong>
              </div>
              <div className="rr-stat-box">
                <span>Last Commit</span>
                <strong className="rr-mono"><IconClock size={14} /> {formatRelativeDate(repo.last_commit)}</strong>
              </div>
            </div>

            <div className="rr-detail-tags">
              <LanguageBadge
                language={repo.language}
                onClick={() => navigate(`/discover?language=${encodeURIComponent(repo.language)}`)}
              />
              {(repo.topics || []).map((t) => (
                <button
                  key={t}
                  type="button"
                  className="rr-topic-chip"
                  onClick={() => navigate(`/discover?topic=${encodeURIComponent(t)}`)}
                >
                  #{t}
                </button>
              ))}
            </div>
          </section>

          {/* Tabs */}
          <div className="rr-tabs-bar" role="tablist">
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'issues'}
              className={`rr-tab-btn ${activeTab === 'issues' ? 'is-active' : ''}`}
              onClick={() => setActiveTab('issues')}
            >
              Recent Issues ({issues.length})
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'readme'}
              className={`rr-tab-btn ${activeTab === 'readme' ? 'is-active' : ''}`}
              onClick={() => setActiveTab('readme')}
            >
              README Preview
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'analytics'}
              className={`rr-tab-btn ${activeTab === 'analytics' ? 'is-active' : ''}`}
              onClick={() => setActiveTab('analytics')}
            >
              Activity &amp; Intelligence
            </button>
          </div>

          {activeTab === 'issues' && (
            <section className="rr-section">
              <div className="rr-section-head">
                <div>
                  <h2>Open Issues (Last 5 Days)</h2>
                  <p className="rr-muted-copy">Expand any issue for an interactive Learn with Bugs guide or ask the AI Mentor.</p>
                </div>
                {openGuideIds.size > 0 && (
                  <Button variant="outline" size="sm" onClick={() => setOpenGuideIds(new Set())}>
                    Collapse all guides
                  </Button>
                )}
              </div>

              {issues.length === 0 ? (
                <EmptyState
                  title="No open issues opened in the last 5 days"
                  description="Star this repository to get notified when new issues appear, or explore GitHub directly."
                />
              ) : (
                <div className="rr-issues-list">
                  {issues.map((issue) => (
                    <article
                      key={issue.id}
                      className="rr-issue-card"
                      ref={(node) => { issueCardRefs.current[issue.id] = node; }}
                    >
                      <div className="rr-issue-head">
                        <div className="rr-issue-title-group">
                          <span className="rr-mono rr-issue-num">#{issue.github_issue_number}</span>
                          <a href={issue.issue_url} target="_blank" rel="noopener noreferrer" className="rr-issue-link">
                            {issue.title}
                          </a>
                        </div>

                        <div className="rr-issue-head-actions">
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => {
                              if (!user) {
                                setAuthModalOpen(true);
                                addToast('Sign in to start an AI mentor chat session.', 'info');
                                return;
                              }
                              setChatIssue(issue);
                            }}
                          >
                            <IconMessage size={14} /> AI Mentor
                          </Button>
                          <Button
                            variant={openGuideIds.has(issue.id) ? 'secondary' : 'primary'}
                            size="sm"
                            aria-expanded={openGuideIds.has(issue.id)}
                            aria-controls={`guide-${issue.id}`}
                            onClick={() => toggleGuide(issue.id)}
                          >
                            {openGuideIds.has(issue.id) ? 'Hide guide ▲' : 'Learn with Bugs ▼'}
                          </Button>
                        </div>
                      </div>

                      <div className="rr-issue-meta">
                        <span className="rr-mono">{issueAge(issue.days_ago)}</span>
                        <span className={`rr-diff-pill diff-${issue.difficulty_label?.toLowerCase()}`}>
                          {issue.difficulty_label} · ~{issue.est_hours}h
                        </span>
                        {(issue.labels || []).map((label) => (
                          <span key={label} className="rr-label-chip">{label}</span>
                        ))}
                      </div>

                      {issue.ai_summary && (
                        <div className="rr-issue-summary">{issue.ai_summary}</div>
                      )}

                      <div className="rr-issue-foot">
                        <Button variant="outline" size="sm" onClick={() => handleSaveIssue(issue)}>
                          {issue.is_saved ? 'Saved ✓' : 'Save issue'}
                        </Button>
                        <Button variant="ghost" size="sm" onClick={() => handleTrackIssue(issue)}>
                          Track in progress
                        </Button>
                      </div>

                      {mountedGuideIds.has(issue.id) && (
                        <div
                          id={`guide-${issue.id}`}
                          className={`issue-guide-panel ${openGuideIds.has(issue.id) ? 'is-open' : ''}`}
                          aria-hidden={!openGuideIds.has(issue.id)}
                        >
                          <div className="issue-guide-panel-inner">
                            <LearnWithBugsGuide
                              issue={issue}
                              structuredGuide={issue.guide_structured}
                              onCollapse={() => collapseGuide(issue.id)}
                            />
                          </div>
                        </div>
                      )}
                    </article>
                  ))}
                </div>
              )}
            </section>
          )}

          {activeTab === 'readme' && (
            <section className="rr-panel rr-readme-panel">
              {repo.readme ? (
                <div className="rr-markdown">
                  <ReactMarkdown remarkPlugins={[remarkGfm]}>{repo.readme}</ReactMarkdown>
                </div>
              ) : (
                <EmptyState
                  title="README content not available"
                  description="The crawler did not store a README for this repository."
                />
              )}
            </section>
          )}

          {activeTab === 'analytics' && (
            <section className="rr-tech-grid">
              <div className="rr-panel">
                <div className="rr-panel-head">
                  <h3>Score Breakdown</h3>
                  <span className="rr-mono">Final: {Number(repo.final_score || 0).toFixed(1)}/100</span>
                </div>
                <div className="rr-score-bars">
                  {metrics.map((m) => (
                    <div key={m.label} className="rr-score-bar-row">
                      <div className="rr-score-bar-head">
                        <span>{m.label}</span>
                        <span className="rr-mono">{m.value.toFixed(1)}</span>
                      </div>
                      <div className="rr-score-track">
                        <div className={`rr-score-fill ${m.cls}`} style={{ width: `${m.value}%` }} />
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              <div className="rr-panel">
                <div className="rr-panel-head">
                  <h3>5-Day Issue Activity</h3>
                  <span className="rr-mono">{issues.length} recent</span>
                </div>
                <BarChart
                  ariaLabel="Issues opened over the last 5 days"
                  items={issueTimeline.map((col) => ({
                    label: col.label,
                    value: col.count,
                    hint: `${col.label}: ${col.count} open issue(s)`,
                  }))}
                />
                <p className="rr-muted-copy rr-note-small">
                  Based on stored open issues (`created_at`) and repository `last_commit`.
                </p>
              </div>
            </section>
          )}

          {/* Related Repositories */}
          {relatedRepos.length > 0 && (
            <section className="rr-section">
              <div className="rr-section-head">
                <div>
                  <div className="rr-section-kicker">SIMILAR STACK</div>
                  <h2>Related Repositories</h2>
                </div>
              </div>
              <div className="rr-grid">
                {relatedRepos.map((rel) => (
                  <RepoCard key={rel.id} repo={rel} compact />
                ))}
              </div>
            </section>
          )}
        </div>
      )}

      <ChatDrawer issue={chatIssue} onClose={() => setChatIssue(null)} />
    </AppShell>
  );
}
