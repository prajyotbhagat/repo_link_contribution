import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { fetchGitHubProfile, fetchProfile, updateProfile } from '../api';
import { useAuth } from '../contexts/auth';
import { useApp } from '../contexts/app';
import AppShell from '../components/ui/AppShell';
import { Button, EmptyState } from '../components/ui/Primitives';

const SUGGESTED_SKILLS = [
  'Python',
  'JavaScript',
  'TypeScript',
  'React',
  'Django',
  'Go',
  'Rust',
  'Testing',
  'Documentation',
  'Data science',
  'DevOps',
];

export default function Onboarding() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const { setAuthModalOpen, addToast } = useApp();

  const [step, setStep] = useState(1);
  const [skills, setSkills] = useState([]);
  const [level, setLevel] = useState(2);
  const [hours, setHours] = useState(4);
  const [interests, setInterests] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!user) return;
    fetchProfile()
      .then((p) => {
        if (Array.isArray(p.skills)) setSkills(p.skills);
        if (p.level) setLevel(p.level);
        if (p.hours_per_week) setHours(p.hours_per_week);
        if (p.interests_text) setInterests(p.interests_text);
      })
      .catch(() => {});
  }, [user]);

  const toggle = (skill) =>
    setSkills((items) =>
      items.includes(skill) ? items.filter((x) => x !== skill) : [...items, skill]
    );

  const save = async () => {
    if (!user) {
      setAuthModalOpen(true);
      return;
    }
    setSaving(true);
    setError('');
    try {
      await updateProfile({
        skills,
        level,
        hours_per_week: hours,
        interests_text: interests,
      });
      addToast('Profile updated. Personalizing matches…', 'success');
      navigate('/recommendations');
    } catch (e) {
      setError(e.message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <AppShell
      title="Contributor Profile & Skills"
      subtitle="Calibrate your skills, pace, and interests so RepoRadar surfaces issues worth tackling."
    >
      {!user ? (
        <EmptyState
          title="Sign in to save your contributor profile"
          description="Your skills and weekly availability power personalized open-source issue recommendations."
          action={<Button onClick={() => setAuthModalOpen(true)}>Sign in</Button>}
        />
      ) : (
        <div className="rr-panel rr-onboarding-card">
          <div className="rr-stepper" aria-label={`Step ${step} of 3`}>
            <button type="button" className={step >= 1 ? 'active' : ''} onClick={() => setStep(1)}>1. Skills</button>
            <span className="rr-step-line" />
            <button type="button" className={step >= 2 ? 'active' : ''} onClick={() => setStep(2)}>2. Pace</button>
            <span className="rr-step-line" />
            <button type="button" className={step >= 3 ? 'active' : ''} onClick={() => setStep(3)}>3. Interests</button>
          </div>

          {step === 1 && (
            <section className="rr-onboard-step">
              <p className="rr-eyebrow">STEP 1 OF 3</p>
              <h2>What do you want to build with?</h2>
              <p className="rr-muted-copy">Pick technologies you know or want to practice.</p>
              <div className="rr-chip-row">
                {SUGGESTED_SKILLS.map((skill) => {
                  const selected = skills.includes(skill);
                  return (
                    <button
                      type="button"
                      key={skill}
                      className={`rr-toggle-chip ${selected ? 'is-active' : ''}`}
                      onClick={() => toggle(skill)}
                    >
                      {selected ? '✓ ' : ''}{skill}
                    </button>
                  );
                })}
              </div>
              <button
                type="button"
                className="rr-text-btn"
                onClick={async () => {
                  setError('');
                  try {
                    const prof = await fetchGitHubProfile();
                    if (!prof.connected) {
                      setError('Connect your GitHub account on the Reputation page first, or select skills manually above.');
                      return;
                    }
                    const langs = Object.keys(prof.reputation?.language_xp || {});
                    if (!langs.length) {
                      addToast('No verified GitHub languages synced yet; run Sync GitHub or pick skills above.', 'info');
                      return;
                    }
                    setSkills((prev) => Array.from(new Set([...prev, ...langs])));
                    addToast(`Imported ${langs.length} language(s) from GitHub reputation.`, 'success');
                  } catch (e) {
                    setError(e.message || 'Could not import GitHub languages.');
                  }
                }}
              >
                Import from GitHub languages
              </button>
            </section>
          )}

          {step === 2 && (
            <section className="rr-onboard-step">
              <p className="rr-eyebrow">STEP 2 OF 3</p>
              <h2>Set your pace</h2>
              <div className="rr-form-stack">
                <label className="rr-field">
                  <span>Experience level: <strong className="rr-mono">{level}/5</strong></span>
                  <input
                    aria-label="Experience level"
                    type="range"
                    min="1"
                    max="5"
                    value={level}
                    onChange={(e) => setLevel(Number(e.target.value))}
                  />
                </label>
                <label className="rr-field">
                  <span>Hours available per week</span>
                  <input
                    aria-label="Hours per week"
                    type="number"
                    min="1"
                    max="80"
                    value={hours}
                    onChange={(e) => setHours(Number(e.target.value))}
                  />
                </label>
              </div>
            </section>
          )}

          {step === 3 && (
            <section className="rr-onboard-step">
              <p className="rr-eyebrow">STEP 3 OF 3</p>
              <h2>What interests you?</h2>
              <label className="rr-field">
                <span>Domains or problem spaces</span>
                <textarea
                  rows={4}
                  value={interests}
                  onChange={(e) => setInterests(e.target.value)}
                  placeholder="For example: developer tools, CLI utilities, data visualization, API performance, accessibility…"
                />
              </label>
            </section>
          )}

          {error && <div className="rr-form-error">{error}</div>}

          <div className="rr-onboard-actions">
            {step > 1 && (
              <Button variant="outline" onClick={() => setStep(step - 1)}>
                Back
              </Button>
            )}
            {step < 3 ? (
              <Button onClick={() => setStep(step + 1)}>Continue</Button>
            ) : (
              <>
                <Button variant="outline" onClick={() => navigate('/recommendations')}>
                  Skip for now
                </Button>
                <Button onClick={save} disabled={saving}>
                  {saving ? 'Saving…' : 'Save & find issues'}
                </Button>
              </>
            )}
          </div>
        </div>
      )}
    </AppShell>
  );
}
