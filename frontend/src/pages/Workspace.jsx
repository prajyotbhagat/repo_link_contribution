import { useEffect, useState } from 'react';
import {
  fetchContributions,
  fetchMatches,
  fetchProfile,
  trackContribution,
  updateContribution,
  updateProfile,
} from '../api';
import { useAuth } from '../contexts/auth';
import { useApp } from '../contexts/app';
import AppShell from '../components/ui/AppShell';
import { Button, EmptyState, ErrorState } from '../components/ui/Primitives';
import { emitRadarEvent, RADAR_EVENTS } from '../utils/radarEvents';

export default function Workspace() {
  const { user } = useAuth();
  const { setAuthModalOpen, addToast, syncSnapshot } = useApp();

  const [interestsText, setInterestsText] = useState('');
  const [skills, setSkills] = useState('');
  const [matches, setMatches] = useState([]);
  const [contributions, setContributions] = useState([]);
  const [error, setError] = useState('');

  const load = () => {
    if (!user) return;
    Promise.all([fetchProfile(), fetchMatches({ limit: 12 }), fetchContributions()])
      .then(([p, m, c]) => {
        setError('');
        setInterestsText(p.interests_text || '');
        setSkills((p.skills || []).join(', '));
        setMatches(m.results || []);
        setContributions(c.contributions || []);
      })
      .catch((e) => setError(e.message));
  };

  useEffect(() => {
    if (!user) return undefined;
    let active = true;
    Promise.all([fetchProfile(), fetchMatches({ limit: 12 }), fetchContributions()])
      .then(([p, m, c]) => {
        if (!active) return;
        setError('');
        setInterestsText(p.interests_text || '');
        setSkills((p.skills || []).join(', '));
        setMatches(m.results || []);
        setContributions(c.contributions || []);
      })
      .catch((e) => {
        if (active) setError(e.message);
      });
    return () => { active = false; };
  }, [user]);

  const save = async () => {
    try {
      await updateProfile({
        skills: skills.split(',').map((x) => x.trim()).filter(Boolean),
        interests_text: interestsText,
      });
      addToast('Skills saved and profile embedding queued.', 'success');
      load();
    } catch (e) {
      addToast(e.message, 'error');
    }
  };

  const add = async (issue) => {
    try {
      await trackContribution({ issue_id: issue.id, status: 'planned' });
      emitRadarEvent(RADAR_EVENTS.CONTRIBUTION_START, { targetId: String(issue.id) });
      addToast('Added to contribution history.', 'success');
      load();
    } catch (e) {
      addToast(e.message, 'error');
    }
  };

  const setStatus = async (id, status) => {
    try {
      await updateContribution(id, { status });
      if (status === 'in_progress') {
        emitRadarEvent(RADAR_EVENTS.CONTRIBUTION_START, { targetId: String(id) });
      } else if (status === 'merged' || status === 'submitted') {
        emitRadarEvent(RADAR_EVENTS.CONTRIBUTION_COMPLETE, { targetId: String(id) });
      }
      addToast(`Updated contribution status to ${status.replace('_', ' ')}.`, 'success');
      load();
    } catch (e) {
      addToast(e.message, 'error');
    }
  };

  return (
    <AppShell
      title="Contribution Workspace"
      subtitle="Refine your contributor profile, queue matched issues, and manage active pull requests."
    >
      {!user ? (
        <EmptyState
          title="Sign in to access your contribution workspace"
          action={<Button onClick={() => setAuthModalOpen(true)}>Sign in</Button>}
        />
      ) : (
        <div className="rr-workspace-stack">
          {error && <ErrorState message={error} onRetry={load} />}

          <section className="rr-panel">
            <h2>Your Skills &amp; Interests</h2>
            <p className="rr-muted-copy">Comma-separated skills used to match open issues.</p>
            <div className="rr-form-stack">
              <label className="rr-field">
                <span>Skills</span>
                <input
                  value={skills}
                  onChange={(e) => setSkills(e.target.value)}
                  placeholder="Python, React, TypeScript, testing"
                />
              </label>
              <label className="rr-field">
                <span>Learning goals &amp; interests</span>
                <textarea
                  rows={3}
                  value={interestsText}
                  onChange={(e) => setInterestsText(e.target.value)}
                  placeholder="What do you want to learn or build?"
                />
              </label>
              <div>
                <Button onClick={save}>Save profile</Button>
              </div>
            </div>
          </section>

          <section className="rr-panel">
            <h2>Top Matched Issues ({matches.length})</h2>
            {matches.length ? (
              <div className="rr-tracker-list">
                {matches.map((item) => (
                  <div className="rr-tracker-item" key={item.issue.id}>
                    <div>
                      <p className="rr-mono rr-muted-copy">
                        {item.repo.full_name} · #{item.issue.github_issue_number}
                      </p>
                      <h3>{item.issue.title}</h3>
                      <span className="rr-mono rr-muted-copy">
                        {item.issue.difficulty_label} · {item.match}% match
                      </span>
                    </div>
                    <Button size="sm" onClick={() => add(item.issue)}>Track</Button>
                  </div>
                ))}
              </div>
            ) : (
              <p className="rr-muted-copy">Add skills above to see matching open issues.</p>
            )}
          </section>

          <section className="rr-panel">
            <h2>My Contributions ({contributions.length})</h2>
            {syncSnapshot?.recent_contributions?.length > 0 && (
              <div style={{ marginBottom: '1rem' }}>
                <small className="rr-muted-copy">Verified GitHub Activity (auto-synced)</small>
                <div className="rr-tracker-list" style={{ marginTop: '0.4rem' }}>
                  {syncSnapshot.recent_contributions.map((gh) => (
                    <a
                      key={gh.id}
                      href={gh.github_url || `https://github.com/${gh.repository_full_name}`}
                      target="_blank"
                      rel="noreferrer"
                      className="rr-tracker-item"
                    >
                      <div>
                        <p className="rr-mono rr-muted-copy">
                          {gh.repository_full_name} · {gh.contribution_type.replaceAll('_', ' ')} · {gh.verification_status}
                        </p>
                        <h3>{gh.title}</h3>
                      </div>
                      <span className="rr-mono rr-xp-delta">
                        {gh.points_earned > 0 ? `+${gh.points_earned} XP` : gh.verification_status}
                      </span>
                    </a>
                  ))}
                </div>
              </div>
            )}
            {contributions.length ? (
              <div className="rr-tracker-list">
                {contributions.map((c) => (
                  <div className="rr-tracker-item" key={c.id}>
                    <div>
                      <p className="rr-mono rr-muted-copy">
                        {c.issue.repository_name} · {c.status.replace('_', ' ')}
                      </p>
                      <h3>{c.issue.title}</h3>
                    </div>
                    <select
                      className="rr-native-select"
                      value={c.status}
                      onChange={(e) => setStatus(c.id, e.target.value)}
                      aria-label={`Status for ${c.issue.title}`}
                    >
                      {['planned', 'in_progress', 'submitted', 'merged', 'abandoned'].map((s) => (
                        <option key={s} value={s}>{s.replace('_', ' ')}</option>
                      ))}
                    </select>
                  </div>
                ))}
              </div>
            ) : (
              <p className="rr-muted-copy">Track an issue to build your contribution history.</p>
            )}
          </section>
        </div>
      )}
    </AppShell>
  );
}
