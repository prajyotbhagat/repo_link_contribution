import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, NavLink, useNavigate } from 'react-router-dom';
import { fetchGitHubProfile, fetchReputationNotifications, markReputationNotificationsRead } from '../../api';
import { useAuth } from '../../contexts/auth';
import { useApp } from '../../contexts/app';
import SiteFooter from '../SiteFooter';
import CommandPalette from './CommandPalette';
import RepoPreviewDrawer from './RepoPreviewDrawer';
import { AuthModal, ToastContainer } from './Primitives';
import {
  IconActivity,
  IconBell,
  IconBookmark,
  IconChevronLeft,
  IconChevronRight,
  IconClock,
  IconCode,
  IconCompass,
  IconFlame,
  IconGitHub,
  IconHome,
  IconList,
  IconMenu,
  IconMoon,
  IconSearch,
  IconSettings,
  IconShield,
  IconSparkles,
  IconSun,
  IconTag,
  IconUser,
  IconX,
  RadarLogo,
} from './Icons';

const PRIMARY_NAV = [
  { to: '/', label: 'Overview', icon: IconHome, end: true },
  { to: '/discover', label: 'Discover', icon: IconCompass },
  { to: '/live-search', label: 'Live GitHub', icon: IconGitHub },
  { to: '/trending', label: 'Trending', icon: IconFlame },
  { to: '/recommendations', label: 'Recommendations', icon: IconSparkles },
  { to: '/languages', label: 'By Language', icon: IconCode },
  { to: '/topics', label: 'By Topics', icon: IconTag },
  { to: '/saved', label: 'Saved', icon: IconBookmark },
  { to: '/recent', label: 'Recently Viewed', icon: IconClock },
  { to: '/activity', label: 'Activity', icon: IconActivity },
];

const WORKFLOW_NAV = [
  { to: '/learn', label: 'Learn with Guide', icon: IconSparkles },
  { to: '/tracker', label: 'Issue Tracker', icon: IconList },
  { to: '/reputation', label: 'Reputation', icon: IconUser },
  { to: '/leaderboard', label: 'Leaderboard', icon: IconActivity },
  { to: '/maintainer', label: 'Maintainer', icon: IconShield },
];

