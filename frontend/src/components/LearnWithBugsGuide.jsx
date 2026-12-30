import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  fetchGuideProgress,
  fetchStructuredGuide,
  sendIssueFeedback,
  updateGuideStepProgress,
} from '../api';
import { useAuth } from '../contexts/auth';
import { useApp } from '../contexts/app';
import { PrismLight as SyntaxHighlighter } from 'react-syntax-highlighter';
import { oneDark } from 'react-syntax-highlighter/dist/esm/styles/prism';
import python from 'react-syntax-highlighter/dist/esm/languages/prism/python';
import javascript from 'react-syntax-highlighter/dist/esm/languages/prism/javascript';
import typescript from 'react-syntax-highlighter/dist/esm/languages/prism/typescript';
import bash from 'react-syntax-highlighter/dist/esm/languages/prism/bash';
import json from 'react-syntax-highlighter/dist/esm/languages/prism/json';

SyntaxHighlighter.registerLanguage('python', python);
SyntaxHighlighter.registerLanguage('javascript', javascript);
SyntaxHighlighter.registerLanguage('typescript', typescript);
SyntaxHighlighter.registerLanguage('bash', bash);
SyntaxHighlighter.registerLanguage('json', json);

function parseGuide(value) {
  if (!value) return null;
  const parsed = typeof value === 'string' ? (() => { try { return JSON.parse(value); } catch { return null; } })() : value;
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return null;
  const text = ['title', 'hook', 'bug_in_plain_english'];
  const lists = ['you_will_learn', 'concepts', 'where_to_look', 'steps'];
  return text.every((key) => typeof parsed[key] === 'string' && parsed[key].trim()) && lists.every((key) => Array.isArray(parsed[key]) && parsed[key].length) ? parsed : null;
}

function CodeBlock({ code = '', language = 'text' }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => { await navigator.clipboard.writeText(code); setCopied(true); setTimeout(() => setCopied(false), 1200); };
  return <div className="guide-code"><div><span>{language}</span><button onClick={copy}>{copied ? 'Copied' : 'Copy'}</button></div><SyntaxHighlighter language={language} style={oneDark} customStyle={{ margin: 0, background: 'transparent' }}>{code}</SyntaxHighlighter></div>;
}

function Checklist({ items, checkable = false }) {
  const [done, setDone] = useState({});
  return <ul className="guide-checklist">{(items || []).map((item, index) => <li key={`${item}-${index}`}>{checkable ? <label><input type="checkbox" checked={!!done[index]} onChange={() => setDone({ ...done, [index]: !done[index] })}/><span>{item}</span></label> : <><span aria-hidden="true">✓</span>{item}</>}</li>)}</ul>;
}

function cleanPrItem(item) { return String(item || '').replace(/^[✅☐☑✓✔•\-\s]+/, ''); }

