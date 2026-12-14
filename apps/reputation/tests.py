import hashlib
import hmac
import json
from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.repositories.models import Repository
from .models import (
    AuditLog,
    Contribution,
    ContributionScore,
    DeveloperBadge,
    DeveloperReputation,
    GitHubIdentity,
    GitHubInstallation,
    LeaderboardSnapshot,
    ReputationNotification,
    WebhookEvent,
)
from .services.cache import get_leaderboard_cache_version, invalidate_leaderboard_cache
from .services.github_oauth import connect_github_account, disconnect_github_account
from .services.github_sync import sync_identity_contributions
from .services.levels import compute_level
from .services.ranking import capture_leaderboard_snapshots, get_developer_ranks, get_leaderboard
from .services.scoring import (
    admin_adjust_score,
    award_contribution_score,
    compute_multiplier,
    rebuild_developer_reputation,
    reverse_contribution_score,
)
from .services.verification import (
    process_issue_event,
    process_pull_request_event,
    process_pull_request_review_event,
    process_push_event,
    process_release_event,
)
from .services.webhook_processor import process_webhook_event
from .tasks import process_webhook_event_task, reconcile_pending_contributions


User = get_user_model()


@override_settings(GITHUB_WEBHOOK_SECRET='test-secret')
class WebhookSecurityAndDeliveryTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def post_delivery(self, payload=None, *, event='pull_request', delivery='delivery-1', signature=None, raw_bytes=None):
        raw = raw_bytes if raw_bytes is not None else json.dumps(
            payload if payload is not None else {'action': 'opened', 'repository': {'id': 9, 'full_name': 'octo/demo'}}
        ).encode('utf-8')
        digest = hmac.new(b'test-secret', raw, hashlib.sha256).hexdigest()
        sig_hdr = f'sha256={digest}' if signature is None else signature
        return self.client.post(
            '/api/github/webhook/',
            raw,
            content_type='application/json',
            HTTP_X_GITHUB_EVENT=event,
            HTTP_X_GITHUB_DELIVERY=delivery,
            HTTP_X_HUB_SIGNATURE_256=sig_hdr,
        )

    @patch('apps.reputation.views.process_webhook_event_task.delay')
    def test_valid_signature_persists_and_queues_delivery(self, delay):
        resp = self.post_delivery()
        self.assertEqual(resp.status_code, 202)
        ev = WebhookEvent.objects.get(delivery_id='delivery-1')
        self.assertTrue(ev.signature_valid)
        self.assertEqual(ev.status, 'pending')
        delay.assert_called_once_with(ev.id)

    def test_invalid_signature_is_rejected(self):
        resp = self.post_delivery(signature='sha256=invalid')
        self.assertEqual(resp.status_code, 401)
        self.assertFalse(WebhookEvent.objects.exists())

    def test_invalid_payload_returns_400(self):
        resp = self.post_delivery(raw_bytes=b'{bad-json')
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(WebhookEvent.objects.exists())

    def test_missing_headers_returns_400(self):
        resp = self.client.post('/api/github/webhook/', b'{}', content_type='application/json')
        self.assertEqual(resp.status_code, 400)

    @patch('apps.reputation.views.process_webhook_event_task.delay')
    def test_unsupported_event_is_ignored_and_not_queued(self, delay):
        resp = self.post_delivery(event='star', delivery='delivery-star')
        self.assertEqual(resp.status_code, 202)
        self.assertFalse(resp.data['supported'])
        self.assertEqual(WebhookEvent.objects.get(delivery_id='delivery-star').status, 'ignored')
        delay.assert_not_called()

    @patch('apps.reputation.views.process_webhook_event_task.delay')
    def test_duplicate_delivery_is_not_enqueued_twice(self, delay):
        self.post_delivery(delivery='dup-1')
        response = self.post_delivery(delivery='dup-1')
        self.assertEqual(response.status_code, 202)
        self.assertTrue(response.data['duplicate'])
        self.assertEqual(WebhookEvent.objects.count(), 1)
        delay.assert_called_once()

    def test_webhook_redelivery_task_is_idempotent(self):
        ev = WebhookEvent.objects.create(
            delivery_id='redeliver-1',
            event_type='ping',
            signature_valid=True,
            payload={'zen': 'ok'},
            status='pending',
        )
        self.assertEqual(process_webhook_event_task(ev.id), 'processed')
        self.assertEqual(process_webhook_event_task(ev.id), 'processed')

    def test_installation_and_repositories_webhooks(self):
        repo = Repository.objects.create(
            github_id=777, name='demo', owner='octo', full_name='octo/demo', repo_url='https://github.com/octo/demo'
        )
        ev1 = WebhookEvent.objects.create(
            delivery_id='inst-1',
            event_type='installation',
            action='created',
            signature_valid=True,
            payload={
                'action': 'created',
                'installation': {'id': 9001, 'account': {'id': 50, 'login': 'octo', 'type': 'Organization'}},
                'repositories': [{'id': 777, 'full_name': 'octo/demo'}],
            },
        )
        self.assertEqual(process_webhook_event(ev1), 'processed')
        inst = GitHubInstallation.objects.get(installation_id=9001)
        self.assertTrue(inst.is_active)
        self.assertIn(repo, inst.installed_repositories.all())

        ev2 = WebhookEvent.objects.create(
            delivery_id='inst-2',
            event_type='installation_repositories',
            action='removed',
            signature_valid=True,
            payload={
                'action': 'removed',
                'installation': {'id': 9001, 'account': {'id': 50, 'login': 'octo', 'type': 'Organization'}},
                'repositories_removed': [{'id': 777}],
            },
        )
        self.assertEqual(process_webhook_event(ev2), 'processed')
        self.assertFalse(inst.installed_repositories.filter(id=repo.id).exists())


