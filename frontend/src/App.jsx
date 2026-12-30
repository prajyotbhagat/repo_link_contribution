import { lazy, Suspense, useEffect } from 'react';
import { HashRouter, Route, Routes, useLocation, useNavigate } from 'react-router-dom';
import { AuthProvider } from './contexts/AuthContext';
import { AppProvider } from './contexts/AppContext';
import { ErrorBoundary, SkeletonCard } from './components/ui/Primitives';
import UniverseBackdrop from './components/environment/UniverseBackdrop';
import Dashboard from './pages/Dashboard';

const Discover = lazy(() => import('./pages/Discover'));
const LiveSearch = lazy(() => import('./pages/LiveSearch'));
const Trending = lazy(() => import('./pages/Trending'));
const ForYou = lazy(() => import('./pages/ForYou'));
const RepoDetail = lazy(() => import('./pages/RepoDetail'));
const LanguagesPage = lazy(() =>
  import('./pages/ExploreTaxonomies').then((m) => ({ default: m.LanguagesPage }))
);
const TopicsPage = lazy(() =>
  import('./pages/ExploreTaxonomies').then((m) => ({ default: m.TopicsPage }))
);
const SavedTracker = lazy(() => import('./pages/SavedTracker'));
const RecentlyViewed = lazy(() =>
  import('./pages/RecentlyViewed').then((m) => ({ default: m.RecentlyViewed }))
);
const ActivityPage = lazy(() =>
  import('./pages/RecentlyViewed').then((m) => ({ default: m.ActivityPage }))
);
const Onboarding = lazy(() => import('./pages/Onboarding'));
const Workspace = lazy(() => import('./pages/Workspace'));
const Maintainer = lazy(() => import('./pages/Maintainer'));
const SettingsPage = lazy(() => import('./pages/SettingsPage'));
const LegalPage = lazy(() => import('./pages/LegalPage'));
const LearnGuide = lazy(() => import('./pages/LearnGuide'));
const ReputationDashboard = lazy(() => import('./pages/Reputation').then((m) => ({ default: m.ReputationDashboard })));
const Leaderboard = lazy(() => import('./pages/Reputation').then((m) => ({ default: m.Leaderboard })));
const PublicDeveloperProfile = lazy(() => import('./pages/Reputation').then((m) => ({ default: m.PublicDeveloperProfile })));
const RadarWidget = lazy(() => import('./components/radar/RadarWidget'));

function RouteFallback() {
  return (
    <div style={{ padding: '2rem', display: 'grid', gap: '1rem', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))' }}>
      <SkeletonCard />
      <SkeletonCard />
      <SkeletonCard />
    </div>
  );
}

function OAuthCallbackBridge() {
  const navigate = useNavigate();
  const location = useLocation();

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const hasOAuthParams =
      (params.has('code') && params.has('state')) ||
      params.has('oauth_error') ||
      params.get('github') === 'connected';
    if (hasOAuthParams && location.pathname !== '/reputation') {
      navigate('/reputation', { replace: true });
    }
  }, [location.pathname, navigate]);

  return null;
}

export default function App() {
  return (
    <ErrorBoundary>
      <AuthProvider>
        <AppProvider>
          <UniverseBackdrop />
          <HashRouter>
            <OAuthCallbackBridge />
            <Suspense fallback={<RouteFallback />}>
              <Routes>
                <Route path="/" element={<Dashboard />} />
                <Route path="/discover" element={<Discover />} />
                <Route path="/explore" element={<Discover />} />
                <Route path="/live-search" element={<LiveSearch />} />
                <Route path="/trending" element={<Trending />} />
                <Route path="/recommendations" element={<ForYou />} />
                <Route path="/for-you" element={<ForYou />} />
                <Route path="/languages" element={<LanguagesPage />} />
                <Route path="/topics" element={<TopicsPage />} />
                <Route path="/saved" element={<SavedTracker key="saved" initial="saved" />} />
                <Route path="/tracker" element={<SavedTracker key="tracker" initial="in_progress" />} />
                <Route path="/recent" element={<RecentlyViewed />} />
                <Route path="/activity" element={<ActivityPage />} />
                <Route path="/repo/:id" element={<RepoDetail />} />
                <Route path="/onboarding" element={<Onboarding />} />
                <Route path="/profile" element={<Onboarding />} />
                <Route path="/workspace" element={<Workspace />} />
                <Route path="/learn" element={<LearnGuide />} />
                <Route path="/maintainer" element={<Maintainer />} />
                <Route path="/settings" element={<SettingsPage />} />
                <Route path="/reputation" element={<ReputationDashboard />} />
                <Route path="/leaderboard" element={<Leaderboard />} />
                <Route path="/developers/:username" element={<PublicDeveloperProfile />} />
                <Route path="/privacy" element={<LegalPage type="privacy" />} />
                <Route path="/terms" element={<LegalPage type="terms" />} />
              </Routes>
              <Suspense fallback={null}>
                <RadarWidget />
              </Suspense>
            </Suspense>
          </HashRouter>
        </AppProvider>
      </AuthProvider>
    </ErrorBoundary>
  );
}
