import { HashRouter, Routes, Route } from 'react-router-dom';
import { AuthProvider } from './contexts/AuthContext';
import Dashboard from './pages/Dashboard';
import RepoDetail from './pages/RepoDetail';
import LegalPage from './pages/LegalPage';
import Workspace from './pages/Workspace';
import Maintainer from './pages/Maintainer';

export default function App() {
  return (
    <AuthProvider>
      <HashRouter>
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/repo/:id" element={<RepoDetail />} />
          <Route path="/privacy" element={<LegalPage type="privacy" />} />
          <Route path="/terms" element={<LegalPage type="terms" />} />
          <Route path="/workspace" element={<Workspace />} />
          <Route path="/maintainer" element={<Maintainer />} />
        </Routes>
      </HashRouter>
    </AuthProvider>
  );
}
