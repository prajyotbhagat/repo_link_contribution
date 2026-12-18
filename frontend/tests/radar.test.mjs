import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { after, before, describe, it } from 'node:test';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { createServer } from 'vite';

let viteServer;
let apiMod;
let eventsMod;
let spriteMod;
let spriteDataMod;
let widgetMod;
let AuthContext;
let AppContext;

function setupGlobals() {
  const store = new Map();
  const sess = new Map();
  globalThis.localStorage = {
    getItem: (k) => (store.has(k) ? store.get(k) : null),
    setItem: (k, v) => store.set(k, String(v)),
    removeItem: (k) => store.delete(k),
  };
  globalThis.sessionStorage = {
    getItem: (k) => (sess.has(k) ? sess.get(k) : null),
    setItem: (k, v) => sess.set(k, String(v)),
    removeItem: (k) => sess.delete(k),
  };
  globalThis.window = {
    location: { search: '', pathname: '/', hash: '#/' },
    innerWidth: 1280,
    innerHeight: 800,
    history: { replaceState: () => {} },
    dispatchEvent: () => {},
    addEventListener: () => {},
    removeEventListener: () => {},
  };
  globalThis.document = {
    addEventListener: () => {},
    removeEventListener: () => {},
    documentElement: { setAttribute: () => {} },
  };
  globalThis.fetch = async () => ({ ok: true, status: 200, json: async () => ({}) });
}

describe('Radar Interactive Companion', () => {
  before(async () => {
    setupGlobals();
    viteServer = await createServer({
      root: path.resolve(import.meta.dirname, '..'),
      server: { middlewareMode: true },
      appType: 'custom',
      logLevel: 'silent',
    });
    apiMod = await viteServer.ssrLoadModule('/src/api.js');
    eventsMod = await viteServer.ssrLoadModule('/src/utils/radarEvents.js');
    spriteMod = await viteServer.ssrLoadModule('/src/components/radar/RadarSprite.jsx');
    spriteDataMod = await viteServer.ssrLoadModule('/src/components/radar/radarSprites.js');
    widgetMod = await viteServer.ssrLoadModule('/src/components/radar/RadarWidget.jsx');
    AuthContext = (await viteServer.ssrLoadModule('/src/contexts/context.js')).AuthContext;
    AppContext = (await viteServer.ssrLoadModule('/src/contexts/app.js')).AppContext;
  });

  after(async () => {
    await viteServer?.close();
  });

  function wrap(node, user = null) {
    return React.createElement(
      AuthContext.Provider,
      { value: { user, loading: false } },
      React.createElement(
        AppContext.Provider,
        {
          value: {
            repos: [],
            recentRepos: [{ full_name: 'octo/demo', language: 'Python' }],
            starredRepos: [],
            addToast: () => {},
          },
        },
        React.createElement(MemoryRouter, { initialEntries: ['/'] }, node)
      )
    );
  }

  it('publishes and deduplicates Radar domain events cleanly', () => {
    const received = [];
    const unsub = eventsMod.subscribeRadarEvents((ev) => received.push(ev));

    eventsMod.emitRadarEvent(eventsMod.RADAR_EVENTS.REPO_OPEN, { targetId: '42', name: 'octo/demo' });
    // Duplicate within 1.2s is suppressed
    eventsMod.emitRadarEvent(eventsMod.RADAR_EVENTS.REPO_OPEN, { targetId: '42', name: 'octo/demo' });
    eventsMod.emitRadarEvent(eventsMod.RADAR_EVENTS.REPO_SAVE, { targetId: '42', name: 'octo/demo' });

    unsub();
    assert.equal(received.length, 2);
    assert.equal(received[0].type, 'repo_open');
    assert.equal(received[1].type, 'repo_save');
  });

  it('supports all 12 Octocat expressions and verifies sprite files exist on disk', () => {
    const expected = [
      'idle', 'happy', 'excited', 'thinking', 'curious',
      'sleeping', 'eating', 'walking', 'running', 'celebrating', 'sad', 'love',
    ];
    assert.deepEqual(spriteDataMod.RADAR_EXPRESSIONS, expected);

    for (const expr of expected) {
      const html = renderToStaticMarkup(React.createElement(spriteMod.default, { expression: expr, size: 72 }));
      assert.ok(html.length > 20, `Expected non-empty markup for expression ${expr}`);
    }

    const publicDir = path.resolve(import.meta.dirname, '../public/radar');
    for (const file of ['idle-strip.png', 'walk-strip.png', 'run-strip.png', 'happy.png', 'sleeping.png', 'pet-house.png']) {
      assert.ok(fs.existsSync(path.join(publicDir, file)), `Missing sprite file ${file}`);
    }
  });

  it('sends companion chat, event, and profile API calls with proper paths', async () => {
    const calls = [];
    globalThis.localStorage.setItem('access_token', 'jwt-radar');
    globalThis.fetch = async (url, opts) => {
      calls.push({ url, opts });
      return { ok: true, status: 200, json: async () => ({ message: 'Hi!', mood: 'happy' }) };
    };

    await apiMod.sendCompanionChat({ message: 'Find Python AI repos', context: { page: '/' } });
    await apiMod.sendCompanionEvent({ event_type: 'repo_save', target_id: '1' });
    await apiMod.fetchCompanionProfile();
    await apiMod.updateCompanionProfile({ personalization_enabled: false });
    await apiMod.clearCompanionHistory();

    assert.match(calls[0].url, /\/api\/companion\/chat\/$/);
    assert.equal(calls[0].opts.method, 'POST');
    assert.match(calls[1].url, /\/api\/companion\/event\/$/);
    assert.match(calls[2].url, /\/api\/companion\/profile\/$/);
    assert.equal(calls[3].opts.method, 'PATCH');
    assert.equal(calls[4].opts.method, 'DELETE');
  });

  it('renders RadarWidget cleanly in both unauthenticated and authenticated states with mobile CSS', () => {
    const guestHtml = renderToStaticMarkup(wrap(React.createElement(widgetMod.default), null));
    assert.match(guestHtml, /rr-radar-root/);
    assert.match(guestHtml, /Chat with Radar Octocat/);

    const authedHtml = renderToStaticMarkup(wrap(React.createElement(widgetMod.default), { id: 1, email: 'dev@example.com' }));
    assert.match(authedHtml, /rr-radar-root/);

    const css = fs.readFileSync(path.resolve(import.meta.dirname, '../src/index.css'), 'utf8');
    assert.match(css, /\.rr-radar-panel/);
    assert.match(css, /@media \(max-width: 640px\)/);
  });
});