export default function LearnWithBugsGuide({ issue, structuredGuide, onCollapse }) {
  const { user } = useAuth();
  const { syncVersion } = useApp();
  const initialGuide = useMemo(() => parseGuide(structuredGuide), [structuredGuide]);
  const [loadedGuide, setLoadedGuide] = useState(null);
  const [loadState, setLoadState] = useState(initialGuide ? 'ready' : 'loading');
  const [attempt, setAttempt] = useState(0);
  const [doneSteps, setDoneSteps] = useState(() => { try { return JSON.parse(localStorage.getItem(`reporadar:guide-progress:${issue.id}`) || '{}'); } catch { return {}; } });
  const [serverProgress, setServerProgress] = useState(null);
  const [hints, setHints] = useState({});
  const [outline, setOutline] = useState(false);
  const [feedback, setFeedback] = useState('');
  const storageKey = `reporadar:guide-progress:${issue.id}`;
  const data = initialGuide || loadedGuide;

  useEffect(() => {
    if (initialGuide) return undefined;
    let active = true;
    fetchStructuredGuide(issue.id, attempt > 0).then((response) => {
      const valid = parseGuide(response.guide_structured);
      if (!valid) throw new Error('The generated guide was incomplete.');
      if (active) { setLoadedGuide(valid); setLoadState('ready'); }
    }).catch(() => { if (active) setLoadState('error'); });
    return () => { active = false; };
  }, [attempt, initialGuide, issue.id]);

  const loadServerProgress = useCallback(() => {
    if (!user || !data) return undefined;
    let active = true;
    fetchGuideProgress(issue.id)
      .then((res) => {
        if (active && res && Array.isArray(res.steps)) {
          setServerProgress(res);
        }
      })
      .catch(() => {});
    return () => { active = false; };
  }, [user, data, issue.id]);

  useEffect(() => loadServerProgress(), [loadServerProgress, syncVersion]);

  if (!data && loadState !== 'error') return <div className="guide-skeleton" aria-label="Generating guide"><i/><i/><i/></div>;
  if (!data) return <div className="guide-error" role="alert"><h2>Your guide needs another try</h2><p>We could not prepare a complete learning guide yet.</p><button className="btn" onClick={() => { setLoadState('loading'); setAttempt((value) => value + 1); }}>Try again</button>{onCollapse && <button type="button" className="collapse-guide-button" onClick={onCollapse}>Collapse guide</button>}</div>;

  const learn = data.you_will_learn || data.learning_objectives || [];
  const steps = data.steps || data.path || [];
  const serverStepMap = new Map((serverProgress?.steps || []).map((s) => [s.step_index, s]));

  const isStepDone = (index) => {
    const sp = serverStepMap.get(index);
    if (sp) return !!sp.is_completed;
    return !!doneSteps[index];
  };

  const completedCount = steps.filter((_, idx) => isStepDone(idx)).length;
  const progress = serverProgress ? (serverProgress.progress_pct ?? 0) : (steps.length ? Math.round(completedCount / steps.length * 100) : 0);

  const mark = async (index) => {
    const nextVal = !isStepDone(index);
    const sp = serverStepMap.get(index);
    if (user && sp?.verification_mode === 'automatic') {
      return; // Automatic steps are verified exclusively from GitHub activity
    }
    if (user) {
      try {
        const res = await updateGuideStepProgress(issue.id, index, nextVal);
        setServerProgress(res);
        return;
      } catch {
        // Fallback silently only if endpoint temporarily unreachable
      }
    }
    const next = { ...doneSteps, [index]: nextVal };
    setDoneSteps(next);
    localStorage.setItem(storageKey, JSON.stringify(next));
  };

  const reportFeedback = async (kind) => { try { await sendIssueFeedback(issue.id, kind); setFeedback('Thanks for helping improve guides.'); } catch { setFeedback('Could not save feedback. Please try again.'); } };
  const copyPr = async () => { await navigator.clipboard.writeText((data.pr_checklist || []).map((x) => `- [ ] ${x}`).join('\n')); };

  return <div className="guide-layout issue-card-guide-layout"><article className="learn-guide">
    <header id="overview" data-guide-section className="guide-header"><p className="eyebrow">LEARN WITH BUGS</p><h1>{data.title || issue.title}</h1><p className="guide-hook">{data.hook || data.introduction || 'Build understanding by working through a real open-source issue.'}</p><div className="guide-chips"><span>{'●'.repeat(data.difficulty || issue.difficulty || 2)}{'○'.repeat(5 - (data.difficulty || issue.difficulty || 2))} difficulty</span><span>~{data.est_hours || issue.est_hours || 2} hours</span><span>{data.read_minutes || data.read_time_minutes || 8} min read</span>{serverProgress && serverProgress.auto_completed_count > 0 && <span>✓ {serverProgress.auto_completed_count} auto-verified</span>}</div><div className="learn-box"><h2>You will learn</h2><Checklist items={learn.slice(0, 3)}/><p>Prerequisites: {data.prerequisites || 'A local development setup and basic familiarity with the repository language.'}</p></div></header>
    <section id="bug" data-guide-section><h2>The bug in plain English</h2><div className="bug-callout">{data.bug_in_plain_english || data.plain_english || data.bug_explanation || issue.ai_summary}</div></section>
    <section id="concepts" data-guide-section><h2>Concepts you need</h2><div className="concept-grid">{(data.concepts || []).slice(0, 3).map((concept, index) => <article key={concept.name || index}><h3>{concept.name}</h3><p>{concept.explanation}</p><em>Think of it like… {concept.analogy}</em></article>)}</div></section>
    <section id="look" data-guide-section><h2>Where to look</h2><ul className="look-list">{(data.where_to_look || []).map((item, index) => <li key={index}><span aria-hidden="true">⌕</span><div><code>{item.search_hint || item.hint}</code><p>{item.why}</p></div></li>)}</ul></section>
    <section id="path" data-guide-section><div className="path-heading"><div><h2>Your path</h2><p>{progress}% complete</p></div><div className="path-progress"><i style={{ width: `${progress}%` }}/></div></div><div className="stepper-guide">{steps.map((step, index) => {
      const sp = serverStepMap.get(index);
      const stepDone = isStepDone(index);
      const isAuto = sp?.verification_mode === 'automatic';
      return <article className={stepDone ? 'complete' : ''} key={step.title || index}><span>{stepDone ? '✓' : index + 1}</span><div><h3>{step.title}</h3><p>{step.what_to_do || step.do || step.description}</p><p className="why"><b>Why it works:</b> {step.why_it_works || step.why}</p>{step.code && <CodeBlock code={step.code} language={step.language}/>}<div className="hints">{step.hint_1 && <button onClick={() => setHints({ ...hints, [`${index}-1`]: true })}>Need a hint?</button>}{hints[`${index}-1`] && <p>{step.hint_1}</p>}{hints[`${index}-1`] && step.hint_2 && <button onClick={() => setHints({ ...hints, [`${index}-2`]: true })}>Show another hint</button>}{hints[`${index}-2`] && <p>{step.hint_2}</p>}</div>{isAuto ? <div className={`done-step rr-guide-auto-status ${stepDone ? 'is-verified' : ''}`}>{stepDone ? <><span>✓ Auto-verified on GitHub</span>{sp?.evidence_url && <a href={sp.evidence_url} target="_blank" rel="noreferrer">{sp.evidence_summary || 'View evidence'}</a>}</> : <span>{serverProgress?.github_connected ? 'Auto-completes when detected on GitHub' : 'Connect GitHub for automatic verification'}</span>}</div> : <label className="done-step"><input type="checkbox" checked={stepDone} onChange={() => mark(index)}/> Mark done</label>}</div></article>;
    })}</div></section>
    {data.solution_outline && <section><h2>Stuck? See the solution outline</h2>{!outline ? <button className="btn btn-outline" onClick={() => setOutline(window.confirm('Show the solution outline?'))}>Show outline</button> : <div className="solution-outline">{data.solution_outline}</div>}</section>}
    <section id="verify" data-guide-section className="verify-grid"><div><h2>Verify your fix</h2><Checklist items={data.verify_your_fix || data.verify || []}/></div><div><h2>Common pitfalls</h2><Checklist items={data.common_pitfalls || []}/></div></section>
    <section><div className="pr-heading"><h2>PR checklist</h2><button onClick={copyPr}>Copy as markdown</button></div><Checklist checkable items={(data.pr_checklist || []).map(cleanPrItem)}/></section>
    <footer className="guide-footer"><div><strong>Was this guide helpful?</strong><button aria-label="Guide helpful" onClick={() => reportFeedback('guide_helpful')}>👍</button><button aria-label="Guide unhelpful" onClick={() => reportFeedback('guide_unhelpful')}>👎</button>{feedback && <p>{feedback}</p>}</div><a href={`mailto:support@reporadar.local?subject=Guide problem: ${encodeURIComponent(issue.title)}`}>Report a problem</a><a className="btn" href={issue.issue_url} target="_blank" rel="noreferrer">Open issue on GitHub</a>{onCollapse && <button type="button" className="collapse-guide-button" onClick={onCollapse}>Collapse guide</button>}</footer>
  </article></div>;
}
