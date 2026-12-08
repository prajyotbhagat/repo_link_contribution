import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '../contexts/auth';

export default function AuthPanel({ authMsg, setAuthMsg }) {
  const { user, login, register, logout } = useAuth();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [open, setOpen] = useState(false);

  const handle = async (fn, label) => {
    setAuthMsg({ text: '', type: '' });
    try {
      await fn(email, password);
      setEmail(''); setPassword('');
      setAuthMsg({ text: `${label} successful.`, type: 'success' });
    } catch (e) {
      setAuthMsg({ text: e.message, type: 'error' });
    }
  };

  return (
    <div className={`auth-panel auth-panel-top ${user ? 'logged-in' : ''}`}>
      {!user ? (
        <div className="auth-guest">
          <div className="auth-status"><strong>Guest</strong> · Login to star &amp; get alerts</div>
          <input className="auth-input" type="email" placeholder="Email address" value={email} onChange={e => setEmail(e.target.value)} />
          <input className="auth-input" type="password" placeholder="Password" value={password} onChange={e => setPassword(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && handle(login, 'Login')} />
          <button className="btn btn-sm" onClick={() => handle(login, 'Login')}>Login</button>
          <button className="btn btn-sm btn-outline" onClick={() => handle(register, 'Register')}>Register</button>
        </div>
      ) : (
        <div className="auth-user">
          <button className="avatar-button" aria-label="Open account menu" aria-expanded={open} onClick={() => setOpen(!open)}>{user.email[0].toUpperCase()}</button>
          {open && <div className="account-menu"><strong>{user.email}</strong><Link to="/maintainer" onClick={() => setOpen(false)}>Maintainer</Link><button onClick={async () => { await logout(); setOpen(false); setAuthMsg({ text: 'Logged out.', type: 'success' }); }}>Logout</button></div>}
        </div>
      )}
      {authMsg?.text && (
        <div className={`auth-message ${authMsg.type}`}>{authMsg.text}</div>
      )}
    </div>
  );
}