export default function AppShell({ children, title, subtitle, actions }) {
  const navigate = useNavigate();
  const { user, logout } = useAuth();
  const {
    theme,
    toggleTheme,
    sidebarCollapsed,
    toggleSidebar,
    mobileNavOpen,
    setMobileNavOpen,
    setCommandOpen,
    setAuthModalOpen,
    starredRepos,
    addToast,
    syncSnapshot,
    syncVersion,
    refreshSyncSnapshot,
  } = useApp();

  const [notifOpen, setNotifOpen] = useState(false);
  const [accountOpen, setAccountOpen] = useState(false);
  const [ghStatusLocal, setGhStatusLocal] = useState({ connected: false, username: '' });
  const [repNotifsLocal, setRepNotifsLocal] = useState([]);
  const [repUnreadLocal, setRepUnreadLocal] = useState(0);
  const notifRef = useRef(null);
  const accountRef = useRef(null);

  const ghStatus = syncSnapshot
    ? { connected: !!syncSnapshot.connected, username: syncSnapshot.username || '' }
    : ghStatusLocal;
  const repNotifs = syncSnapshot?.notifications?.results ?? repNotifsLocal;
  const repUnread = syncSnapshot?.notifications?.unread_count ?? repUnreadLocal;

  useEffect(() => {
    if (!user || syncSnapshot) return undefined;
    let active = true;
    fetchGitHubProfile()
      .then((res) => {
        if (active) setGhStatusLocal({ connected: !!res.connected, username: res.developer?.username || '' });
      })
      .catch(() => {});
    fetchReputationNotifications()
      .then((res) => {
        if (active) {
          setRepNotifsLocal(res.results || []);
          setRepUnreadLocal(res.unread_count || 0);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [user, syncSnapshot, syncVersion]);

  useEffect(() => {
    const onPointerDown = (e) => {
      if (notifRef.current && !notifRef.current.contains(e.target)) setNotifOpen(false);
      if (accountRef.current && !accountRef.current.contains(e.target)) setAccountOpen(false);
    };
    document.addEventListener('mousedown', onPointerDown);
    return () => document.removeEventListener('mousedown', onPointerDown);
  }, []);

  const notifications = useMemo(() => {
    if (!user) return [];
    const items = [];
    for (const repo of starredRepos) {
      for (const issue of repo.recent_issues || []) {
        items.push({
          id: `${repo.id}-${issue.id}`,
          repoId: repo.id,
          repoName: repo.full_name,
          title: issue.title,
          number: issue.github_issue_number,
          daysAgo: issue.days_ago,
        });
      }
    }
    return items.slice(0, 8);
  }, [user, starredRepos]);

  const handleLogout = async () => {
    await logout();
    setAccountOpen(false);
    addToast('Signed out of RepoRadar.', 'success');
  };

  const renderSidebarContent = (isMobile = false) => (
    <div className="rr-sidebar-inner">
      <div className="rr-sidebar-top">
        <Link
          to="/"
          className="rr-brand"
          onClick={() => isMobile && setMobileNavOpen(false)}
        >
          <span className="rr-brand-mark">
            <RadarLogo size={18} />
          </span>
          {(!sidebarCollapsed || isMobile) && (
            <span className="rr-brand-text">
              <strong>RepoRadar</strong>
              <small>Intelligence</small>
            </span>
          )}
        </Link>

        {isMobile ? (
          <button
            type="button"
            className="rr-icon-btn"
            onClick={() => setMobileNavOpen(false)}
            aria-label="Close navigation"
          >
            <IconX size={16} />
          </button>
        ) : (
          <button
            type="button"
            className="rr-icon-btn rr-collapse-btn"
            onClick={toggleSidebar}
            aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            title={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            {sidebarCollapsed ? <IconChevronRight size={15} /> : <IconChevronLeft size={15} />}
          </button>
        )}
      </div>

      <div className="rr-sidebar-scroll">
        <nav className="rr-nav-group" aria-label="Main navigation">
          {(!sidebarCollapsed || isMobile) && <div className="rr-nav-label">Discovery</div>}
          {PRIMARY_NAV.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                onClick={() => isMobile && setMobileNavOpen(false)}
                className={({ isActive }) => `rr-nav-item ${isActive ? 'is-active' : ''}`}
                title={sidebarCollapsed && !isMobile ? item.label : undefined}
              >
                <Icon size={16} />
                {(!sidebarCollapsed || isMobile) && <span>{item.label}</span>}
              </NavLink>
            );
          })}
        </nav>

        <nav className="rr-nav-group" aria-label="Contributor tools">
          {(!sidebarCollapsed || isMobile) && <div className="rr-nav-label">Workspace</div>}
          {WORKFLOW_NAV.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                onClick={() => isMobile && setMobileNavOpen(false)}
                className={({ isActive }) => `rr-nav-item ${isActive ? 'is-active' : ''}`}
                title={sidebarCollapsed && !isMobile ? item.label : undefined}
              >
                <Icon size={16} />
                {(!sidebarCollapsed || isMobile) && <span>{item.label}</span>}
              </NavLink>
            );
          })}
        </nav>
      </div>

      <div className="rr-sidebar-bottom">
        <NavLink
          to="/onboarding"
          onClick={() => isMobile && setMobileNavOpen(false)}
          className={({ isActive }) => `rr-nav-item ${isActive ? 'is-active' : ''}`}
          title={sidebarCollapsed && !isMobile ? 'Contributor Profile' : undefined}
        >
          <IconUser size={16} />
          {(!sidebarCollapsed || isMobile) && <span>Profile &amp; Skills</span>}
        </NavLink>

        <NavLink
          to="/settings"
          onClick={() => isMobile && setMobileNavOpen(false)}
          className={({ isActive }) => `rr-nav-item ${isActive ? 'is-active' : ''}`}
          title={sidebarCollapsed && !isMobile ? 'Settings' : undefined}
        >
          <IconSettings size={16} />
          {(!sidebarCollapsed || isMobile) && <span>Settings</span>}
        </NavLink>

        <button
          type="button"
          className="rr-nav-item"
          onClick={toggleTheme}
          title={sidebarCollapsed && !isMobile ? `Theme: ${theme}` : undefined}
        >
          {theme === 'dark' ? <IconMoon size={16} /> : <IconSun size={16} />}
          {(!sidebarCollapsed || isMobile) && (
            <span className="rr-theme-row">
              <span>Theme</span>
              <span className="rr-mono rr-theme-tag">{theme === 'dark' ? 'Dark' : 'Light'}</span>
            </span>
          )}
        </button>

        {(!sidebarCollapsed || isMobile) && (
          <Link
            to="/reputation"
            className="rr-gh-status"
            onClick={() => isMobile && setMobileNavOpen(false)}
            title={user && ghStatus.connected ? `Connected as @${ghStatus.username}` : 'Connect GitHub for reputation tracking'}
          >
            <IconGitHub size={14} />
            <div className="rr-gh-status-text">
              <span>GitHub Sync</span>
              <small>
                {!user
                  ? 'Public catalog · Sign in'
                  : ghStatus.connected
                    ? `@${ghStatus.username} linked`
                    : 'Link GitHub for XP'}
              </small>
            </div>
            <span className={`rr-status-dot ${user && ghStatus.connected ? 'is-online' : ''}`} />
          </Link>
        )}
      </div>
    </div>
  );

  return (
    <div className={`rr-shell ${sidebarCollapsed ? 'is-collapsed' : ''}`}>
      <aside className="rr-sidebar" aria-label="Sidebar">
        {renderSidebarContent(false)}
      </aside>

      {mobileNavOpen && (
        <div
          className="rr-mobile-nav-backdrop"
          onClick={(e) => e.target === e.currentTarget && setMobileNavOpen(false)}
        >
          <aside className="rr-mobile-sidebar" aria-label="Mobile navigation">
            {renderSidebarContent(true)}
          </aside>
        </div>
      )}

      <div className="rr-main-wrap">
        <header className="rr-topbar">
          <div className="rr-topbar-left">
            <button
              type="button"
              className="rr-icon-btn rr-mobile-menu-btn"
              onClick={() => setMobileNavOpen(true)}
              aria-label="Open navigation menu"
            >
              <IconMenu size={18} />
            </button>

            <button
              type="button"
              className="rr-global-search-trigger"
              onClick={() => setCommandOpen(true)}
            >
              <IconSearch size={15} />
              <span>Search repositories, languages, topics…</span>
              <kbd>⌘K</kbd>
            </button>
          </div>

          <div className="rr-topbar-right">
            <Link
              to="/reputation"
              className="rr-status-chip"
              title={user && ghStatus.connected ? `Connected as @${ghStatus.username}` : 'GitHub Index & Reputation'}
            >
              <IconGitHub size={14} />
              <span className="rr-status-dot is-online" />
              <span className="rr-status-chip-label">
                {user && ghStatus.connected ? `@${ghStatus.username}` : 'GitHub Index'}
              </span>
            </Link>

            <div className="rr-popover-wrap" ref={notifRef}>
              <button
                type="button"
                className="rr-icon-btn rr-notif-btn"
                onClick={() => setNotifOpen((v) => !v)}
                aria-label="Notifications"
                aria-expanded={notifOpen}
              >
                <IconBell size={16} />
                {(notifications.length + repUnread) > 0 && (
                  <span className="rr-notif-badge">{notifications.length + repUnread}</span>
                )}
              </button>

              {notifOpen && (
                <div className="rr-popover rr-notif-popover">
                  <div className="rr-popover-head">
                    <strong>Notifications</strong>
                    {user && repUnread > 0 && (
                      <button
                        type="button"
                        className="rr-btn rr-btn-ghost rr-btn-sm"
                        onClick={() => {
                          markReputationNotificationsRead()
                            .then(() => {
                              setRepNotifsLocal((prev) => prev.map((x) => ({ ...x, is_read: true })));
                              setRepUnreadLocal(0);
                              refreshSyncSnapshot?.({ announce: false });
                            })
                            .catch(() => {});
                        }}
                      >
                        Mark read
                      </button>
                    )}
                  </div>
                  {!user ? (
                    <div className="rr-popover-empty">
                      <p>Sign in to view reputation alerts and watched repository issues.</p>
                      <button
                        type="button"
                        className="rr-btn rr-btn-primary rr-btn-sm"
                        onClick={() => {
                          setNotifOpen(false);
                          setAuthModalOpen(true);
                        }}
                      >
                        Sign in
                      </button>
                    </div>
                  ) : notifications.length === 0 && repNotifs.length === 0 ? (
                    <div className="rr-popover-empty">
                      <p>No recent reputation updates or watched repository issues.</p>
                    </div>
                  ) : (
                    <div className="rr-popover-list">
                      {repNotifs.slice(0, 5).map((n) => (
                        <button
                          key={`rep-${n.id}`}
                          type="button"
                          className="rr-popover-item"
                          onClick={() => {
                            setNotifOpen(false);
                            navigate(n.kind === 'milestone_completed' ? '/learn' : '/reputation');
                          }}
                        >
                          <span className="rr-mono rr-popover-repo">
                            {n.kind.replaceAll('_', ' ')}{!n.is_read ? ' · NEW' : ''}
                          </span>
                          <span className="rr-popover-title">{n.title}</span>
                        </button>
                      ))}
                      {notifications.map((n) => (
                        <button
                          key={n.id}
                          type="button"
                          className="rr-popover-item"
                          onClick={() => {
                            setNotifOpen(false);
                            navigate(`/repo/${n.repoId}`);
                          }}
                        >
                          <span className="rr-mono rr-popover-repo">{n.repoName} · #{n.number}</span>
                          <span className="rr-popover-title">{n.title}</span>
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>

            <button
              type="button"
              className="rr-icon-btn"
              onClick={toggleTheme}
              aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
              title={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
            >
              {theme === 'dark' ? <IconSun size={16} /> : <IconMoon size={16} />}
            </button>

            {user ? (
              <div className="rr-popover-wrap" ref={accountRef}>
                <button
                  type="button"
                  className="rr-avatar-btn"
                  onClick={() => setAccountOpen((v) => !v)}
                  aria-label="Open account menu"
                  aria-expanded={accountOpen}
                >
                  {(user.email || 'U')[0].toUpperCase()}
                </button>
                {accountOpen && (
                  <div className="rr-popover rr-account-popover">
                    <div className="rr-account-id">
                      <strong>{user.email}</strong>
                      <small>Contributor account</small>
                    </div>
                    <Link to="/onboarding" onClick={() => setAccountOpen(false)}>Profile &amp; Skills</Link>
                    <Link to="/workspace" onClick={() => setAccountOpen(false)}>Contribution Workspace</Link>
                    <Link to="/saved" onClick={() => setAccountOpen(false)}>Saved &amp; Watched</Link>
                    <Link to="/maintainer" onClick={() => setAccountOpen(false)}>Maintainer Portal</Link>
                    <Link to="/settings" onClick={() => setAccountOpen(false)}>Settings</Link>
                    <button type="button" className="rr-signout-btn" onClick={handleLogout}>
                      Sign out
                    </button>
                  </div>
                )}
              </div>
            ) : (
              <button
                type="button"
                className="rr-btn rr-btn-primary rr-btn-sm"
                onClick={() => setAuthModalOpen(true)}
              >
                Sign in
              </button>
            )}
          </div>
        </header>

        <main className="rr-content">
          {(title || actions) && (
            <div className="rr-page-header">
              <div>
                {title && <h1>{title}</h1>}
                {subtitle && <p>{subtitle}</p>}
              </div>
              {actions && <div className="rr-page-actions">{actions}</div>}
            </div>
          )}
          <div className="rr-page-enter">{children}</div>
        </main>

        <SiteFooter />
      </div>

      <CommandPalette />
      <RepoPreviewDrawer />
      <AuthModal />
      <ToastContainer />
    </div>
  );
}