class ContributionVerificationTests(TestCase):
    def setUp(self):
        self.identity = GitHubIdentity.objects.create(github_user_id=101, username='dev')
        self.reviewer = GitHubIdentity.objects.create(github_user_id=202, username='reviewer')
        self.repo_payload = {'id': 22, 'full_name': 'org/repo', 'language': 'Python', 'topics': ['django', 'api'], 'stargazers_count': 2500}

    def test_pr_lifecycle_opened_reopened_closed_unmerged_and_merged(self):
        opened = process_pull_request_event(
            action='opened',
            pr={'number': 7, 'title': 'Add cache', 'merged': False, 'state': 'open', 'user': {'id': 101, 'login': 'dev'}},
            repo_payload=self.repo_payload,
            source='webhook',
        )
        self.assertEqual(opened.verification_status, 'pending')
        self.assertEqual(ContributionScore.objects.filter(contribution=opened).count(), 0)

        closed_unmerged = process_pull_request_event(
            action='closed',
            pr={'number': 7, 'title': 'Add cache', 'merged': False, 'state': 'closed', 'user': {'id': 101, 'login': 'dev'}},
            repo_payload=self.repo_payload,
            source='webhook',
        )
        self.assertEqual(closed_unmerged.verification_status, 'rejected')
        self.assertEqual(ContributionScore.objects.filter(contribution=closed_unmerged).count(), 0)

        reopened = process_pull_request_event(
            action='reopened',
            pr={'number': 7, 'title': 'Add cache', 'merged': False, 'state': 'open', 'user': {'id': 101, 'login': 'dev'}},
            repo_payload=self.repo_payload,
            source='webhook',
        )
        self.assertEqual(reopened.verification_status, 'pending')

        merged = process_pull_request_event(
            action='closed',
            pr={
                'number': 7,
                'title': 'Add cache',
                'merged': True,
                'merged_at': timezone.now().isoformat(),
                'merge_commit_sha': 'abc123merge',
                'user': {'id': 101, 'login': 'dev'},
                'changed_files': 3,
            },
            repo_payload=self.repo_payload,
            source='webhook',
            live_validated=True,
        )
        self.assertEqual(merged.verification_status, 'verified')
        self.assertEqual(ContributionScore.objects.filter(contribution=merged, transaction_type='award').count(), 1)

        # Push event with same commit SHA must not create duplicate commit entry
        commits = process_push_event(
            payload={
                'repository': self.repo_payload,
                'sender': {'id': 101, 'login': 'dev'},
                'commits': [{'id': 'abc123merge', 'message': 'Add cache'}],
            }
        )
        self.assertEqual(len(commits), 0)

    def test_unvalidated_webhook_merge_is_never_scored_until_reconciled(self):
        pr_c = process_pull_request_event(
            action='closed',
            source='webhook',
            pr={'number': 8, 'title': 'Change', 'merged': True, 'user': {'id': 101, 'login': 'dev'}},
            repo_payload=self.repo_payload,
            live_validated=False,
        )
        self.assertEqual(pr_c.verification_status, 'under_review')
        self.assertFalse(ContributionScore.objects.filter(contribution=pr_c).exists())

        with patch('apps.reputation.services.webhook_processor._fetch_pr_validation_context') as mock_ctx:
            mock_ctx.return_value = (
                {
                    'number': 8,
                    'title': 'Change',
                    'state': 'closed',
                    'merged': True,
                    'merged_at': timezone.now().isoformat(),
                    'user': {'id': 101, 'login': 'dev'},
                    'changed_files': 2,
                },
                ['src/app.py'],
            )
            res = reconcile_pending_contributions()
        self.assertEqual(res['verified'], 1)
        pr_c.refresh_from_db()
        self.assertEqual(pr_c.verification_status, 'verified')
        self.assertTrue(ContributionScore.objects.filter(contribution=pr_c, transaction_type='award').exists())

    def test_review_approved_dismissed_and_self_review_protection(self):
        self_rev = process_pull_request_review_event(
            action='submitted',
            review={'id': 1, 'state': 'approved', 'user': {'id': 101, 'login': 'dev'}},
            pr={'number': 9, 'title': 'PR', 'user': {'id': 101, 'login': 'dev'}},
            repo_payload=self.repo_payload,
        )
        self.assertEqual(self_rev.verification_status, 'rejected')
        self.assertTrue(self_rev.suspicious_flag)

        approved = process_pull_request_review_event(
            action='submitted',
            review={'id': 2, 'state': 'approved', 'user': {'id': 202, 'login': 'reviewer'}, 'submitted_at': timezone.now().isoformat()},
            pr={'number': 9, 'title': 'PR', 'user': {'id': 101, 'login': 'dev'}},
            repo_payload=self.repo_payload,
        )
        self.assertEqual(approved.verification_status, 'verified')
        self.assertGreater(DeveloperReputation.objects.get(identity=self.reviewer).total_xp, 0)

        process_pull_request_review_event(
            action='dismissed',
            review={'id': 2, 'state': 'dismissed', 'user': {'id': 202, 'login': 'reviewer'}},
            pr={'number': 9, 'title': 'PR', 'user': {'id': 101, 'login': 'dev'}},
            repo_payload=self.repo_payload,
        )
        approved.refresh_from_db()
        self.assertEqual(approved.verification_status, 'reversed')
        self.assertEqual(DeveloperReputation.objects.get(identity=self.reviewer).total_xp, 0)

    def test_revert_pr_reverses_original_pr_points(self):
        orig = process_pull_request_event(
            action='closed',
            source='graphql_sync',
            pr={'number': 10, 'title': 'Implement feature X', 'merged': True, 'merged_at': timezone.now().isoformat(), 'user': {'id': 101, 'login': 'dev'}, 'changed_files': 2},
            repo_payload=self.repo_payload,
        )
        self.assertGreater(DeveloperReputation.objects.get(identity=self.identity).total_xp, 0)

        process_pull_request_event(
            action='closed',
            source='graphql_sync',
            pr={'number': 11, 'title': 'Revert "Implement feature X"', 'merged': True, 'merged_at': timezone.now().isoformat(), 'user': {'id': 202, 'login': 'reviewer'}, 'changed_files': 2},
            repo_payload=self.repo_payload,
        )
        orig.refresh_from_db()
        self.assertEqual(orig.verification_status, 'reversed')
        self.assertEqual(DeveloperReputation.objects.get(identity=self.identity).total_xp, 0)

    def test_issue_closed_as_not_planned_reverses_bug_report_points(self):
        bug = process_issue_event(
            action='opened',
            issue={
                'number': 55,
                'title': 'Crash on startup',
                'body': 'Steps to reproduce: start server with empty env and observe expected crash trace.',
                'labels': [{'name': 'bug'}],
                'user': {'id': 101, 'login': 'dev'},
                'created_at': timezone.now().isoformat(),
            },
            repo_payload=self.repo_payload,
        )
        self.assertEqual(bug.verification_status, 'verified')
        self.assertGreater(DeveloperReputation.objects.get(identity=self.identity).total_xp, 0)

        process_issue_event(
            action='closed',
            issue={'number': 55, 'state': 'closed', 'state_reason': 'not_planned', 'user': {'id': 101, 'login': 'dev'}},
            repo_payload=self.repo_payload,
        )
        bug.refresh_from_db()
        self.assertEqual(bug.verification_status, 'reversed')
        self.assertEqual(DeveloperReputation.objects.get(identity=self.identity).total_xp, 0)

    def test_bot_account_and_release_scoring(self):
        bot_pr = process_pull_request_event(
            action='closed',
            source='graphql_sync',
            pr={'number': 12, 'title': 'Bump deps', 'merged': True, 'user': {'id': 999, 'login': 'dependabot[bot]', 'type': 'Bot'}},
            repo_payload=self.repo_payload,
        )
        self.assertEqual(bot_pr.verification_status, 'rejected')
        self.assertEqual(ContributionScore.objects.filter(contribution=bot_pr).count(), 0)

        rel = process_release_event(
            action='published',
            release={'id': 333, 'tag_name': 'v1.0.0', 'name': 'Initial release', 'draft': False, 'author': {'id': 101, 'login': 'dev'}},
            repo_payload=self.repo_payload,
        )
        self.assertEqual(rel.verification_status, 'verified')
        self.assertEqual(rel.contribution_type, 'verified_release_contribution')


