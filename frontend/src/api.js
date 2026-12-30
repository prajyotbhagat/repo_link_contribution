// API client with automatic JWT token refresh.
// In production, Amplify injects VITE_API_URL at build time. Normalize it so
// either `https://host` or `https://host/api` works without producing `//api`
// or `/api/api` URLs.
function normalizeApiBase(rawUrl) {
  if (!rawUrl) return '/api';

  const trimmed = rawUrl.trim().replace(/\/+$/, '');
  if (!trimmed) return '/api';
  return trimmed.endsWith('/api') ? trimmed : `${trimmed}/api`;
}

export const API_BASE = normalizeApiBase(import.meta.env.VITE_API_URL);

function getTokens() {
  return {
    access: localStorage.getItem('access_token'),
    refresh: localStorage.getItem('refresh_token'),
  };
}

function saveTokens({ access, refresh }) {
  if (access) localStorage.setItem('access_token', access);
  if (refresh) localStorage.setItem('refresh_token', refresh);
}

function clearTokens() {
  localStorage.removeItem('access_token');
  localStorage.removeItem('refresh_token');
}

let refreshPromise = null;

async function refreshAccessToken() {
  if (refreshPromise) return refreshPromise;

  const { refresh } = getTokens();
  if (!refresh) throw new Error('No refresh token');

  refreshPromise = (async () => {
    const res = await fetch(`${API_BASE}/auth/token/refresh/`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh }),
    });
    if (!res.ok) {
      clearTokens();
      throw new Error('Session expired');
    }
    const data = await res.json();
    saveTokens({ access: data.access, refresh: data.refresh });
    return data.access;
  })();

  try {
    return await refreshPromise;
  } finally {
    refreshPromise = null;
  }
}

export async function apiFetch(path, options = {}) {
  const isAuthEndpoint = path.startsWith('/auth/login/') || path.startsWith('/auth/register/');
  const { access } = getTokens();
  const headers = { 'Content-Type': 'application/json', ...(options.headers || {}) };
  if (access && !isAuthEndpoint) headers['Authorization'] = `Bearer ${access}`;

  let res = await fetch(`${API_BASE}${path}`, { ...options, headers });

  // If 401 on a non-login endpoint, try refreshing once (deduplicated across concurrent requests)
  if (res.status === 401 && !isAuthEndpoint) {
    try {
      const newAccess = await refreshAccessToken();
      headers['Authorization'] = `Bearer ${newAccess}`;
      res = await fetch(`${API_BASE}${path}`, { ...options, headers });
    } catch {
      clearTokens();
      window.dispatchEvent(new CustomEvent('reporadar:auth-expired'));
      throw new Error('Session expired. Please sign in again.');
    }
  }

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(data.detail || data.error || JSON.stringify(data));
    err.status = res.status;
    err.code = data.error || '';
    err.retryAfter = data.retry_after ?? null;
    err.rateLimitReset = data.rate_limit_reset ?? null;
    throw err;
  }
  return data;
}

export async function login(email, password) {
  const data = await apiFetch('/auth/login/', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  });
  saveTokens({ access: data.access, refresh: data.refresh });
  return data.user;
}

export async function register(email, password) {
  const data = await apiFetch('/auth/register/', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  });
  saveTokens({ access: data.access, refresh: data.refresh });
  return data.user;
}

export async function logout() {
  const { refresh } = getTokens();
  await apiFetch('/auth/logout/', { method: 'POST', body: JSON.stringify({ refresh }) }).catch(() => {});
  clearTokens();
}

export async function getMe() {
  if (!getTokens().access) return null;
  try {
    return await apiFetch('/auth/me/');
  } catch {
    return null;
  }
}

export const fetchRepos = (query = '', language = '', limit = 200, signal) =>
  apiFetch(
    `/repos/recommendations/?query=${encodeURIComponent(query)}&language=${encodeURIComponent(language)}&limit=${limit}`,
    signal ? { signal } : undefined
  );

export const searchLiveRepository = (
  name,
  { refresh = false, commitsPage = 1, contributorsPage = 1, signal } = {}
) => {
  const params = new URLSearchParams({ name: String(name || '').trim() });
  if (refresh) params.set('refresh', 'true');
  if (commitsPage > 1) params.set('commits_page', String(commitsPage));
  if (contributorsPage > 1) params.set('contributors_page', String(contributorsPage));
  return apiFetch(`/repositories/search?${params.toString()}`, signal ? { signal } : undefined);
};

