import { Component, useEffect, useRef, useState } from 'react';
import { getLanguageColor, getScoreTone } from '../../utils/repos';
import { useAuth } from '../../contexts/auth';
import { useApp } from '../../contexts/app';
import { emitRadarEvent, RADAR_EVENTS } from '../../utils/radarEvents';
import { IconChevronDown, IconRefresh, IconX, RadarLogo } from './Icons';

export function Button({
  variant = 'primary',
  size = 'md',
  className = '',
  children,
  ...props
}) {
  return (
    <button className={`rr-btn rr-btn-${variant} rr-btn-${size} ${className}`} {...props}>
      {children}
    </button>
  );
}

export function Input({ icon, className = '', trailing, ...props }) {
  return (
    <div className={`rr-input-wrap ${className}`}>
      {icon}
      <input {...props} />
      {trailing}
    </div>
  );
}

export function Tooltip({ content, children, position = 'top' }) {
  if (!content) return children;
  return (
    <span className={`rr-tooltip-wrap pos-${position}`}>
      {children}
      <span role="tooltip" className="rr-tooltip-bubble">
        {content}
      </span>
    </span>
  );
}

export function Modal({ open, onClose, title, subtitle, children, className = '' }) {
  useEffect(() => {
    if (!open) return undefined;
    const onKeyDown = (e) => {
      if (e.key === 'Escape') onClose?.();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div className="rr-modal-backdrop" onClick={(e) => e.target === e.currentTarget && onClose?.()}>
      <div className={`rr-modal ${className}`} role="dialog" aria-modal="true" aria-label={title}>
        <div className="rr-modal-header">
          <div>
            {title && <h2>{title}</h2>}
          </div>
          <button type="button" className="rr-icon-btn" onClick={onClose} aria-label="Close modal">
            <IconX size={16} />
          </button>
        </div>
        {subtitle && <p className="rr-modal-subtitle">{subtitle}</p>}
        {children}
      </div>
    </div>
  );
}

export function BarChart({ items = [], ariaLabel = 'Distribution chart', onBarClick }) {
  const max = Math.max(1, ...items.map((item) => Number(item.value || 0)));
  return (
    <div className="rr-bar-chart" role="img" aria-label={ariaLabel}>
      {items.map((item) => {
        const val = Number(item.value || 0);
        const pct = Math.round((val / max) * 100);
        const Tag = onBarClick ? 'button' : 'div';
        return (
          <Tag
            key={item.label}
            type={onBarClick ? 'button' : undefined}
            className={`rr-bar-col ${onBarClick ? 'is-clickable' : ''}`}
            onClick={onBarClick ? () => onBarClick(item) : undefined}
            title={item.hint || `${item.label}: ${val}`}
          >
            <span className="rr-mono rr-bar-val">{item.display ?? val}</span>
            <div className="rr-bar-rail">
              <div
                className="rr-bar-fill"
                style={{
                  height: `${Math.max(6, pct)}%`,
                  ...(item.color ? { background: item.color } : {}),
                }}
              />
            </div>
            <span className="rr-bar-lbl">{item.label}</span>
          </Tag>
        );
      })}
    </div>
  );
}

export function Badge({ tone = 'neutral', className = '', children }) {
  return <span className={`rr-badge rr-badge-${tone} ${className}`}>{children}</span>;
}

export function LanguageBadge({ language, onClick }) {
  if (!language) return null;
  const color = getLanguageColor(language);
  const Tag = onClick ? 'button' : 'span';
  return (
    <Tag
      type={onClick ? 'button' : undefined}
      onClick={onClick}
      className={`rr-lang-badge ${onClick ? 'is-clickable' : ''}`}
    >
      <span className="rr-lang-dot" style={{ backgroundColor: color }} />
      <span>{language}</span>
    </Tag>
  );
}

export function ScorePill({ score, label = 'AI' }) {
  const num = Number(score || 0);
  const tone = getScoreTone(num);
  return (
    <span className={`rr-score-pill tone-${tone}`} title={`RepoRadar AI Score: ${num.toFixed(1)}/100`}>
      <span className="rr-score-label">{label}</span>
      <strong>{num.toFixed(1)}</strong>
    </span>
  );
}

export function Dropdown({ value, options, onChange, ariaLabel, className = '' }) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    const onPointerDown = (e) => {
      if (rootRef.current && !rootRef.current.contains(e.target)) setOpen(false);
    };
    const onKeyDown = (e) => {
      if (e.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  const active = options.find((opt) => opt.value === value) || options[0];

  return (
    <div className={`rr-dropdown ${className}`} ref={rootRef}>
      <button
        type="button"
        className={`rr-dropdown-trigger ${open ? 'open' : ''}`}
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={ariaLabel}
      >
        <span>{active?.label}</span>
        <IconChevronDown size={14} className="rr-dropdown-chevron" />
      </button>
      {open && (
        <ul className="rr-dropdown-menu" role="listbox" aria-label={ariaLabel}>
          {options.map((opt) => {
            const selected = opt.value === value;
            return (
              <li key={String(opt.value)} role="option" aria-selected={selected}>
                <button
                  type="button"
                  className={`rr-dropdown-option ${selected ? 'selected' : ''}`}
                  onClick={() => {
                    onChange(opt.value);
                    setOpen(false);
                  }}
                >
                  <span>{opt.label}</span>
                  {selected && <span className="rr-dropdown-dot" aria-hidden="true" />}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

export function SkeletonCard() {
  return (
    <div className="rr-card rr-skeleton-card" aria-hidden="true">
      <div className="rr-skel-row">
        <div className="rr-skel rr-skel-avatar" />
        <div className="rr-skel-col">
          <div className="rr-skel rr-skel-title" />
          <div className="rr-skel rr-skel-sub" />
        </div>
        <div className="rr-skel rr-skel-pill" />
      </div>
      <div className="rr-skel rr-skel-line" />
      <div className="rr-skel rr-skel-line short" />
      <div className="rr-skel-tags">
        <div className="rr-skel rr-skel-chip" />
        <div className="rr-skel rr-skel-chip" />
        <div className="rr-skel rr-skel-chip" />
      </div>
    </div>
  );
}

export function EmptyState({ icon, title, description, action }) {
  return (
    <div className="rr-empty-state">
      {icon && <div className="rr-empty-icon">{icon}</div>}
      <h3>{title}</h3>
      {description && <p>{description}</p>}
      {action && <div className="rr-empty-action">{action}</div>}
    </div>
  );
}

export function ErrorState({ title = 'Unable to load data', message, onRetry }) {
  return (
    <div className="rr-error-state" role="alert">
      <div>
        <h3>{title}</h3>
        <p>{message || 'An unexpected network or server error occurred.'}</p>
      </div>
      {onRetry && (
        <Button variant="outline" size="sm" onClick={onRetry}>
          <IconRefresh size={14} /> Retry
        </Button>
      )}
    </div>
  );
}

export function ToastContainer() {
  const { toasts, dismissToast } = useApp();
  if (!toasts.length) return null;
  return (
    <div className="rr-toast-stack" aria-live="polite" aria-atomic="true">
      {toasts.map((toast) => (
        <div key={toast.id} className={`rr-toast rr-toast-${toast.type}`}>
          <span>{toast.text}</span>
          <button type="button" onClick={() => dismissToast(toast.id)} aria-label="Dismiss notification">
            <IconX size={14} />
          </button>
        </div>
      ))}
    </div>
  );
}

export function AuthModal() {
  const { authModalOpen, setAuthModalOpen, addToast } = useApp();
  const { login, register } = useAuth();
  const [mode, setMode] = useState('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!authModalOpen) return undefined;
    const onKeyDown = (e) => {
      if (e.key === 'Escape') setAuthModalOpen(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [authModalOpen, setAuthModalOpen]);

  if (!authModalOpen) return null;

  const submit = async (e) => {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      if (mode === 'login') await login(email, password);
      else await register(email, password);
      setEmail('');
      setPassword('');
      setAuthModalOpen(false);
      emitRadarEvent(RADAR_EVENTS.LOGIN, { targetId: 'auth' });
      addToast(mode === 'login' ? 'Signed in to RepoRadar.' : 'Account created and signed in.', 'success');
    } catch (err) {
      setError(err.message || 'Authentication failed.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="rr-modal-backdrop" onClick={(e) => e.target === e.currentTarget && setAuthModalOpen(false)}>
      <div className="rr-modal" role="dialog" aria-modal="true" aria-labelledby="auth-modal-title">
        <div className="rr-modal-header">
          <div className="rr-modal-brand">
            <RadarLogo size={20} />
            <h2 id="auth-modal-title">{mode === 'login' ? 'Sign in to RepoRadar' : 'Create RepoRadar account'}</h2>
          </div>
          <button
            type="button"
            className="rr-icon-btn"
            onClick={() => setAuthModalOpen(false)}
            aria-label="Close sign in dialog"
          >
            <IconX size={16} />
          </button>
        </div>

        <p className="rr-modal-subtitle">
          Star repositories for issue alerts, get personalized issue matches, and track your contributions.
        </p>

        <div className="rr-segmented">
          <button
            type="button"
            className={mode === 'login' ? 'active' : ''}
            onClick={() => { setMode('login'); setError(''); }}
          >
            Sign in
          </button>
          <button
            type="button"
            className={mode === 'register' ? 'active' : ''}
            onClick={() => { setMode('register'); setError(''); }}
          >
            Create account
          </button>
        </div>

        <form onSubmit={submit} className="rr-auth-form">
          <label className="rr-field">
            <span>Email address</span>
            <input
              type="email"
              required
              autoFocus
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="developer@company.com"
            />
          </label>
          <label className="rr-field">
            <span>Password</span>
            <input
              type="password"
              required
              minLength={6}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
            />
          </label>
          {error && <div className="rr-form-error" role="alert">{error}</div>}
          <Button type="submit" disabled={submitting} className="rr-full-width">
            {submitting ? 'Authenticating…' : mode === 'login' ? 'Sign in' : 'Create account'}
          </Button>
        </form>
      </div>
    </div>
  );
}

export class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, error: null };
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, error };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="rr-error-boundary">
          <ErrorState
            title="Something went wrong in the UI"
            message={this.state.error?.message}
            onRetry={() => {
              this.setState({ hasError: false, error: null });
              window.location.hash = '#/';
            }}
          />
        </div>
      );
    }
    return this.props.children;
  }
}