class ScoringLedgerLevelsBadgesTests(TestCase):
    def setUp(self):
        self.identity = GitHubIdentity.objects.create(github_user_id=301, username='scorer')
        self.staff = User.objects.create_user(username='admin@example.com', email='admin@example.com', password='pw', is_staff=True)

    def test_multiplier_base_points_ledger_immutability_and_admin_adjustment(self):
        self.assertEqual(compute_multiplier(0, 0), 0.8)
        self.assertEqual(compute_multiplier(2, 2), 1.2)

        contrib = Contribution.objects.create(
            identity=self.identity,
            repository_full_name='org/lib',
            repository_language='Python',
            repository_topics=['cli'],
            external_key='pr:1:1',
            contribution_type='merged_docs_pr',
            verification_status='verified',
            title='Improve README',
            is_merged=True,
            is_documentation=True,
            repository_significance=1.0,
            complexity_score=1.0,
        )
        tx = award_contribution_score(contrib)
        self.assertEqual(tx.base_points, 15)
        self.assertEqual(tx.impact_multiplier, 1.0)
        self.assertEqual(tx.final_points, 15)
        # Idempotent re-scoring returns exact same transaction
        self.assertEqual(award_contribution_score(contrib).id, tx.id)

        # Ledger immutability
        tx.final_points = 999
        with self.assertRaises(ValidationError):
            tx.save()

        # Admin adjustment records audit log and updates level
        adj = admin_adjust_score(identity=self.identity, delta_points=100, reason='Bonus', actor=self.staff)
        self.assertEqual(adj.final_points, 100)
        self.assertTrue(AuditLog.objects.filter(action='admin_adjust_score').exists())
        rep = DeveloperReputation.objects.get(identity=self.identity)
        self.assertEqual(rep.total_xp, 115)
        self.assertEqual(rep.level, 2)
        self.assertEqual(rep.level_title, 'Contributor')

        reverse_contribution_score(contrib, reason='Docs reverted', actor=self.staff)
        rep.refresh_from_db()
        self.assertEqual(rep.total_xp, 100)

    def test_levels_and_automatic_badges(self):
        self.assertEqual(compute_level(0)['title'], 'Explorer')
        self.assertEqual(compute_level(100)['title'], 'Contributor')
        self.assertEqual(compute_level(300)['title'], 'Builder')
        self.assertEqual(compute_level(700)['title'], 'Specialist')
        self.assertEqual(compute_level(1500)['title'], 'Expert')
        self.assertEqual(compute_level(3000)['title'], 'Master')
        self.assertEqual(compute_level(6000)['title'], 'Elite')
        self.assertEqual(compute_level(10000)['title'], 'Legend')

        for idx, lang in enumerate(('Python', 'Go', 'Rust'), start=1):
            c = Contribution.objects.create(
                identity=self.identity,
                repository_full_name=f'org/repo-{idx}',
                repository_language=lang,
                external_key=f'pr:badge:{idx}',
                contribution_type='merged_docs_pr',
                verification_status='verified',
                title=f'Docs {idx}',
                is_merged=True,
                is_documentation=True,
            )
            award_contribution_score(c)

        slugs = set(DeveloperBadge.objects.filter(identity=self.identity).values_list('slug', flat=True))
        self.assertIn('first_merged_pr', slugs)
        self.assertIn('documentation_champion', slugs)
        self.assertIn('multi_language_developer', slugs)


