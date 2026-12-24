import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { fetchGitHubProfile } from '../api';
import { useAuth } from '../contexts/auth';
import { useApp } from '../contexts/app';
import AppShell from '../components/ui/AppShell';
import { Button } from '../components/ui/Primitives';
import { IconGitHub, IconMoon, IconSun } from '../components/ui/Icons';

export default function SettingsPage() {
  const { user, logout } = useAuth();
  const [ghProfile, setGhProfile] = useState(null);
  const {
    theme,
    setTheme,
    sidebarCollapsed,
    setSidebarCollapsed,
    clearRecentRepos,
    clearSearchHistory,
    setAuthModalOpen,
    addToast,
  } = useApp();

  useEffect(() => {
    if (!user) return undefined;
    let active = true;
    fetchGitHubProfile()
      .then((res) => {
        if (active) setGhProfile(res);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [user]);

  return (
    <AppShell
      title="Settings & Preferences"
      subtitle="Manage appearance, workspace behavior, account session, and local browsing data."
    >
      <div className="rr-workspace-stack">
        <section className="rr-panel">
          <h2>Appearance</h2>
          <p className="rr-muted-copy">Switch between the Cosmic Night Sky and Dreamy Blue Sky worlds.</p>
          <div className="rr-chip-row" style={{ marginTop: '0.75rem' }}>
            <Button
              variant={theme === 'dark' ? 'primary' : 'outline'}
              size="sm"
              onClick={() => setTheme('dark')}
            >
              <IconMoon size={14} /> Cosmic Night Sky
            </Button>
            <Button
              variant={theme === 'light' ? 'primary' : 'outline'}
              size="sm"
              onClick={() => setTheme('light')}
            >
              <IconSun size={14} /> Dreamy Blue Sky
            </Button>
          </div>
        </section>

        <section className="rr-panel">
          <h2>Navigation Layout</h2>
          <p className="rr-muted-copy">Control sidebar default density on desktop viewports.</p>
          <div className="rr-chip-row" style={{ marginTop: '0.75rem' }}>
            <Button
              variant={!sidebarCollapsed ? 'primary' : 'outline'}
              size="sm"
              onClick={() => setSidebarCollapsed(false)}
            >
              Expanded Sidebar
            </Button>
            <Button
              variant={sidebarCollapsed ? 'primary' : 'outline'}
              size="sm"
              onClick={() => setSidebarCollapsed(true)}
            >
              Compact Sidebar
            </Button>
          </div>
        </section>

        <section className="rr-panel">
          <h2>Account &amp; GitHub Integration</h2>
          <div className="rr-settings-row">
            <div>
              <strong>RepoRadar Account</strong>
              <p className="rr-muted-copy">
                {user ? `Signed in as ${user.email}` : 'Not signed in (browsing public catalog)'}
              </p>
            </div>
            {user ? (
              <div className="rr-chip-row">
                <Link to="/onboarding" className="rr-btn rr-btn-outline rr-btn-sm">Edit Skills</Link>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={async () => {
                    await logout();
                    addToast('Signed out.', 'success');
                  }}
                >
                  Sign out
                </Button>
              </div>
            ) : (
              <Button size="sm" onClick={() => setAuthModalOpen(true)}>Sign in</Button>
            )}
          </div>

          <div className="rr-settings-row" style={{ marginTop: '1rem', paddingTop: '1rem', borderTop: '1px solid var(--border)' }}>
            <div>
              <strong><IconGitHub size={14} /> GitHub Connection Status</strong>
              <p className="rr-muted-copy">
                {user && ghProfile?.connected
                  ? `Connected to @${ghProfile.developer?.username} (#${ghProfile.developer?.github_user_id}). Contributions sync automatically.`
                  : 'Connect your GitHub account via OAuth (read:user) to automatically track contributions and earn reputation XP.'}
              </p>
            </div>
            <Link to="/reputation" className="rr-btn rr-btn-outline rr-btn-sm">
              {user && ghProfile?.connected ? 'Manage GitHub' : 'Connect GitHub'}
            </Link>
          </div>
        </section>

        <section className="rr-panel">
          <h2>Local Workspace Data</h2>
          <p className="rr-muted-copy">Clear browser-stored search history or recently viewed repositories.</p>
          <div className="rr-chip-row" style={{ marginTop: '0.75rem' }}>
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                clearSearchHistory();
                addToast('Search history cleared.', 'info');
              }}
            >
              Clear Search History
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                clearRecentRepos();
                addToast('Recently viewed history cleared.', 'info');
              }}
            >
              Clear Recently Viewed
            </Button>
          </div>
        </section>
      </div>
    </AppShell>
  );
}
