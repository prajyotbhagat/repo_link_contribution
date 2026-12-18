import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  clearCompanionHistory,
  fetchCompanionHistory,
  fetchCompanionProfile,
  sendCompanionChat,
  sendCompanionEvent,
  updateCompanionProfile,
} from '../../api';
import { useAuth } from '../../contexts/auth';
import { useApp } from '../../contexts/app';
import { emitRadarEvent, RADAR_EVENTS, subscribeRadarEvents } from '../../utils/radarEvents';
import RadarSprite from './RadarSprite';
import { IconArrowRight, IconChevronDown, IconRefresh, IconSettings, IconSparkles, IconStar, IconX } from '../ui/Icons';

const PREFS_KEY = 'reporadar:radar-widget-prefs';
const SESSION_MSGS_KEY = 'reporadar:radar-anon-msgs';

const ACHIEVEMENT_DEFINITIONS = [
  { slug: 'first_repo_discovered', name: 'First Repository Discovered', description: 'Explored your first repository with Radar.' },
  { slug: 'first_repo_saved', name: 'First Repository Saved', description: 'Starred or bookmarked a repository.' },
  { slug: 'first_issue_found', name: 'First Issue Found', description: 'Found or saved a beginner-friendly issue.' },
  { slug: 'first_pull_request', name: 'First Pull Request', description: 'Completed an open-source contribution.' },
  { slug: 'open_source_explorer', name: 'Open Source Explorer', description: 'Explored 5+ open-source repositories.' },
  { slug: 'contribution_streak', name: 'Contribution Streak', description: 'Active discovery across 3+ days.' },
];

const QUICK_PROMPTS = [
  'Find beginner-friendly Python AI repos',
  'How do I open my first pull request?',
  'Suggest good first issues for me',
  'Explain this page & what to explore next',
];

function readPrefs() {
  try {
    const raw = localStorage.getItem(PREFS_KEY);
    return raw ? JSON.parse(raw) : {};
  } catch {
    return {};
  }
}

function writePrefs(prefs) {
  try {
    localStorage.setItem(PREFS_KEY, JSON.stringify(prefs));
  } catch {
    // ignore storage errors
  }
}

function reactionForEvent(event) {
  const { type, payload = {} } = event;
  switch (type) {
    case RADAR_EVENTS.VISIT:
      return {
        expression: 'happy',
        bubble: 'Meow! Ready to discover great open-source repos? 🐱',
      };
    case RADAR_EVENTS.LOGIN:
      return {
        expression: 'celebrating',
        bubble: 'Welcome back! Let’s find your next contribution! 🎉',
      };
    case RADAR_EVENTS.SEARCH:
      return {
        expression: 'curious',
        bubble: payload.query
          ? `Sniffing out "${String(payload.query).slice(0, 28)}" repos… 🔍`
          : 'Exploring the open-source galaxy…',
      };
    case RADAR_EVENTS.SEARCH_GFI:
      return {
        expression: 'excited',
        bubble: 'Good First Issues! Ask me if you want help picking one! ✨',
      };
    case RADAR_EVENTS.REPO_OPEN:
      return {
        expression: 'curious',
        bubble: payload.name
          ? `${payload.name}${payload.language ? ` (${payload.language})` : ''} looks interesting! Need a guide?`
          : 'Checking out this repository! 🐱',
      };
    case RADAR_EVENTS.REPO_SAVE:
      return {
        expression: 'love',
        bubble: payload.name ? `Saved ${payload.name}! Purr-fect choice ❤️` : 'Bookmarked! ❤️',
      };
    case RADAR_EVENTS.ISSUE_SAVE:
      return {
        expression: 'happy',
        bubble: 'Nice find! I’m cheering for your fix! 🐾',
      };
    case RADAR_EVENTS.CONTRIBUTION_START:
      return {
        expression: 'excited',
        bubble: 'Awesome! Let’s ship that pull request! Ask me anytime! 🚀',
      };
    case RADAR_EVENTS.CONTRIBUTION_COMPLETE:
      return {
        expression: 'celebrating',
        bubble: 'Woohoo! Contribution completed! You’re a legend! 🏆',
      };
    case RADAR_EVENTS.FEED:
      return {
        expression: 'eating',
        bubble: 'Nom nom nom… Thanks for the kibble! ⚡',
      };
    case RADAR_EVENTS.PLAY:
      return {
        expression: 'running',
        bubble: 'Zoomies! Chasing bugs around the repo! 🐾',
      };
    default:
      return { expression: 'happy', bubble: '' };
  }
}