class RankingAndCacheTests(TestCase):
    def setUp(self):
        self.now = timezone.now()
        self.dev_a = GitHubIdentity.objects.create(github_user_id=501, username='alice')
        self.dev_b = GitHubIdentity.objects.create(github_user_id=502, username='bob')
        self.dev_c = GitHubIdentity.objects.create(github_user_id=503, username='carol')

        # Alice: 60 XP old (> 90 days) + 30 XP recent Python -> 90 total, 30 monthly/90d
        self._award(self.dev_a, 'org/py', 'Python', ['ai'], 60, self.now - timedelta(days=120), 'old')
        self._award(self.dev_a, 'org/py2', 'Python', ['ai'], 30, self.now - timedelta(days=2), 'rec')
        # Bob: 90 XP total (same total XP as Alice, fewer verified contributions -> loses tie-break!)
        self._award(self.dev_b, 'org/go', 'Go', ['cloud'], 90, self.now - timedelta(days=2), 'go1')
        # Carol: 45 XP recent Rust
        self._award(self.dev_c, 'org/rs', 'Rust', ['systems'], 45, self.now - timedelta(days=1), 'rs1')

    def _award(self, ident, repo_name, lang, topics, pts, dt, suffix):
        c = Contribution.objects.create(
            identity=ident,
            repository_full_name=repo_name,
            repository_language=lang,
            repository_topics=topics,
            external_key=f'rank:{ident.github_user_id}:{suffix}',
            contribution_type='merged_pr',
            verification_status='verified',
            title=f'PR {suffix}',
            is_merged=True,
            occurred_at=dt,
        )
        ContributionScore.objects.create(
            identity=ident,
            contribution=c,
            contribution_type='merged_pr',
            transaction_type='award',
            idempotency_key=f'award:{c.id}',
            base_points=pts,
            impact_multiplier=1.0,
            final_points=pts,
        )
        rebuild_developer_reputation(ident)

    def test_global_monthly_90d_language_topic_and_tie_breaking(self):
        glob = get_leaderboard(scope='global')
        usernames = [r['username'] for r in glob['results']]
        # Alice and Bob both have 90 XP, Alice has 2 verified contributions vs Bob's 1 -> Alice #1
        self.assertEqual(usernames, ['alice', 'bob', 'carol'])

        monthly = get_leaderboard(scope='monthly')
        self.assertEqual([r['username'] for r in monthly['results']], ['bob', 'carol', 'alice'])

        r90 = get_leaderboard(scope='90d')
        self.assertEqual([r['username'] for r in r90['results']], ['bob', 'carol', 'alice'])

        py_lb = get_leaderboard(language='Python')
        self.assertEqual([r['username'] for r in py_lb['results']], ['alice'])

        ai_lb = get_leaderboard(topic='ai')
        self.assertEqual([r['username'] for r in ai_lb['results']], ['alice'])

        ranks_alice = get_developer_ranks(self.dev_a)
        self.assertEqual(ranks_alice['global_rank'], 1)
        self.assertEqual(ranks_alice['monthly_rank'], 3)

    def test_cache_invalidation_and_snapshots(self):
        v_before = get_leaderboard_cache_version()
        invalidate_leaderboard_cache()
        v_after = get_leaderboard_cache_version()
        self.assertGreaterEqual(v_after, v_before)

        saved = capture_leaderboard_snapshots()
        self.assertGreater(saved, 0)
        self.assertTrue(LeaderboardSnapshot.objects.filter(scope='global', identity=self.dev_a).exists())