export const fetchLiveRepoCommits = (name, page = 1, perPage = 10, signal) => {
  const params = new URLSearchParams({
    name: String(name || '').trim(),
    page: String(page),
    per_page: String(perPage),
  });
  return apiFetch(`/repositories/commits?${params.toString()}`, signal ? { signal } : undefined);
};

export const fetchLiveRepoContributors = (name, page = 1, perPage = 12, signal) => {
  const params = new URLSearchParams({
    name: String(name || '').trim(),
    page: String(page),
    per_page: String(perPage),
  });
  return apiFetch(`/repositories/contributors?${params.toString()}`, signal ? { signal } : undefined);
};

export const suggestLiveRepositories = (query, signal) =>
  apiFetch(
    `/repositories/suggest?q=${encodeURIComponent(String(query || '').trim())}`,
    signal ? { signal } : undefined
  );

export const fetchTopRepos = (limit = 200, signal) =>
  apiFetch(`/repos/top/?limit=${limit}`, signal ? { signal } : undefined);

export const fetchRepo = (id, signal) => apiFetch(`/repos/${id}/`, signal ? { signal } : undefined);

export const fetchRecentIssues = (id, signal) =>
  apiFetch(`/repos/${id}/recent_issues/`, signal ? { signal } : undefined);

export const starRepo = (id) => apiFetch(`/repos/${id}/star/`, { method: 'POST' });

export const unstarRepo = (id) => apiFetch(`/repos/${id}/unstar/`, { method: 'POST' });

export const startChat = (issue_id) =>
  apiFetch('/chat/start/', { method: 'POST', body: JSON.stringify({ issue_id }) });

export const sendChatMessage = (session_id, message) =>
  apiFetch(`/chat/${session_id}/message/`, { method: 'POST', body: JSON.stringify({ message }) });

export const fetchProfile = () => apiFetch('/profile/');
export const updateProfile = (data) => apiFetch('/profile/', { method: 'PATCH', body: JSON.stringify(data) });
export const fetchIssueMatches = () => apiFetch('/matches/issues/');
export const fetchMatches = ({ language = '', max_difficulty = 5, limit = 20 } = {}, signal) =>
  apiFetch(
    `/matches/?limit=${limit}&language=${encodeURIComponent(language)}&max_difficulty=${max_difficulty}`,
    signal ? { signal } : undefined
  );
export const fetchContributions = () => apiFetch('/contributions/');
export const trackContribution = (data) => apiFetch('/contributions/', { method: 'POST', body: JSON.stringify(data) });
export const updateContribution = (id, data) => apiFetch(`/contributions/${id}/`, { method: 'PATCH', body: JSON.stringify(data) });
export const saveIssue = (issueId, status = 'saved') =>
  apiFetch('/saved-issues/', { method: 'POST', body: JSON.stringify({ issue_id: issueId, status }) });
export const unsaveIssue = (repoId, issueId) =>
  apiFetch(`/repos/${repoId}/unsave_issue/`, { method: 'POST', body: JSON.stringify({ issue_id: issueId }) });
export const updateSavedIssue = (savedId, data) =>
  apiFetch(`/saved-issues/${savedId}/`, { method: 'PATCH', body: JSON.stringify(data) });
export const deleteSavedIssue = (savedId) =>
  apiFetch(`/saved-issues/${savedId}/`, { method: 'DELETE' });
export const fetchSavedIssues = () => apiFetch('/saved-issues/');
export const sendIssueFeedback = (issueId, kind) =>
  apiFetch(`/issues/${issueId}/feedback-kind/`, { method: 'POST', body: JSON.stringify({ kind }) });
export const fetchStructuredGuide = (issueId, force = false) =>
  apiFetch(`/issues/${issueId}/structured-guide/${force ? '?force=1' : ''}`);
export const sendGuideFeedback = (issueId, helpful) =>
  apiFetch(`/issues/${issueId}/feedback/`, { method: 'POST', body: JSON.stringify({ helpful }) });
export const claimRepository = (repository_id) =>
  apiFetch('/maintainer/claim/', { method: 'POST', body: JSON.stringify({ repository_id }) });
export const fetchMaintainerRepos = () => apiFetch('/maintainer/repositories/');
export const fetchMaintainerStats = (repoId) => apiFetch(`/maintainer/repositories/${repoId}/stats/`);
export const updateGuide = (issueId, guide) =>
  apiFetch(`/maintainer/issues/${issueId}/guide/`, { method: 'PATCH', body: JSON.stringify({ guide }) });

