import { Link } from 'react-router-dom';

export default function SiteFooter() {
  return (
    <footer className="rr-footer">
      <p>RepoRadar — AI guides &amp; metrics are generated from public GitHub metadata.</p>
      <nav aria-label="Legal">
        <Link to="/privacy">Privacy</Link>
        <Link to="/terms">Terms</Link>
      </nav>
    </footer>
  );
}