@override_settings(GITHUB_OAUTH_CLIENT_ID='cid', GITHUB_OAUTH_CLIENT_SECRET='csec')
class OAuthSyncAndApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username='u1@example.com', email='u1@example.com', password='pw')
        self.other = User.objects.create_user(username='u2@example.com', email='u2@example.com', password='pw')

    @patch('apps.reputation.services.github_oauth.fetch_github_user_profile')
    @patch('apps.reputation.services.github_oauth.exchange_code_for_token')
    def test_oauth_connect_links_provisional_and_blocks_stealing(self, mock_tok, mock_prof):
        provisional = GitHubIdentity.objects.create(github_user_id=888, username='provisional_dev')
        mock_tok.return_value = {'access_token': 'gho_secret', 'scope': 'read:user'}
        mock_prof.return_value = {'id': 888, 'login': 'renamed_dev', 'name': 'Dev', 'type': 'User'}

        linked = connect_github_account(user=self.user, code='code123')
        self.assertEqual(linked.id, provisional.id)
        self.assertEqual(linked.username, 'renamed_dev')
        self.assertEqual(linked.user_id, self.user.id)

        # Another RepoRadar user cannot bind the same GitHub ID
        with self.assertRaises(PermissionError):
            connect_github_account(user=self.other, code='code456')

        # API profile never exposes encrypted/raw OAuth token
        self.client.force_authenticate(user=self.user)
        prof_resp = self.client.get('/api/github/profile/')
        self.assertEqual(prof_resp.status_code, 200)
        self.assertTrue(prof_resp.data['connected'])
        self.assertNotIn('oauth_access_token_encrypted', json.dumps(prof_resp.data))

        with patch('apps.reputation.services.github_oauth.requests.delete'):
            self.assertTrue(disconnect_github_account(user=self.user))
        provisional.refresh_from_db()
        self.assertIsNone(provisional.user)
        self.assertEqual(provisional.oauth_access_token_encrypted, '')

    def test_graphql_and_rest_sync_skips_private_repositories(self):
        from apps.reputation.services.crypto import encrypt_token

        ident = GitHubIdentity.objects.create(
            user=self.user,
            github_user_id=909,
            username='publicdev',
            oauth_access_token_encrypted=encrypt_token('gho_tok'),
        )

        gql_resp = MagicMock(status_code=200)
        gql_resp.json.return_value = {
            'data': {
                'user': {
                    'contributionsCollection': {
                        'totalPullRequestContributions': 2,
                        'totalPullRequestReviewContributions': 0,
                        'totalIssueContributions': 0,
                        'pullRequestContributions': {
                            'pageInfo': {'hasNextPage': False, 'endCursor': None},
                            'nodes': [
                                {
                                    'pullRequest': {
                                        'number': 1,
                                        'title': 'Public PR',
                                        'body': 'Public work',
                                        'url': 'https://github.com/org/pub/pull/1',
                                        'state': 'MERGED',
                                        'merged': True,
                                        'mergedAt': timezone.now().isoformat(),
                                        'changedFiles': 2,
                                        'repository': {
                                            'databaseId': 11,
                                            'nameWithOwner': 'org/pub',
                                            'isPrivate': False,
                                            'stargazerCount': 100,
                                            'forkCount': 10,
                                            'primaryLanguage': {'name': 'Python'},
                                            'repositoryTopics': {'nodes': [{'topic': {'name': 'web'}}]},
                                        },
                                    }
                                },
                                {
                                    'pullRequest': {
                                        'number': 2,
                                        'title': 'Secret Private PR',
                                        'body': 'Private',
                                        'url': 'https://github.com/org/priv/pull/2',
                                        'state': 'MERGED',
                                        'merged': True,
                                        'mergedAt': timezone.now().isoformat(),
                                        'changedFiles': 2,
                                        'repository': {
                                            'databaseId': 12,
                                            'nameWithOwner': 'org/priv',
                                            'isPrivate': True,
                                            'stargazerCount': 0,
                                            'forkCount': 0,
                                            'primaryLanguage': {'name': 'Python'},
                                            'repositoryTopics': {'nodes': []},
                                        },
                                    }
                                },
                            ],
                        },
                        'pullRequestReviewContributions': {'nodes': []},
                        'issueContributions': {'nodes': []},
                    }
                }
            }
        }
        rest_resp = MagicMock(status_code=200, headers={})
        rest_resp.json.return_value = {'items': []}

        with patch('apps.reputation.services.github_sync.requests.post', return_value=gql_resp), \
             patch('apps.reputation.services.github_sync.requests.get', return_value=rest_resp):
            summary = sync_identity_contributions(ident, backfill=False)

        self.assertEqual(summary['status'], 'ok')
        self.assertTrue(Contribution.objects.filter(identity=ident, repository_full_name='org/pub').exists())
        self.assertFalse(Contribution.objects.filter(identity=ident, repository_full_name='org/priv').exists())

    def test_developer_notification_and_leaderboard_endpoints(self):
        ident = GitHubIdentity.objects.create(user=self.user, github_user_id=707, username='apidev')
        rebuild_developer_reputation(ident)
        ReputationNotification.objects.create(
            user=self.user, identity=ident, kind='points_awarded', title='+30 XP', message='PR merged'
        )
        self.client.force_authenticate(user=self.user)
        self.assertEqual(self.client.get('/api/developers/me/reputation/').status_code, 200)
        notif_resp = self.client.get('/api/developers/me/notifications/')
        self.assertEqual(notif_resp.data['unread_count'], 1)
        mark_resp = self.client.post('/api/developers/me/notifications/mark-read/', {}, format='json')
        self.assertEqual(mark_resp.data['unread_count'], 0)

        self.assertEqual(self.client.get('/api/developers/apidev/').status_code, 200)
        self.assertEqual(self.client.get('/api/developers/apidev/contributions/').status_code, 200)
        self.assertEqual(self.client.get('/api/developers/apidev/badges/').status_code, 200)
        self.assertEqual(self.client.get('/api/developers/apidev/activity/').status_code, 200)
        self.assertEqual(self.client.get('/api/leaderboard/filters/').status_code, 200)
        self.assertEqual(self.client.get('/api/leaderboard/global/').status_code, 200)
        self.assertEqual(self.client.get('/api/leaderboard/monthly/').status_code, 200)
        self.assertEqual(self.client.get('/api/leaderboard/90-days/').status_code, 200)
        self.assertEqual(self.client.get('/api/leaderboard/languages/Python/').status_code, 200)
        self.assertEqual(self.client.get('/api/leaderboard/topics/django/').status_code, 200)
        self.assertEqual(self.client.get('/api/github/app/').status_code, 200)