export const ingestRepoAgent = (repo_id) =>
  apiFetch(`/repos/${repo_id}/agent/ingest/`, { method: 'POST' });

export const checkAgentStatus = (repo_id, session_id) =>
  apiFetch(`/repos/${repo_id}/agent/ingest/?session_id=${session_id}`);

export const sendAgentMessage = (session_id, message) =>
  apiFetch(`/agent/chat/${session_id}/`, { method: 'POST', body: JSON.stringify({ message }) });

export const fetchMyReputation = () => apiFetch('/developers/me/reputation/');
export const fetchGitHubProfile = () => apiFetch('/github/profile/');
export const fetchGitHubAppInfo = () => apiFetch('/github/app/');
export const fetchDeveloper = (username) => apiFetch(`/developers/${encodeURIComponent(username)}/`);
export const fetchDeveloperContributions = (
  username,
  { page = 1, pageSize = 15, status = '', type = '', language = '', sort = 'newest' } = {}
) => {
  const params = new URLSearchParams({ page: String(page), page_size: String(pageSize), sort });
  if (status) params.set('status', status);
  if (type) params.set('type', type);
  if (language) params.set('language', language);
  return apiFetch(`/developers/${encodeURIComponent(username)}/contributions/?${params.toString()}`);
};
export const fetchDeveloperActivity = (username) =>
  apiFetch(`/developers/${encodeURIComponent(username)}/activity/`);
export const fetchReputationNotifications = () => apiFetch('/developers/me/notifications/');
export const markReputationNotificationsRead = (ids = []) =>
  apiFetch('/developers/me/notifications/mark-read/', {
    method: 'POST',
    body: JSON.stringify(ids.length ? { ids } : {}),
  });
export const fetchLeaderboardFilters = () => apiFetch('/leaderboard/filters/');
export const fetchLeaderboard = ({
  scope = 'global',
  language = '',
  topic = '',
  page = 1,
  pageSize = 25,
  search = '',
  sort = 'score',
} = {}) => {
  const base = language
    ? `/leaderboard/languages/${encodeURIComponent(language)}/`
    : topic
      ? `/leaderboard/topics/${encodeURIComponent(topic)}/`
      : `/leaderboard/${scope === '90d' ? '90-days' : scope}/`;
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
    search,
    sort,
  });
  return apiFetch(`${base}?${params.toString()}`);
};
export const connectGitHub = (data = {}) =>
  apiFetch('/github/connect/', { method: 'POST', body: JSON.stringify(data) });
export const disconnectGitHub = () =>
  apiFetch('/github/connect/', { method: 'POST', body: JSON.stringify({ disconnect: true }) });
export const syncGitHub = (backfill = false) =>
  apiFetch('/github/sync/', { method: 'POST', body: JSON.stringify({ backfill }) });
export const fetchGitHubSyncStatus = () => apiFetch('/github/sync/status/');
export const retryGitHubSync = () =>
  apiFetch('/github/sync/retry/', { method: 'POST' });
export const fetchSyncSnapshot = () => apiFetch('/sync/snapshot/');
export const fetchScoreBreakdown = () => apiFetch('/reputation/score-breakdown/');

export const fetchLearningMilestones = () => apiFetch('/learning/milestones/');
export const completeLearningMilestone = (slug) =>
  apiFetch(`/learning/milestones/${encodeURIComponent(slug)}/complete/`, { method: 'POST' });
export const fetchGuideProgress = (issueId) =>
  apiFetch(`/learning/guides/${issueId}/progress/`);
export const updateGuideStepProgress = (issueId, stepIndex, completed = true) =>
  apiFetch(`/learning/guides/${issueId}/progress/`, {
    method: 'POST',
    body: JSON.stringify({ step_index: stepIndex, completed }),
  });

export const fetchCompanionProfile = () => apiFetch('/companion/profile/');
export const updateCompanionProfile = (data) =>
  apiFetch('/companion/profile/', { method: 'PATCH', body: JSON.stringify(data) });
export const fetchCompanionHistory = () => apiFetch('/companion/chat/');
export const clearCompanionHistory = () =>
  apiFetch('/companion/chat/', { method: 'DELETE' });
export const sendCompanionChat = ({ message, context = {}, history = [] }) =>
  apiFetch('/companion/chat/', {
    method: 'POST',
    body: JSON.stringify({ message, context, history }),
  });
export const sendCompanionEvent = ({ event_type, target_id = '', metadata = {} }) =>
  apiFetch('/companion/event/', {
    method: 'POST',
    body: JSON.stringify({ event_type, target_id, metadata }),
  });
