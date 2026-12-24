import assert from 'node:assert/strict';
import path from 'node:path';
import { after, before, describe, it } from 'node:test';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { createServer } from 'vite';

let viteServer;
let apiMod;
let livePageMod;
let liveResultMod;
let AuthContext;
let AppContext;

function installGlobals() {
  const store = new Map();
  globalThis.localStorage = {
    getItem: (k) => (store.has(k) ? store.get(k) : null),
    setItem: (k, v) => store.set(k, String(v)),
    removeItem: (k) => store.delete(k),
  };
  globalThis.window = {
    location: { search: '', pathname: '/', hash: '#/live-search' },
    history: { replaceState: () => {} },
    dispatchEvent: () => {},
    addEventListener: () => {},
    removeEventListener: () => {},
    CustomEvent: class CustomEvent {
      constructor(name) { this.name = name; }
    },
  };
  globalThis.document = {
    addEventListener: () => {},
    removeEventListener: () => {},
    documentElement: { setAttribute: () => {} },
  };
  globalThis.fetch = async () => ({ ok: true, status: 200, json: async () => ({}) });
}

function wrap(node) {
  return React.createElement(
    AuthContext.Provider,
    { value: { user: null, loading: false, logout: async () => {} } },
    React.createElement(
      AppContext.Provider,
      {
        value: {
          theme: 'dark',
          toggleTheme: () => {},
          sidebarCollapsed: false,
          toggleSidebar: () => {},
          mobileNavOpen: false,
          setMobileNavOpen: () => {},
          commandOpen: false,
          setCommandOpen: () => {},
          authModalOpen: false,
          setAuthModalOpen: () => {},
          starredRepos: [],
          toasts: [],
          addToast: () => {},
          dismissToast: () => {},
          previewRepo: null,
          setPreviewRepo: () => {},
        },
      },
      React.createElement(MemoryRouter, { initialEntries: ['/live-search'] }, node)
    )
  );
}

describe('Live GitHub Repository Search', () => {
  before(async () => {
    installGlobals();
    viteServer = await createServer({
      root: path.resolve(import.meta.dirname, '..'),
      server: { middlewareMode: true },
      appType: 'custom',
      logLevel: 'silent',
    });
    apiMod = await viteServer.ssrLoadModule('/src/api.js');
    livePageMod = await viteServer.ssrLoadModule('/src/pages/LiveSearch.jsx');
    liveResultMod = await viteServer.ssrLoadModule('/src/components/live/LiveRepoResult.jsx');
    AuthContext = (await viteServer.ssrLoadModule('/src/contexts/context.js')).AuthContext;
    AppContext = (await viteServer.ssrLoadModule('/src/contexts/app.js')).AppContext;
  });

  after(async () => {
    await viteServer?.close();
  });

  it('constructs live search, refresh, commits, contributors, and suggest API URLs', async () => {
    const urls = [];
    globalThis.fetch = async (url) => {
      urls.push(url);
      return { ok: true, status: 200, json: async () => ({}) };
    };

    await apiMod.searchLiveRepository('facebook/react', { refresh: true });
    await apiMod.fetchLiveRepoCommits('vercel/next.js', 2, 10);
    await apiMod.fetchLiveRepoContributors('microsoft/vscode', 3, 12);
    await apiMod.suggestLiveRepositories('react');

    assert.match(urls[0], /\/api\/repositories\/search\?name=facebook%2Freact&refresh=true$/);
    assert.match(urls[1], /\/api\/repositories\/commits\?name=vercel%2Fnext\.js&page=2&per_page=10$/);
    assert.match(urls[2], /\/api\/repositories\/contributors\?name=microsoft%2Fvscode&page=3&per_page=12$/);
    assert.match(urls[3], /\/api\/repositories\/suggest\?q=react$/);
  });

  it('renders LiveSearch empty state and example chips', () => {
    const html = renderToStaticMarkup(wrap(React.createElement(livePageMod.default)));
    assert.match(html, /Live GitHub Search/);
    assert.match(html, /facebook\/react/);
    assert.match(html, /vercel\/next\.js/);
    assert.match(html, /microsoft\/vscode/);
  });

  it('renders LiveRepoResult with stats, languages, commits, and contributors', () => {
    const sample = {
      full_name: 'facebook/react',
      description: 'UI library',
      html_url: 'https://github.com/facebook/react',
      visibility: 'public',
      default_branch: 'main',
      owner: { login: 'facebook', avatar_url: 'https://example.com/a.png', html_url: 'https://github.com/facebook' },
      language: 'JavaScript',
      languages: [{ name: 'JavaScript', bytes: 800, percentage: 80 }, { name: 'TypeScript', bytes: 200, percentage: 20 }],
      license: { key: 'mit', name: 'MIT License', spdx_id: 'MIT' },
      topics: ['react', 'frontend'],
      stargazers_count: 230000,
      forks_count: 47000,
      watchers_count: 6700,
      open_issues_count: 900,
      size_kb: 320000,
      contributors_count: 1600,
      updated_at: '2026-12-24T00:00:00Z',
      created_at: '2013-05-24T16:15:54Z',
      recent_activity: [{ id: '1', summary: 'Pushed 2 commits to main', actor: { login: 'octo', avatar_url: '' }, created_at: '2026-12-24T00:00:00Z' }],
      meta: { cached: false, fetched_at: '2026-12-24T00:00:00Z', rate_limit_remaining: 55 },
    };
    const html = renderToStaticMarkup(
      wrap(
        React.createElement(liveResultMod.default, {
          repo: sample,
          commits: [{ sha: 'abc1234', short_sha: 'abc1234', message: 'Fix hook timing', html_url: 'https://github.com/x', date: '2026-12-24T00:00:00Z', author: { login: 'octo', name: 'Octo' } }],
          contributors: [{ id: 1, login: 'octo', avatar_url: 'https://example.com/c.png', html_url: 'https://github.com/octo', contributions: 42 }],
        })
      )
    );
    assert.match(html, /facebook\/react/);
    assert.match(html, /Live from GitHub/);
    assert.match(html, /Fix hook timing/);
    assert.match(html, /@octo/);
    assert.match(html, /MIT/);
    assert.match(html, /#frontend/);
  });
});
