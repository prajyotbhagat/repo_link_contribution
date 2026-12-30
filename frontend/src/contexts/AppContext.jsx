import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { fetchRepos, fetchSyncSnapshot, starRepo, unstarRepo } from '../api';
import { useAuth } from './auth';
import { AppContext } from './app';
import { computeLanguageStats, computeTopicStats } from '../utils/repos';
import { emitRadarEvent, RADAR_EVENTS } from '../utils/radarEvents';

const STORAGE_KEYS = {
  theme: 'reporadar:theme',
  sidebar: 'reporadar:sidebar-collapsed',
  recent: 'reporadar:recent-repos',
  history: 'reporadar:search-history',
  collections: 'reporadar:collections',
};

function readStorage(key, fallback) {
  try {
    const raw = localStorage.getItem(key);
    return raw ? JSON.parse(raw) : fallback;
  } catch {
    return fallback;
  }
}

function writeStorage(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // ignore quota errors
  }
}

export function AppProvider({ children }) {
  const { user } = useAuth();
  const [theme, setTheme] = useState(() => {
    try {
      const saved = localStorage.getItem(STORAGE_KEYS.theme);
      return saved === 'light' ? 'light' : 'dark';
    } catch {
      return 'dark';
    }
  });
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() => readStorage(STORAGE_KEYS.sidebar, false));
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [commandOpen, setCommandOpen] = useState(false);
  const [authModalOpen, setAuthModalOpen] = useState(false);
  const [previewRepo, setPreviewRepo] = useState(null);

  const [repos, setRepos] = useState([]);
  const [reposLoading, setReposLoading] = useState(true);
  const [reposError, setReposError] = useState('');
  const [starredIds, setStarredIds] = useState(() => new Set());

  const [recentRepos, setRecentRepos] = useState(() => readStorage(STORAGE_KEYS.recent, []));
  const [searchHistory, setSearchHistory] = useState(() => readStorage(STORAGE_KEYS.history, []));
  const [collections, setCollections] = useState(() =>
    readStorage(STORAGE_KEYS.collections, { 'Build With': [], 'Watchlist': [] })
  );
  const [toasts, setToasts] = useState([]);
  const [syncSnapshot, setSyncSnapshot] = useState(null);
  const [syncVersion, setSyncVersion] = useState(0);

  const prevUserIdRef = useRef(undefined);
  const lastStateVersionRef = useRef(null);
  const seenNotifIdsRef = useRef(new Set());
  const snapshotInitializedRef = useRef(false);

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
    try {
      localStorage.setItem(STORAGE_KEYS.theme, theme);
    } catch {
      // ignore
    }
  }, [theme]);

  useEffect(() => {
    writeStorage(STORAGE_KEYS.sidebar, sidebarCollapsed);
  }, [sidebarCollapsed]);

  const addToast = useCallback((text, type = 'info') => {
    if (!text) return;
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    setToasts((prev) => [...prev.slice(-3), { id, text, type }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 3600);
  }, []);

  const dismissToast = useCallback((id) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const refreshCatalog = useCallback(async ({ silent = false } = {}) => {
    if (!silent) {
      setReposLoading(true);
      setReposError('');
    }
    try {
      const data = await fetchRepos('', '', 150);
      const list = Array.isArray(data) ? data : [];
      setRepos(list);
      setStarredIds(new Set(list.filter((r) => r.is_starred).map((r) => r.id)));
      setReposError('');
    } catch (err) {
      setReposError(err.message || 'Failed to load repositories.');
    } finally {
      if (!silent) setReposLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    fetchRepos('', '', 150)
      .then((data) => {
        if (!active) return;
        const list = Array.isArray(data) ? data : [];
        setRepos(list);
        setStarredIds(new Set(list.filter((r) => r.is_starred).map((r) => r.id)));
        setReposError('');
      })
      .catch((err) => {
        if (active) setReposError(err.message || 'Failed to load repositories.');
      })
      .finally(() => {
        if (active) setReposLoading(false);
      });
    return () => { active = false; };
  }, []);

  // Refresh starred flags cleanly when user signs in/out
  useEffect(() => {
    if (user === undefined) return;
    const nextId = user?.id ?? null;
    if (prevUserIdRef.current === undefined) {
      prevUserIdRef.current = nextId;
      return;
    }
    if (prevUserIdRef.current === nextId) return;
    prevUserIdRef.current = nextId;
    refreshCatalog({ silent: true });
    if (!nextId) {
      lastStateVersionRef.current = null;
      seenNotifIdsRef.current = new Set();
      snapshotInitializedRef.current = false;
      Promise.resolve().then(() => {
        setSyncSnapshot(null);
        setSyncVersion(0);
      });
    }
  }, [user, refreshCatalog]);

  const refreshSyncSnapshot = useCallback(async ({ announce = true } = {}) => {
    if (!user) return null;
    try {
      const snap = await fetchSyncSnapshot();
      setSyncSnapshot(snap);
      const nextVer = Number(snap?.state_version ?? 0);
      const notifs = snap?.notifications?.results || [];

      if (!snapshotInitializedRef.current) {
        snapshotInitializedRef.current = true;
        lastStateVersionRef.current = nextVer;
        notifs.forEach((n) => seenNotifIdsRef.current.add(n.id));
        return snap;
      }

      const versionAdvanced = lastStateVersionRef.current !== null && nextVer > lastStateVersionRef.current;
      if (versionAdvanced) {
        lastStateVersionRef.current = nextVer;
        setSyncVersion((v) => v + 1);
      }

      if (announce) {
        const freshUnread = notifs.filter((n) => !n.is_read && !seenNotifIdsRef.current.has(n.id));
        if (freshUnread.length > 0) {
          freshUnread.slice(0, 3).forEach((n) => {
            seenNotifIdsRef.current.add(n.id);
            const toastType = n.kind === 'sync_failed' || n.kind === 'score_reversed' ? 'error' : 'success';
            addToast(n.title, toastType);
          });
          if (freshUnread.some((n) => ['milestone_completed', 'badge_earned', 'points_awarded', 'commit_registered', 'contribution_verified'].includes(n.kind))) {
            emitRadarEvent(RADAR_EVENTS.CONTRIBUTION_COMPLETE, {
              targetId: `live:${freshUnread[0].id}`,
            });
          }
          if (!versionAdvanced) setSyncVersion((v) => v + 1);
        }
      }
      notifs.forEach((n) => seenNotifIdsRef.current.add(n.id));
      return snap;
    } catch {
      return null;
    }
  }, [user, addToast]);

  // Live visibility-aware polling for authenticated users
  useEffect(() => {
    if (!user) return undefined;
    let active = true;
    const initialKick = setTimeout(() => {
      if (active) refreshSyncSnapshot({ announce: false });
    }, 0);

    const intervalMs = 20000;
    const timer = setInterval(() => {
      if (!active) return;
      if (typeof document !== 'undefined' && document.visibilityState === 'hidden') return;
      refreshSyncSnapshot({ announce: true });
    }, intervalMs);

    const onVisible = () => {
      if (active && typeof document !== 'undefined' && document.visibilityState === 'visible') {
        refreshSyncSnapshot({ announce: true });
      }
    };
    if (typeof document !== 'undefined' && document.addEventListener) {
      document.addEventListener('visibilitychange', onVisible);
    }

    return () => {
      active = false;
      clearTimeout(initialKick);
      clearInterval(timer);
      if (typeof document !== 'undefined' && document.removeEventListener) {
        document.removeEventListener('visibilitychange', onVisible);
      }
    };
  }, [user, refreshSyncSnapshot]);

  // Global Cmd/Ctrl + K command palette shortcut
  useEffect(() => {
    const onKeyDown = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setCommandOpen((prev) => !prev);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const recordRecentRepo = useCallback((repo) => {
    if (!repo?.id) return;
    const entry = {
      id: repo.id,
      full_name: repo.full_name,
      name: repo.name,
      owner: repo.owner,
      description: repo.description,
      language: repo.language,
      stars: repo.stars,
      forks: repo.forks,
      open_issues: repo.open_issues,
      final_score: repo.final_score,
      last_commit: repo.last_commit,
      topics: repo.topics || [],
      repo_url: repo.repo_url,
      viewedAt: new Date().toISOString(),
    };
    setRecentRepos((prev) => {
      const next = [entry, ...prev.filter((r) => r.id !== repo.id)].slice(0, 16);
      writeStorage(STORAGE_KEYS.recent, next);
      return next;
    });
    emitRadarEvent(RADAR_EVENTS.REPO_OPEN, {
      targetId: String(repo.id),
      name: repo.full_name,
      language: repo.language || '',
    });
  }, []);

  const clearRecentRepos = useCallback(() => {
    setRecentRepos([]);
    writeStorage(STORAGE_KEYS.recent, []);
  }, []);

  const recordSearch = useCallback((term) => {
    const clean = String(term || '').trim();
    if (!clean) return;
    setSearchHistory((prev) => {
      const next = [clean, ...prev.filter((item) => item.toLowerCase() !== clean.toLowerCase())].slice(0, 8);
      writeStorage(STORAGE_KEYS.history, next);
      return next;
    });
    emitRadarEvent(RADAR_EVENTS.SEARCH, { query: clean, targetId: clean.toLowerCase() });
  }, []);

  const clearSearchHistory = useCallback(() => {
    setSearchHistory([]);
    writeStorage(STORAGE_KEYS.history, []);
  }, []);

  const toggleStarRepo = useCallback(
    async (repo) => {
      if (!user) {
        setAuthModalOpen(true);
        addToast('Sign in to star repositories and receive issue alerts.', 'error');
        return false;
      }
      const currentlyStarred = starredIds.has(repo.id) || !!repo.is_starred;
      try {
        if (currentlyStarred) await unstarRepo(repo.id);
        else await starRepo(repo.id);

        setStarredIds((prev) => {
          const next = new Set(prev);
          if (currentlyStarred) next.delete(repo.id);
          else next.add(repo.id);
          return next;
        });
        setRepos((prev) =>
          prev.map((item) => (item.id === repo.id ? { ...item, is_starred: !currentlyStarred } : item))
        );
        setPreviewRepo((prev) =>
          prev && prev.id === repo.id ? { ...prev, is_starred: !currentlyStarred } : prev
        );
        addToast(
          currentlyStarred
            ? `Removed ${repo.full_name} from issue notifications.`
            : `Starred ${repo.full_name} for issue notifications.`,
          'success'
        );
        if (!currentlyStarred) {
          emitRadarEvent(RADAR_EVENTS.REPO_SAVE, {
            targetId: String(repo.id),
            name: repo.full_name,
          });
        }
        return !currentlyStarred;
      } catch (err) {
        addToast(err.message || 'Could not update star status.', 'error');
        return currentlyStarred;
      }
    },
    [user, starredIds, addToast]
  );

  const toggleCollectionRepo = useCallback(
    (collectionName, repoId) => {
      setCollections((prev) => {
        const list = prev[collectionName] || [];
        const exists = list.includes(repoId);
        const updated = exists ? list.filter((id) => id !== repoId) : [...list, repoId];
        const next = { ...prev, [collectionName]: updated };
        writeStorage(STORAGE_KEYS.collections, next);
        addToast(
          exists ? `Removed from "${collectionName}".` : `Added to "${collectionName}".`,
          'success'
        );
        return next;
      });
    },
    [addToast]
  );

  const createCollection = useCallback(
    (name) => {
      const clean = String(name || '').trim();
      if (!clean) return;
      setCollections((prev) => {
        if (prev[clean]) return prev;
        const next = { ...prev, [clean]: [] };
        writeStorage(STORAGE_KEYS.collections, next);
        addToast(`Created collection "${clean}".`, 'success');
        return next;
      });
    },
    [addToast]
  );

  const languageStats = useMemo(() => computeLanguageStats(repos), [repos]);
  const topicStats = useMemo(() => computeTopicStats(repos), [repos]);
  const starredRepos = useMemo(
    () => (user ? repos.filter((r) => starredIds.has(r.id) || r.is_starred) : []),
    [repos, starredIds, user]
  );

  const value = {
    theme,
    setTheme,
    toggleTheme: () => setTheme((t) => (t === 'dark' ? 'light' : 'dark')),
    sidebarCollapsed,
    setSidebarCollapsed,
    toggleSidebar: () => setSidebarCollapsed((c) => !c),
    mobileNavOpen,
    setMobileNavOpen,
    commandOpen,
    setCommandOpen,
    authModalOpen,
    setAuthModalOpen,
    previewRepo,
    setPreviewRepo,
    repos,
    setRepos,
    starredIds,
    reposLoading,
    reposError,
    refreshCatalog,
    languageStats,
    topicStats,
    starredRepos,
    recentRepos,
    recordRecentRepo,
    clearRecentRepos,
    searchHistory,
    recordSearch,
    clearSearchHistory,
    collections,
    toggleCollectionRepo,
    createCollection,
    toggleStarRepo,
    toasts,
    addToast,
    dismissToast,
    syncSnapshot,
    syncVersion,
    refreshSyncSnapshot,
  };

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}
