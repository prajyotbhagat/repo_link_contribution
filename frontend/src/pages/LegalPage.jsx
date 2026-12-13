import { Link } from 'react-router-dom';
import AppShell from '../components/ui/AppShell';

const copy = {
  privacy: {
    title: 'Privacy Policy',
    sections: [
      ['What we store', 'RepoRadar stores your account email address and repository watch preferences. It stores public GitHub repository and issue metadata, along with cached AI summaries, to provide discovery and learning features.'],
      ['How data is used', 'Relevant public issue text may be sent to AI providers to create summaries and guides. We use email, hosting, error-monitoring, and AI providers to operate the service. GitHub App private keys and installation tokens are never stored as application data.'],
      ['Your choices', 'You can request access, correction, or deletion of your account data from the service operator.'],
    ],
  },
  terms: {
    title: 'Terms of Service',
    sections: [
      ['Using RepoRadar', 'RepoRadar provides repository discovery and educational AI output on an as-is basis. AI output can be incomplete or incorrect, so review it before relying on it.'],
      ['Acceptable use', 'Do not misuse the service, evade usage limits, or use it to collect data unlawfully. You must comply with GitHub’s terms and applicable law.'],
      ['Service availability', 'We may suspend or restrict access to protect users, the service, or data sources.'],
    ],
  },
};

export default function LegalPage({ type }) {
  const page = copy[type];
  return (
    <AppShell>
      <div className="rr-legal-page">
        <Link className="rr-back-link" to="/">← Back to RepoRadar</Link>
        <p className="rr-eyebrow" style={{ marginTop: '1rem' }}>REPORADAR · EFFECTIVE DECEMBER 8, 2026</p>
        <h1>{page.title}</h1>
        {page.sections.map(([heading, body]) => (
          <section key={heading} className="rr-panel" style={{ marginTop: '1rem' }}>
            <h2>{heading}</h2>
            <p className="rr-muted-copy" style={{ marginTop: '0.5rem', lineHeight: 1.7 }}>{body}</p>
          </section>
        ))}
      </div>
    </AppShell>
  );
}
