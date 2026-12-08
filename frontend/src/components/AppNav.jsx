import { Link, NavLink } from 'react-router-dom';
import AuthPanel from './AuthPanel';

export default function AppNav({ authMsg, setAuthMsg }) {
  return (
    <nav className="app-nav">
      <Link className="app-logo" to="/"><span aria-hidden="true">◈</span> RepoRadar</Link>
      <div className="app-tabs" aria-label="Primary navigation">
        <NavLink end to="/">For You</NavLink>
        <NavLink to="/explore">Explore</NavLink>
        <NavLink to="/saved">Saved</NavLink>
        <NavLink to="/tracker">Tracker</NavLink>
      </div>
      <AuthPanel authMsg={authMsg} setAuthMsg={setAuthMsg} />
    </nav>
  );
}
