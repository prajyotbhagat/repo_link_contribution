import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import AppShell from '../components/ui/AppShell';
import MatchCard from '../components/MatchCard';
import IssueDrawer from '../components/IssueDrawer';
import { Button, Dropdown, EmptyState, ErrorState, SkeletonCard } from '../components/ui/Primitives';
import { fetchMatches, saveIssue, sendIssueFeedback } from '../api';
import { useAuth } from '../contexts/auth';
import { useApp } from '../contexts/app';
import { IconSearch, IconX } from '../components/ui/Icons';

export default function ForYou() {
  const { user } = useAuth();
  const { languageStats, setAuthModalOpen, addToast } = useApp();

  const [itemsState, setItemsState] = useState({ items: [], loading: false, error: '', cold: false });
  const [searchTerm, setSearchTerm] = useState('');
  const [filters, setFilters] = useState({ language: '', max_difficulty: 5 });
  const [selected, setSelected] = useState(null);

  useEffect(() => {
    if (!user) return undefined;
    const controller = new AbortController();
    Promise.resolve()
      .then(() => {
        if (!controller.signal.aborted) {
          setItemsState((prev) => ({ ...prev, loading: true, error: '' }));
        }
        return fetchMatches(filters, controller.signal);
      })
      .then((response) => {
        if (!controller.signal.aborted) {
          setItemsState({
            items: response.results || [],
            loading: false,
            error: '',
            cold: !!response.cold_start,
          });
        }
      })
      .catch((e) => {
        if (e.name !== 'AbortError') {
          setItemsState({
            items: [],
            loading: false,
            error: e.message || 'Failed to load recommendations.',
            cold: false,
          });
        }
      });

    return () => controller.abort();
  }, [user, filters]);

  const loading = !!user && itemsState.loading;
  const error = user ? itemsState.error : '';
  const cold = !!user && itemsState.cold;

  const languageOptions = useMemo(() => {
    const base = ['Python', 'JavaScript', 'TypeScript', 'Go', 'Rust', 'Java'];
    const dynamic = languageStats.map((l) => l.language);
    const merged = Array.from(new Set([...base, ...dynamic]));
    return [{ value: '', label: 'All languages' }, ...merged.map((l) => ({ value: l, label: l }))];
  }, [languageStats]);

  const visibleItems = useMemo(() => {
    const list = user ? itemsState.items : [];
    const q = searchTerm.trim().toLowerCase();
    if (!q) return list;
    return list.filter(
      (item) =>
        (item.issue.title || '').toLowerCase().includes(q) ||
        (item.repo.full_name || '').toLowerCase().includes(q) ||
        (item.repo.language || '').toLowerCase().includes(q) ||
        (item.reasons || []).some((r) => r.toLowerCase().includes(q))
    );
  }, [user, itemsState.items, searchTerm]);

  const save = async (issue) => {
    try {
      await saveIssue(issue.id, 'saved');
      setItemsState((prev) => ({
        ...prev,
        items: prev.items.map((x) =>
          x.issue.id === issue.id ? { ...x, issue: { ...x.issue, is_saved: true } } : x
        ),
      }));
      addToast('Issue saved.', 'success');
    } catch (e) {
      setItemsState((prev) => ({ ...prev, error: e.message }));
    }
  };

  const dismiss = async (issueId) => {
    try {
      await sendIssueFeedback(issueId, 'not_relevant');
      setItemsState((prev) => ({
        ...prev,
        items: prev.items.filter((x) => x.issue.id !== issueId),
      }));
      addToast('Issue dismissed from recommendations.', 'info');
    } catch (e) {
      addToast(e.message, 'error');
    }
  };

  return (
    <AppShell
      title={user ? `Recommendations for ${user.email?.split('@')[0] || 'you'}` : 'Personalized Recommendations'}
      subtitle="Open issues ranked by semantic alignment, your skills, difficulty fit, and repository maintenance."
      actions={
        <Link className="rr-btn rr-btn-outline rr-btn-md" to="/onboarding">
          Edit profile &amp; skills
        </Link>
      }
    >
      {cold && user && (
        <div className="rr-banner">
          <span>Tell us your skills and interests for sharper recommendations.</span>
          <Link to="/onboarding" className="rr-link-more">Set up your profile →</Link>
        </div>
      )}

      <div className="rr-discover-controls">
        <div className="rr-filter-bar">
          <div className="rr-input-wrap" style={{ flex: '1 1 260px' }}>
            <IconSearch size={15} />
            <input
              aria-label="Search matched issues"
              placeholder="Filter matched issues by title, repo, or reason…"
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
            />
            {searchTerm && (
              <button type="button" className="rr-icon-btn" onClick={() => setSearchTerm('')} aria-label="Clear filter">
                <IconX size={14} />
              </button>
            )}
          </div>

          <Dropdown
            value={filters.language}
            options={languageOptions}
            ariaLabel="Language filter"
            onChange={(val) => setFilters((f) => ({ ...f, language: val }))}
          />

          <label className="rr-range-pill">
            <span>Max difficulty: <strong className="rr-mono">{filters.max_difficulty}/5</strong></span>
            <input
              aria-label="Maximum difficulty"
              type="range"
              min="1"
              max="5"
              value={filters.max_difficulty}
              onChange={(e) => setFilters((f) => ({ ...f, max_difficulty: Number(e.target.value) }))}
            />
          </label>
        </div>
      </div>

      {error && <ErrorState message={error} onRetry={() => setFilters({ ...filters })} />}

      {!user ? (
        <EmptyState
          title="Sign in to unlock personalized issue matches"
          description="RepoRadar matches open issues against your skills, preferred languages, and available weekly hours."
          action={<Button onClick={() => setAuthModalOpen(true)}>Sign in</Button>}
        />
      ) : loading ? (
        <div className="rr-grid">
          {[1, 2, 3, 4, 5, 6].map((x) => <SkeletonCard key={x} />)}
        </div>
      ) : visibleItems.length > 0 ? (
        <div className="rr-match-grid">
          {visibleItems.map((item) => (
            <MatchCard key={item.issue.id} item={item} onOpen={setSelected} onSave={save} onDismiss={dismiss} />
          ))}
        </div>
      ) : (
        <EmptyState
          title="No matches with these filters"
          description="Try raising max difficulty, clearing the language filter, or updating your profile skills."
          action={
            <Button
              variant="outline"
              onClick={() => {
                setSearchTerm('');
                setFilters({ language: '', max_difficulty: 5 });
              }}
            >
              Reset filters
            </Button>
          }
        />
      )}

      <IssueDrawer item={selected} onClose={() => setSelected(null)} onToast={(msg) => addToast(msg, 'success')} />
    </AppShell>
  );
}
