import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { after, before, describe, it } from 'node:test';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { createServer } from 'vite';

let viteServer;
let apiMod;
let repMod;
let dashMod;
let discoverMod;
let learnMod;
let trackerMod;
let primitivesMod;
let AuthContext;
let AppContext;

function installBrowserGlobals(mockFetch) {
  const storage = new Map();
  globalThis.localStorage = {
    getItem: (k) => (storage.has(k) ? storage.get(k) : null),
    setItem: (k, v) => storage.set(k, String(v)),
    removeItem: (k) => storage.delete(k),
  };
  globalThis.window = {
    location: { search: '', pathname: '/', hash: '#/reputation', assign: () => {} },
    history: { replaceState: () => {} },
    dispatchEvent: () => {},
    addEventListener: () => {},
    removeEventListener: () => {},
    CustomEvent: class CustomEvent {
      constructor(name) {
        this.name = name;
      }
    },
  };
  globalThis.document = {
    addEventListener: () => {},
    removeEventListener: () => {},
    documentElement: { setAttribute: () => {} },
  };
  globalThis.fetch = mockFetch;
}

describe('RepoRadar Reputation Frontend', () => {
  before(async () => {
    installBrowserGlobals(async () => ({ ok: true, status: 200, json: async () => ({}) }));
    viteServer = await createServer({
      root: path.resolve(import.meta.dirname, '..'),
      server: { middlewareMode: true },
      appType: 'custom',
      logLevel: 'silent',
    });
    apiMod = await viteServer.ssrLoadModule('/src/api.js');
    repMod = await viteServer.ssrLoadModule('/src/pages/Reputation.jsx');
    dashMod = await viteServer.ssrLoadModule('/src/pages/Dashboard.jsx');
    discoverMod = await viteServer.ssrLoadModule('/src/pages/Discover.jsx');
    learnMod = await viteServer.ssrLoadModule('/src/pages/LearnGuide.jsx');
    trackerMod = await viteServer.ssrLoadModule('/src/pages/SavedTracker.jsx');
    primitivesMod = await viteServer.ssrLoadModule('/src/components/ui/Primitives.jsx');
    AuthContext = (await viteServer.ssrLoadModule('/src/contexts/context.js')).AuthContext;
    AppContext = (await viteServer.ssrLoadModule('/src/contexts/app.js')).AppContext;
  });

  after(async () => {
    await viteServer?.close();
  });

  function wrapProviders(node, { user = null } = {}) {
    const authVal = {
      user,
      loading: false,
      login: async () => {},
      register: async () => {},
      logout: async () => {},
      refreshUser: async () => {},
    };
    const appVal = {
      theme: 'dark',
      toggleTheme: () => {},
      setTheme: () => {},
      sidebarCollapsed: false,
      toggleSidebar: () => {},
      setSidebarCollapsed: () => {},
      mobileNavOpen: false,
      setMobileNavOpen: () => {},
      commandOpen: false,
      setCommandOpen: () => {},
      authModalOpen: false,
      setAuthModalOpen: () => {},
      starredRepos: [],
      repos: [
        {
          id: 1,
          name: 'reporadar',
          owner: 'octo',
          full_name: 'octo/reporadar',
          description: 'Open-source discovery engine',
          language: 'Python',
          stars: 1200,
          forks: 140,
          open_issues: 12,
          final_score: 91.5,
          activity_score: 88,
          doc_score: 82,
          maintenance_score: 90,
          beginner_score: 75,
          topics: ['python', 'django'],
          recent_issues_count: 2,
          repo_url: 'https://github.com/octo/reporadar',
        },
      ],
      starredIds: new Set(),
      reposLoading: false,
      reposError: '',
      languageStats: [{ language: 'Python', count: 1, share: 100, stars: 1200, avgScore: 91.5, color: '#3572A5' }],
      topicStats: [{ topic: 'python', count: 1 }, { topic: 'django', count: 1 }],
      recentRepos: [],
      searchHistory: [],
      recordRecentRepo: () => {},
      recordSearch: () => {},
      clearSearchHistory: () => {},
      collections: { 'Build With': [] },
      toggleCollectionRepo: () => {},
      toggleStarRepo: async () => false,
      toasts: [],
      addToast: () => {},
      dismissToast: () => {},
      previewRepo: null,
      setPreviewRepo: () => {},
    };
    return React.createElement(
      AuthContext.Provider,
      { value: authVal },
      React.createElement(AppContext.Provider, { value: appVal }, node)
    );
  }

  it('builds correct API URLs for leaderboard scopes, languages, topics, and contribution filters', async () => {
    const calls = [];
    globalThis.localStorage.setItem('access_token', 'jwt-token');
    globalThis.fetch = async (url, opts) => {
      calls.push({ url, opts });
      return { ok: true, status: 200, json: async () => ({ results: [], total_pages: 1 }) };
    };

    await apiMod.fetchLeaderboard({ scope: '90d', page: 2, search: 'octo', sort: 'contributions' });
    await apiMod.fetchLeaderboard({ language: 'Python', page: 1 });
    await apiMod.fetchLeaderboard({ topic: 'django', page: 1 });
    await apiMod.fetchDeveloperContributions('octocat', { page: 3, status: 'verified', type: 'merged_pr' });
    await apiMod.markReputationNotificationsRead([1, 2]);

    assert.match(calls[0].url, /\/api\/leaderboard\/90-days\/\?page=2&page_size=25&search=octo&sort=contributions$/);
    assert.equal(calls[0].opts.headers.Authorization, 'Bearer jwt-token');
    assert.match(calls[1].url, /\/api\/leaderboard\/languages\/Python\//);
    assert.match(calls[2].url, /\/api\/leaderboard\/topics\/django\//);
    assert.match(calls[3].url, /\/api\/developers\/octocat\/contributions\/\?page=3&page_size=15&sort=newest&status=verified&type=merged_pr$/);
    assert.match(calls[4].url, /\/api\/developers\/me\/notifications\/mark-read\/$/);
    assert.equal(calls[4].opts.method, 'POST');
  });

  it('renders Leaderboard loading skeletons, filter tabs, sort options, and search controls', () => {
    const html = renderToStaticMarkup(
      wrapProviders(
        React.createElement(
          MemoryRouter,
          { initialEntries: ['/leaderboard'] },
          React.createElement(
            Routes,
            null,
            React.createElement(Route, { path: '/leaderboard', element: React.createElement(repMod.Leaderboard) })
          )
        )
      )
    );
    assert.match(html, /Developer Leaderboard/);
    assert.match(html, /Global/);
    assert.match(html, /Monthly/);
    assert.match(html, /90 Days/);
    assert.match(html, /By Language/);
    assert.match(html, /By Topic/);
    assert.match(html, /Search developers/);
    assert.match(html, /rr-skeleton-card/);
  });

  it('renders ReputationDashboard sign-in and connect states', () => {
    const signedOutHtml = renderToStaticMarkup(
      wrapProviders(
        React.createElement(
          MemoryRouter,
          { initialEntries: ['/reputation'] },
          React.createElement(repMod.ReputationDashboard)
        ),
        { user: null }
      )
    );
    assert.match(signedOutHtml, /Sign in to track your developer reputation/);

    const signedInHtml = renderToStaticMarkup(
      wrapProviders(
        React.createElement(
          MemoryRouter,
          { initialEntries: ['/reputation'] },
          React.createElement(repMod.ReputationDashboard)
        ),
        { user: { id: 1, email: 'dev@example.com' } }
      )
    );
    assert.match(signedInHtml, /Connect GitHub to start earning verified XP/);
  });

  it('renders PublicDeveloperProfile loading state and includes responsive media breakpoints in CSS', () => {
    const html = renderToStaticMarkup(
      wrapProviders(
        React.createElement(
          MemoryRouter,
          { initialEntries: ['/developers/octocat'] },
          React.createElement(
            Routes,
            null,
            React.createElement(Route, {
              path: '/developers/:username',
              element: React.createElement(repMod.PublicDeveloperProfile),
            })
          )
        )
      )
    );
    assert.match(html, /@octocat/);
    assert.match(html, /rr-skeleton-card/);

    const css = fs.readFileSync(path.resolve(import.meta.dirname, '../src/index.css'), 'utf8');
    assert.match(css, /@media \(max-width: 900px\)/);
    assert.match(css, /\.rr-rep-heatmap/);
    assert.match(css, /\.rr-leaderboard/);
  });

  it('renders Dashboard, Discover, and design system primitives cleanly', () => {
    const dashHtml = renderToStaticMarkup(
      wrapProviders(
        React.createElement(
          MemoryRouter,
          { initialEntries: ['/'] },
          React.createElement(dashMod.default)
        )
      )
    );
    assert.match(dashHtml, /Find your next favorite repository\./);
    assert.match(dashHtml, /octo\/reporadar|reporadar/);
    assert.match(dashHtml, /Explore trending/);

    const discoverHtml = renderToStaticMarkup(
      wrapProviders(
        React.createElement(
          MemoryRouter,
          { initialEntries: ['/discover'] },
          React.createElement(discoverMod.default)
        )
      )
    );
    assert.match(discoverHtml, /Discover Repositories/);
    assert.match(discoverHtml, /1<\/strong> repositories found/);

    const chartHtml = renderToStaticMarkup(
      React.createElement(
        primitivesMod.Tooltip,
        { content: 'AI score' },
        React.createElement(primitivesMod.BarChart, {
          items: [{ label: 'Python', value: 12 }],
        })
      )
    );
    assert.match(chartHtml, /role="tooltip"/);
    assert.match(chartHtml, /rr-bar-chart/);
  });

  it('calls new automation API endpoints and renders LearnGuide cleanly', async () => {
    const calls = [];
    globalThis.localStorage.setItem('access_token', 'jwt-token');
    globalThis.fetch = async (url, opts) => {
      calls.push({ url, opts });
      return { ok: true, status: 200, json: async () => ({}) };
    };

    await apiMod.fetchSyncSnapshot();
    await apiMod.fetchGitHubSyncStatus();
    await apiMod.retryGitHubSync();
    await apiMod.fetchLearningMilestones();
    await apiMod.completeLearningMilestone('explore-open-source-basics');
    await apiMod.fetchGuideProgress(42);
    await apiMod.updateGuideStepProgress(42, 0, true);
    await apiMod.fetchScoreBreakdown();

    assert.match(calls[0].url, /\/api\/sync\/snapshot\/$/);
    assert.match(calls[1].url, /\/api\/github\/sync\/status\/$/);
    assert.match(calls[2].url, /\/api\/github\/sync\/retry\/$/);
    assert.equal(calls[2].opts.method, 'POST');
    assert.match(calls[3].url, /\/api\/learning\/milestones\/$/);
    assert.match(calls[4].url, /\/api\/learning\/milestones\/explore-open-source-basics\/complete\/$/);
    assert.match(calls[5].url, /\/api\/learning\/guides\/42\/progress\/$/);
    assert.match(calls[6].url, /\/api\/learning\/guides\/42\/progress\/$/);
    assert.equal(calls[6].opts.method, 'POST');
    assert.match(calls[7].url, /\/api\/reputation\/score-breakdown\/$/);

    const learnHtml = renderToStaticMarkup(
      wrapProviders(
        React.createElement(
          MemoryRouter,
          { initialEntries: ['/learn'] },
          React.createElement(learnMod.default)
        ),
        { user: null }
      )
    );
    assert.match(learnHtml, /Learn with Guide/);
    assert.match(learnHtml, /Sign in to track your Learn with Guide journey/);
  });

  it('renders single unified sidebar and redesigned Contribution Tracker cleanly', () => {
    const html = renderToStaticMarkup(
      wrapProviders(
        React.createElement(
          MemoryRouter,
          { initialEntries: ['/tracker'] },
          React.createElement(trackerMod.default, { initial: 'in_progress' })
        ),
        { user: null }
      )
    );
    // Exactly ONE sidebar rendered (no duplicate desktop/mobile sidebar)
    const asideMatches = html.match(/<aside\b/g) || [];
    assert.equal(asideMatches.length, 1);
    assert.match(html, /Dashboard/);
    assert.match(html, /Explore Repositories/);
    assert.match(html, /Contribution Tracker/);
    assert.match(html, /Learn with Guide/);
    assert.match(html, /Leaderboard/);
    assert.match(html, /Achievements/);
    assert.match(html, /Profile/);
    assert.match(html, /Settings/);
    // Segmented tracker tabs and KPIs
    assert.match(html, /Watched Repositories/);
    assert.match(html, /Saved Issues &amp; Progress/);
    assert.match(html, /In Progress/);
    assert.match(html, /Under Review/);
    assert.match(html, /Merged/);
    assert.match(html, /Tracked Repositories/);
    assert.match(html, /Active Contributions/);
  });
});