export default function RadarWidget() {
  const { user } = useAuth();
  const { repos, recentRepos, starredRepos, addToast } = useApp();
  const location = useLocation();
  const navigate = useNavigate();

  const savedPrefs = useMemo(() => readPrefs(), []);
  const [open, setOpen] = useState(false);
  const [minimized, setMinimized] = useState(Boolean(savedPrefs.minimized));
  const [hidden, setHidden] = useState(Boolean(savedPrefs.hidden));
  const [tab, setTab] = useState('chat');
  const [soundMuted, setSoundMuted] = useState(Boolean(savedPrefs.sound_muted));

  const [expression, setExpression] = useState('idle');
  const [bubble, setBubble] = useState('');
  const [messages, setMessages] = useState(() => {
    try {
      const raw = sessionStorage.getItem(SESSION_MSGS_KEY);
      return raw ? JSON.parse(raw) : [];
    } catch {
      return [];
    }
  });
  const [profile, setProfile] = useState(null);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [chatError, setChatError] = useState('');
  const [lastPrompt, setLastPrompt] = useState('');

  const bubbleTimerRef = useRef(null);
  const exprTimerRef = useRef(null);
  const listEndRef = useRef(null);
  const hasGreetedRef = useRef(false);
  const audioContextRef = useRef(null);
  const messageSequenceRef = useRef(0);

  const nextMessageId = useCallback((role) => {
    messageSequenceRef.current += 1;
    return `${role}-${messageSequenceRef.current}`;
  }, []);

  const persistPrefs = useCallback((patch) => {
    const next = { ...readPrefs(), ...patch };
    writePrefs(next);
  }, []);

  // Audio is initiated only from a user gesture; browsers can safely block it
  // without affecting Radar's visual feedback.
  const playPurr = useCallback(() => {
    if (soundMuted) return;
    try {
      const Context = window.AudioContext || window.webkitAudioContext;
      if (!Context) return;
      const context = audioContextRef.current || new Context();
      audioContextRef.current = context;
      if (context.state === 'suspended') context.resume().catch(() => {});
      const gain = context.createGain();
      gain.gain.setValueAtTime(0.0001, context.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.025, context.currentTime + 0.08);
      gain.gain.exponentialRampToValueAtTime(0.0001, context.currentTime + 0.7);
      const oscillator = context.createOscillator();
      oscillator.type = 'sine';
      oscillator.frequency.setValueAtTime(34, context.currentTime);
      oscillator.frequency.linearRampToValueAtTime(42, context.currentTime + 0.35);
      oscillator.connect(gain).connect(context.destination);
      oscillator.start();
      oscillator.stop(context.currentTime + 0.72);
    } catch {
      // Sound is an optional enhancement.
    }
  }, [soundMuted]);

  const showReaction = useCallback((nextExpr, nextBubble, duration = 4800) => {
    setExpression(nextExpr || 'happy');
    if (nextBubble) setBubble(nextBubble);
    if (bubbleTimerRef.current) clearTimeout(bubbleTimerRef.current);
    if (exprTimerRef.current) clearTimeout(exprTimerRef.current);
    if (nextBubble) {
      bubbleTimerRef.current = setTimeout(() => setBubble(''), duration);
    }
    if (nextExpr !== 'sleeping' && nextExpr !== 'idle') {
      exprTimerRef.current = setTimeout(() => setExpression('idle'), Math.max(duration, 3200));
    }
  }, []);

  // Load authenticated companion profile & chat history
  useEffect(() => {
    if (!user) {
      // Deferring prevents a synchronous cascading render while clearing
      // account-bound state after logout.
      const clearProfile = window.setTimeout(() => setProfile(null), 0);
      return () => window.clearTimeout(clearProfile);
    }
    let active = true;
    Promise.all([
      fetchCompanionProfile().catch(() => null),
      fetchCompanionHistory().catch(() => null),
    ]).then(([prof, hist]) => {
      if (!active) return;
      if (prof) {
        setProfile(prof);
        if (prof.widget_preferences) {
          if (typeof prof.widget_preferences.collapsed === 'boolean') {
            setMinimized(prof.widget_preferences.collapsed);
          }
          if (typeof prof.widget_preferences.hidden === 'boolean') {
            setHidden(prof.widget_preferences.hidden);
          }
          if (typeof prof.widget_preferences.sound_muted === 'boolean') {
            setSoundMuted(prof.widget_preferences.sound_muted);
          }
        }
      }
      if (hist && Array.isArray(hist.messages) && hist.messages.length > 0) {
        setMessages(hist.messages);
      }
    });
    return () => {
      active = false;
    };
  }, [user]);

  // Persist guest messages in sessionStorage for session continuity
  useEffect(() => {
    if (!user) {
      try {
        sessionStorage.setItem(SESSION_MSGS_KEY, JSON.stringify(messages.slice(-20)));
      } catch {
        // ignore
      }
    }
  }, [messages, user]);

  // Scroll chat to newest message
  useEffect(() => {
    if (open && tab === 'chat') {
      listEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
    }
  }, [messages, open, tab, sending]);

  // Initial welcome reaction (once per session)
  useEffect(() => {
    if (hasGreetedRef.current || hidden) return;
    hasGreetedRef.current = true;
    const t = setTimeout(() => {
      const greetings = [
        'Purrrrr... Hey there! Welcome back! 🐾',
        'Meow! Ready to discover something awesome?',
        'Prrrr... Let’s find your next open-source project!',
        'Hey human! What are we building today?',
        'Purr... Need help finding a good first issue?',
      ];
      showReaction('happy', greetings[Math.floor(Math.random() * greetings.length)], 6500);
      emitRadarEvent(RADAR_EVENTS.VISIT, { page: location.pathname });
    }, 900);
    return () => clearTimeout(t);
  }, [hidden, location.pathname, showReaction]);

  // Subscribe to centralized Radar event bus
  useEffect(() => {
    const unsub = subscribeRadarEvents((event) => {
      const localReaction = reactionForEvent(event);
      showReaction(localReaction.expression, localReaction.bubble);

      // Persist meaningful progression events when authenticated (never for trivial visit pings)
      if (user && event.type !== RADAR_EVENTS.VISIT) {
        sendCompanionEvent({
          event_type: event.type,
          target_id: String(event.payload?.targetId || ''),
          metadata: { page: location.pathname, ...(event.payload || {}) },
        })
          .then((res) => {
            if (res?.profile) setProfile(res.profile);
            if (Array.isArray(res?.newly_earned_achievements) && res.newly_earned_achievements.length > 0) {
              const badge = res.newly_earned_achievements[0];
              showReaction('celebrating', `Achievement unlocked: ${badge.name}! 🏆`, 6000);
              addToast(`Radar Achievement: ${badge.name}`, 'success');
            }
          })
          .catch(() => {});
      }
    });
    return unsub;
  }, [user, location.pathname, showReaction, addToast]);

  // Inactivity detector -> Radar naps after 75s without interaction
  useEffect(() => {
    let idleTimer = null;
    const resetIdle = () => {
      if (idleTimer) clearTimeout(idleTimer);
      setExpression((cur) => (cur === 'sleeping' ? 'idle' : cur));
      idleTimer = setTimeout(() => {
        if (!open && !sending) {
          setExpression('sleeping');
        }
      }, 75000);
    };
    resetIdle();
    const events = ['pointerdown', 'keydown', 'scroll'];
    events.forEach((ev) => window.addEventListener(ev, resetIdle, { passive: true }));
    return () => {
      if (idleTimer) clearTimeout(idleTimer);
      events.forEach((ev) => window.removeEventListener(ev, resetIdle));
    };
  }, [open, sending]);

  // Build authorized application context for AI backend
  const buildContext = useCallback(() => {
    const repoMatch = location.pathname.match(/^\/repo\/(\d+)/);
    let currentRepo = null;
    if (repoMatch) {
      const repoId = Number(repoMatch[1]);
      const found = repos.find((r) => r.id === repoId) || recentRepos.find((r) => r.id === repoId);
      if (found) {
        currentRepo = {
          id: found.id,
          full_name: found.full_name,
          language: found.language,
          stars: found.stars,
          description: (found.description || '').slice(0, 220),
        };
      }
    }
    return {
      page: location.pathname || '/',
      current_repo: currentRepo,
      recent_repos: recentRepos.slice(0, 4).map((r) => r.full_name),
      saved_repos_count: starredRepos.length,
      languages: Array.from(new Set(recentRepos.map((r) => r.language).filter(Boolean))).slice(0, 5),
    };
  }, [location.pathname, repos, recentRepos, starredRepos.length]);

  const sendMessage = async (textOverride) => {
    const clean = (textOverride !== undefined ? textOverride : input).trim();
    if (!clean || sending) return;

    setChatError('');
    setLastPrompt(clean);
    if (textOverride === undefined) setInput('');

    const userMsg = { id: nextMessageId('u'), role: 'user', content: clean };
    setMessages((prev) => [...prev, userMsg]);
    setSending(true);
    setExpression('thinking');

    try {
      const compactHistory = messages.slice(-6).map((m) => ({ role: m.role, content: m.content }));
      const res = await sendCompanionChat({
        message: clean,
        context: buildContext(),
        history: user ? [] : compactHistory,
      });
      const assistantMsg = {
        id: nextMessageId('a'),
        role: 'assistant',
        content: res.message,
        mood: res.mood,
        expression: res.expression,
        suggestions: res.suggestions || [],
        actions: res.actions || [],
      };
      setMessages((prev) => [...prev, assistantMsg]);
      if (res.profile) setProfile(res.profile);
      showReaction(res.expression || res.mood || 'happy', '');
    } catch (err) {
      setChatError(err.message || 'Radar could not reach the AI service.');
      setExpression('sad');
    } finally {
      setSending(false);
    }
  };

  const handleClearHistory = async () => {
    try {
      if (user) await clearCompanionHistory();
      setMessages([]);
      sessionStorage.removeItem(SESSION_MSGS_KEY);
      addToast('Radar conversation history cleared.', 'info');
    } catch (err) {
      addToast(err.message, 'error');
    }
  };

  const togglePersonalization = async () => {
    if (!user || !profile) return;
    const nextVal = !profile.personalization_enabled;
    try {
      const updated = await updateCompanionProfile({ personalization_enabled: nextVal });
      setProfile(updated);
      addToast(
        nextVal ? 'Radar personalization enabled.' : 'Radar personalization disabled.',
        'info'
      );
    } catch (err) {
      addToast(err.message, 'error');
    }
  };

  const toggleHidden = (nextHidden) => {
    setHidden(nextHidden);
    if (nextHidden) setOpen(false);
    persistPrefs({ hidden: nextHidden });
    if (user) {
      updateCompanionProfile({ widget_preferences: { hidden: nextHidden } }).catch(() => {});
    }
  };

  const toggleMinimized = (nextMin) => {
    setMinimized(nextMin);
    if (nextMin) setOpen(false);
    persistPrefs({ minimized: nextMin });
    if (user) {
      updateCompanionProfile({ widget_preferences: { collapsed: nextMin } }).catch(() => {});
    }
  };

  // When hidden, render a tiny unobtrusive pet-house launcher at bottom-right
  if (hidden) {
    return (
      <button
        type="button"
        className="rr-radar-reopen-btn"
        onClick={() => toggleHidden(false)}
        title="Wake up Radar companion"
        aria-label="Open Radar companion"
      >
        <img src="/radar/pet-house.png" alt="" width={28} height={28} loading="lazy" />
        <span>Radar</span>
      </button>
    );
  }

  const earnedSlugs = new Set((profile?.achievements || []).map((a) => a.slug));

  return (
    <div className="rr-radar-root">
      {/* Expanded Chat & Companion Drawer */}
      {open && (
        <section
          className="rr-radar-panel"
          role="dialog"
          aria-label="Radar AI Coding Companion"
        >
          <header className="rr-radar-panel-head">
            <div className="rr-radar-head-id">
              <RadarSprite expression={expression} size={42} />
              <div>
                <div className="rr-radar-title-row">
                  <strong>Radar</strong>
                  <span className="rr-radar-lvl-badge">
                    Lv.{profile?.level || 1}
                  </span>
                </div>
                <small>Octocat AI Companion</small>
              </div>
            </div>

            <div className="rr-radar-head-actions">
              <button
                type="button"
                className={`rr-icon-btn ${tab === 'stats' ? 'is-active' : ''}`}
                onClick={() => setTab((t) => (t === 'stats' ? 'chat' : 'stats'))}
                title="Stats & Achievements"
                aria-label="Toggle stats and achievements"
              >
                <IconSparkles size={15} />
              </button>
              <button
                type="button"
                className={`rr-icon-btn ${tab === 'settings' ? 'is-active' : ''}`}
                onClick={() => setTab((t) => (t === 'settings' ? 'chat' : 'settings'))}
                title="Companion settings"
                aria-label="Toggle companion settings"
              >
                <IconSettings size={15} />
              </button>
              <button
                type="button"
                className="rr-icon-btn"
                onClick={() => setOpen(false)}
                title="Minimize chat"
                aria-label="Minimize Radar chat"
              >
                <IconChevronDown size={16} />
              </button>
              <button
                type="button"
                className="rr-icon-btn"
                onClick={() => toggleHidden(true)}
                title="Hide Radar into pet house"
                aria-label="Hide Radar"
              >
                <IconX size={15} />
              </button>
            </div>
          </header>

          {/* Compact Care / Mood Bar */}
          <div className="rr-radar-care-strip">
            <div className="rr-radar-care-meters">
              <span>HP {profile?.happiness ?? 85}%</span>
              <span>Energy {profile?.energy ?? 90}%</span>
              {profile && <span className="rr-mono">{profile.xp}/{profile.next_level_xp} XP</span>}
            </div>
            <div className="rr-radar-care-btns">
              <button
                type="button"
                className="rr-radar-mini-btn"
                onClick={() => emitRadarEvent(RADAR_EVENTS.FEED)}
                title="Feed Radar"
              >
                🍪 Feed
              </button>
              <button
                type="button"
                className="rr-radar-mini-btn"
                onClick={() => emitRadarEvent(RADAR_EVENTS.PLAY)}
                title="Play with Radar"
              >
                🧶 Play
              </button>
            </div>
          </div>

          {tab === 'chat' && (
            <>
              <div className="rr-radar-messages">
                {messages.length === 0 && (
                  <div className="rr-radar-welcome">
                    <RadarSprite expression="happy" size={72} />
                    <p>
                      Hi! I’m <strong>Radar</strong> 🐱 Ask me to find repositories, explain PRs, or locate beginner-friendly issues!
                    </p>
                    <div className="rr-radar-quick-prompts">
                      {QUICK_PROMPTS.map((q) => (
                        <button key={q} type="button" onClick={() => sendMessage(q)}>
                          {q}
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                {messages.map((m) => (
                  <div key={m.id} className={`rr-radar-msg role-${m.role}`}>
                    <div className="rr-radar-msg-bubble">
                      {m.role === 'assistant' ? (
                        <div className="rr-markdown">
                          <ReactMarkdown remarkPlugins={[remarkGfm]}>{m.content}</ReactMarkdown>
                        </div>
                      ) : (
                        <span>{m.content}</span>
                      )}
                    </div>

                    {Array.isArray(m.suggestions) && m.suggestions.length > 0 && (
                      <div className="rr-radar-suggestions">
                        {m.suggestions.map((repo) => (
                          <button
                            key={repo.id}
                            type="button"
                            className="rr-radar-repo-chip"
                            onClick={() => navigate(`/repo/${repo.id}`)}
                          >
                            <div className="rr-radar-repo-top">
                              <strong>{repo.full_name}</strong>
                              <span className="rr-mono"><IconStar size={11} /> {repo.stars}</span>
                            </div>
                            <small>{repo.language} · {repo.good_first_issues_count || 0} good first issues</small>
                          </button>
                        ))}
                      </div>
                    )}

                    {Array.isArray(m.actions) && m.actions.length > 0 && (
                      <div className="rr-radar-actions-row">
                        {m.actions.map((act) => (
                          <button
                            key={act.to}
                            type="button"
                            className="rr-quick-chip is-cyan"
                            onClick={() => navigate(act.to)}
                          >
                            {act.label} <IconArrowRight size={11} />
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                ))}

                {sending && (
                  <div className="rr-radar-msg role-assistant">
                    <div className="rr-radar-typing" aria-label="Radar is thinking">
                      <span /><span /><span />
                    </div>
                  </div>
                )}

                {chatError && (
                  <div className="rr-radar-error">
                    <span>{chatError}</span>
                    {lastPrompt && (
                      <button type="button" onClick={() => sendMessage(lastPrompt)}>
                        <IconRefresh size={12} /> Retry
                      </button>
                    )}
                  </div>
                )}
                <div ref={listEndRef} />
              </div>

              <form
                className="rr-radar-input-bar"
                onSubmit={(e) => {
                  e.preventDefault();
                  sendMessage();
                }}
              >
                <input
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  placeholder="Ask Radar about repos, issues, or PRs…"
                  aria-label="Message Radar"
                  maxLength={1500}
                />
                <button type="submit" className="rr-btn rr-btn-primary rr-btn-sm" disabled={sending || !input.trim()}>
                  Send
                </button>
              </form>
            </>
          )}

          {tab === 'stats' && (
            <div className="rr-radar-subpanel">
              {!user ? (
                <p className="rr-muted-copy">Sign in to save Radar XP, levels, streaks, and achievement badges across sessions.</p>
              ) : (
                <>
                  <div className="rr-radar-stats-grid">
                    <div><small>Level</small><strong className="rr-mono">{profile?.level || 1}</strong></div>
                    <div><small>XP</small><strong className="rr-mono">{profile?.xp || 0}</strong></div>
                    <div><small>Streak</small><strong className="rr-mono">{profile?.streak_days || 0}d</strong></div>
                    <div><small>Repos</small><strong className="rr-mono">{profile?.milestones?.repos_discovered || 0}</strong></div>
                  </div>
                  <h3>Achievements ({earnedSlugs.size} / {ACHIEVEMENT_DEFINITIONS.length})</h3>
                  <div className="rr-radar-badges">
                    {ACHIEVEMENT_DEFINITIONS.map((b) => {
                      const unlocked = earnedSlugs.has(b.slug);
                      return (
                        <div key={b.slug} className={`rr-radar-badge ${unlocked ? 'is-unlocked' : 'is-locked'}`}>
                          <strong>{unlocked ? '🏆 ' : '🔒 '}{b.name}</strong>
                          <small>{b.description}</small>
                        </div>
                      );
                    })}
                  </div>
                </>
              )}
            </div>
          )}

          {tab === 'settings' && (
            <div className="rr-radar-subpanel">
              <h3>Companion Preferences</h3>
              <p className="rr-muted-copy">
                Radar remembers your preferred languages and conversation context only when signed in and personalization is enabled.
              </p>
              {user && profile && (
                <label className="rr-radar-toggle">
                  <input
                    type="checkbox"
                    checked={Boolean(profile.personalization_enabled)}
                    onChange={togglePersonalization}
                  />
                  <span>Enable AI memory &amp; personalization</span>
                </label>
              )}
              <div className="rr-radar-settings-actions">
                <button type="button" className="rr-btn rr-btn-outline rr-btn-sm" onClick={handleClearHistory}>
                  Clear chat history
                </button>
              </div>
            </div>
          )}
        </section>
      )}

      {/* Speech Bubble + Draggable Floating Octocat Character */}
      {!open && (
        <div className="rr-radar-launcher-wrap">
          {bubble && !minimized && (
            <div className="rr-radar-bubble" role="status">
              <span>{bubble}</span>
              <button
                type="button"
                aria-label="Dismiss speech bubble"
                onClick={(e) => {
                  e.stopPropagation();
                  setBubble('');
                }}
              >
                ×
              </button>
            </div>
          )}

          {minimized ? (
            <div className="rr-radar-dock-pill">
              <button
                type="button"
                className="rr-radar-dock-main"
                onClick={() => {
                  toggleMinimized(false);
                  setOpen(true);
                }}
              >
                <RadarSprite expression={expression} size={28} />
                <span>Radar</span>
              </button>
              <button
                type="button"
                className="rr-icon-btn"
                aria-label="Hide Radar"
                onClick={() => toggleHidden(true)}
              >
                <IconX size={13} />
              </button>
            </div>
          ) : (
            <div className="rr-radar-pet-dock">
              <button
                type="button"
                className="rr-radar-pet-btn"
                onClick={() => {
                  setOpen(true);
                  setExpression('happy');
                  playPurr();
                }}
                aria-label="Chat with Radar Octocat"
                title="Click to chat with Radar"
              >
                <RadarSprite expression={expression} size={74} />
              </button>
              <div className="rr-radar-pet-controls">
                <button
                  type="button"
                  aria-label="Collapse Radar"
                  title="Collapse"
                  onClick={() => toggleMinimized(true)}
                >
                  −
                </button>
                <button
                  type="button"
                  aria-label="Hide Radar"
                  title="Send to pet house"
                  onClick={() => toggleHidden(true)}
                >
                  ×
                </button>
                <button
                  type="button"
                  aria-label={soundMuted ? 'Enable Radar sounds' : 'Mute Radar sounds'}
                  title={soundMuted ? 'Enable sounds' : 'Mute sounds'}
                  onClick={() => {
                    const next = !soundMuted;
                    setSoundMuted(next);
                    persistPrefs({ sound_muted: next });
                    if (user) updateCompanionProfile({ widget_preferences: { sound_muted: next } }).catch(() => {});
                  }}
                >
                  {soundMuted ? '🔇' : '🔊'}
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
