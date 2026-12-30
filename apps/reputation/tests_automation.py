"""End-to-end tests for centralized contribution automation, webhooks, Learn with Guide, outbox & sync."""

import hashlib
import hmac
import json
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.repositories.models import Issue as RepoIssue, Repository, SavedIssue
from .models import (
    Contribution,
    ContributionScore,
    DeveloperBadge,
    DeveloperReputation,
    GitHubIdentity,
    GitHubSyncState,
    GuideStepProgress,
    LearningMilestone,
    OutboxEvent,
    ReputationNotification,
    UserLearningProgress,
    WebhookEvent,
)
from .services.crypto import encrypt_token
from .services.events import process_pending_outbox_events
from .services.github_sync import sync_identity_contributions
from .services.learning import (
    complete_manual_milestone,
    ensure_default_milestones,
    evaluate_issue_guide_steps,
    evaluate_learning_progress,
)
from .services.webhook_processor import process_webhook_event

User = get_user_model()


@override_settings(GITHUB_WEBHOOK_SECRET='e2e-secret')
class EndToEndContributionAutomationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username='octo@example.com', email='octo@example.com', password='pw')
        self.identity = GitHubIdentity.objects.create(
            user=self.user,
            github_user_id=1001,
            username='octocat',
            oauth_access_token_encrypted=encrypt_token('gho_test_token'),
            is_verified=True,
        )
        self.other_identity = GitHubIdentity.objects.create(
            github_user_id=2002,
            username='maintainer',
            is_verified=True,
        )
        self.repo = Repository.objects.create(
            github_id=5001,
            name='awesome-oss',
            owner='octocat',
            full_name='octocat/awesome-oss',
            repo_url='https://github.com/octocat/awesome-oss',
            language='Python',
            topics=['python', 'open-source'],
            stars=120,
            forks=20,
        )
        self.repo_payload = {
            'id': 5001,
            'full_name': 'octocat/awesome-oss',
            'language': 'Python',
            'topics': ['python', 'open-source'],
            'stargazers_count': 120,
            'forks_count': 20,
            'html_url': 'https://github.com/octocat/awesome-oss',
            'created_at': timezone.now().isoformat(),
            'private': False,
            'fork': False,
        }
        self.issue_obj = RepoIssue.objects.create(
            repository=self.repo,
            github_issue_number=42,
            title='Fix empty input handling',
            issue_url='https://github.com/octocat/awesome-oss/issues/42',
            state='open',
            guide_structured={
                'title': 'Fix empty input handling',
                'hook': 'Learn defensive coding.',
                'bug_in_plain_english': 'Empty input causes a crash.',
                'you_will_learn': ['Validation'],
                'concepts': [{'name': 'Guards', 'explanation': 'Check early', 'analogy': 'Like a bouncer'}],
                'where_to_look': [{'search_hint': 'loader.py', 'why': 'Handles parsing'}],
                'steps': [
                    {'title': 'Read the issue carefully', 'what_to_do': 'Understand the reproduction steps.'},
                    {'title': 'Create a commit with your fix', 'what_to_do': 'Stage and commit your patch.'},
                    {'title': 'Push your branch to GitHub', 'what_to_do': 'Push changes to your fork.'},
                    {'title': 'Open a pull request', 'what_to_do': 'Submit a PR referencing #42.'},
                ],
            },
        )
        SavedIssue.objects.create(user=self.user, issue=self.issue_obj, status='saved')
        ensure_default_milestones()

    def _deliver_webhook(self, event_type: str, delivery_id: str, payload: dict, action: str = ''):
        raw = json.dumps(payload).encode('utf-8')
        sig = 'sha256=' + hmac.new(b'e2e-secret', raw, hashlib.sha256).hexdigest()
        with patch('apps.reputation.views.process_webhook_event_task.delay'):
            resp = self.client.post(
                '/api/github/webhook/',
                raw,
                content_type='application/json',
                HTTP_X_GITHUB_EVENT=event_type,
                HTTP_X_GITHUB_DELIVERY=delivery_id,
                HTTP_X_HUB_SIGNATURE_256=sig,
            )
        self.assertEqual(resp.status_code, 202)
        ev = WebhookEvent.objects.get(delivery_id=delivery_id)
        if action and not ev.action:
            ev.action = action
            ev.save(update_fields=['action'])
        return ev

    def test_full_event_driven_lifecycle_and_idempotency(self):
        self.client.force_authenticate(user=self.user)

        # 0. Initial snapshot version
        snap0 = self.client.get('/api/sync/snapshot/')
        self.assertEqual(snap0.status_code, 200)
        initial_version = snap0.data['state_version']

        # 1. Manual educational milestone can be completed manually
        manual_resp = self.client.post('/api/learning/milestones/explore-open-source-basics/complete/')
        self.assertEqual(manual_resp.status_code, 200)
        self.assertEqual(manual_resp.data['summary']['completed_count'], 1)

        # 2. Automatic milestone CANNOT be marked complete manually
        blocked_resp = self.client.post('/api/learning/milestones/create-first-repo/complete/')
        self.assertEqual(blocked_resp.status_code, 400)

        # 3. Repository created webhook -> contribution, XP, badge, learning milestone auto-completed!
        ev_repo = self._deliver_webhook('repository', 'del-repo-1', {
            'action': 'created',
            'repository': self.repo_payload,
            'sender': {'id': 1001, 'login': 'octocat', 'type': 'User'},
        })
        self.assertEqual(process_webhook_event(ev_repo), 'processed')
        self.assertTrue(Contribution.objects.filter(identity=self.identity, contribution_type='repo_created').exists())
        prog_repo = UserLearningProgress.objects.get(user=self.user, milestone__slug='create-first-repo')
        self.assertEqual(prog_repo.status, 'completed')
        self.assertEqual(prog_repo.completed_via, 'auto_github')
        self.assertEqual(prog_repo.evidence_url, 'https://github.com/octocat/awesome-oss')

        # 4. Push commit webhook -> commit registered, XP awarded (meaningful msg), commit + push milestones completed!
        ev_push = self._deliver_webhook('push', 'del-push-1', {
            'ref': 'refs/heads/fix/input-42',
            'repository': self.repo_payload,
            'sender': {'id': 1001, 'login': 'octocat', 'type': 'User'},
            'commits': [{
                'id': 'sha1234567890',
                'message': 'fix: handle empty input safely in loader',
                'url': 'https://github.com/octocat/awesome-oss/commit/sha1234567890',
                'timestamp': timezone.now().isoformat(),
            }],
        })
        self.assertEqual(process_webhook_event(ev_push), 'processed')
        for slug in ('make-first-commit', 'push-your-code'):
            p = UserLearningProgress.objects.get(user=self.user, milestone__slug=slug)
            self.assertEqual(p.status, 'completed')
            self.assertEqual(p.completed_via, 'auto_github')

        # Duplicate push delivery produces NO duplicate contribution, NO duplicate XP, NO duplicate notifications
        notif_count_before = ReputationNotification.objects.filter(user=self.user).count()
        score_count_before = ContributionScore.objects.filter(identity=self.identity).count()
        with patch('apps.reputation.views.process_webhook_event_task.delay'):
            dup_resp = self._deliver_webhook('push', 'del-push-1', {'ref': 'refs/heads/main'})
            self.assertEqual(dup_resp.delivery_id, 'del-push-1')
        process_webhook_event(ev_push)
        self.assertEqual(Contribution.objects.filter(identity=self.identity, commit_sha='sha1234567890').count(), 1)
        self.assertEqual(ContributionScore.objects.filter(identity=self.identity).count(), score_count_before)
        self.assertEqual(ReputationNotification.objects.filter(user=self.user).count(), notif_count_before)

        # 5. Issue created webhook -> auto-completes 'create-an-issue'
        ev_issue = self._deliver_webhook('issues', 'del-issue-1', {
            'action': 'opened',
            'repository': self.repo_payload,
            'issue': {
                'number': 42,
                'title': 'Empty input crash',
                'body': 'Steps to reproduce: pass empty string and expected graceful handling.',
                'html_url': 'https://github.com/octocat/awesome-oss/issues/42',
                'labels': [{'name': 'bug'}],
                'user': {'id': 1001, 'login': 'octocat', 'type': 'User'},
                'created_at': timezone.now().isoformat(),
            },
        })
        self.assertEqual(process_webhook_event(ev_issue), 'processed')
        self.assertEqual(
            UserLearningProgress.objects.get(user=self.user, milestone__slug='create-an-issue').status,
            'completed',
        )

        # 6. PR opened webhook -> auto-completes 'create-pull-request' AND moves SavedIssue to in_progress!
        ev_pr_open = self._deliver_webhook('pull_request', 'del-pr-open-1', {
            'action': 'opened',
            'repository': self.repo_payload,
            'pull_request': {
                'number': 101,
                'title': 'Fix empty input handling',
                'body': 'Fixes #42 with unit tests.',
                'html_url': 'https://github.com/octocat/awesome-oss/pull/101',
                'state': 'open',
                'merged': False,
                'user': {'id': 1001, 'login': 'octocat', 'type': 'User'},
                'created_at': timezone.now().isoformat(),
            },
        })
        self.assertEqual(process_webhook_event(ev_pr_open), 'processed')
        self.assertEqual(
            UserLearningProgress.objects.get(user=self.user, milestone__slug='create-pull-request').status,
            'completed',
        )
        self.assertEqual(SavedIssue.objects.get(user=self.user, issue=self.issue_obj).status, 'in_progress')

        # 7. PR Review on someone else's PR -> auto-completes 'review-others-pr'
        ev_review = self._deliver_webhook('pull_request_review', 'del-rev-1', {
            'action': 'submitted',
            'repository': self.repo_payload,
            'review': {
                'id': 901,
                'state': 'approved',
                'body': 'Looks great, clean edge-case handling and thorough test coverage.',
                'html_url': 'https://github.com/octocat/awesome-oss/pull/88#pullrequestreview-901',
                'user': {'id': 1001, 'login': 'octocat', 'type': 'User'},
                'submitted_at': timezone.now().isoformat(),
            },
            'pull_request': {
                'number': 88,
                'title': 'Improve docs',
                'html_url': 'https://github.com/octocat/awesome-oss/pull/88',
                'user': {'id': 2002, 'login': 'maintainer', 'type': 'User'},
            },
        })
        self.assertEqual(process_webhook_event(ev_review), 'processed')
        self.assertEqual(
            UserLearningProgress.objects.get(user=self.user, milestone__slug='review-others-pr').status,
            'completed',
        )

        # 8. PR Merged webhook (live-validated via API mock) -> auto-completes 'get-pr-merged' AND SavedIssue -> 'merged'!
        ev_pr_merge = self._deliver_webhook('pull_request', 'del-pr-merge-1', {
            'action': 'closed',
            'repository': self.repo_payload,
            'pull_request': {
                'number': 101,
                'title': 'Fix empty input handling',
                'body': 'Fixes #42 with unit tests.',
                'html_url': 'https://github.com/octocat/awesome-oss/pull/101',
                'state': 'closed',
                'merged': True,
                'merged_at': timezone.now().isoformat(),
                'changed_files': 2,
                'user': {'id': 1001, 'login': 'octocat', 'type': 'User'},
            },
        })
        with patch('apps.reputation.services.webhook_processor._fetch_pr_validation_context') as mock_val:
            mock_val.return_value = (
                {
                    'number': 101,
                    'title': 'Fix empty input handling',
                    'body': 'Fixes #42 with unit tests.',
                    'html_url': 'https://github.com/octocat/awesome-oss/pull/101',
                    'state': 'closed',
                    'merged': True,
                    'merged_at': timezone.now().isoformat(),
                    'changed_files': 2,
                    'user': {'id': 1001, 'login': 'octocat', 'type': 'User'},
                },
                ['src/loader.py', 'tests/test_loader.py'],
            )
            self.assertEqual(process_webhook_event(ev_pr_merge), 'processed')
        self.assertEqual(
            UserLearningProgress.objects.get(user=self.user, milestone__slug='get-pr-merged').status,
            'completed',
        )
        self.assertEqual(SavedIssue.objects.get(user=self.user, issue=self.issue_obj).status, 'merged')

        # 9. Discussion comment webhook -> auto-completes 'participate-discussions'
        ev_disc = self._deliver_webhook('discussion_comment', 'del-disc-1', {
            'action': 'created',
            'repository': self.repo_payload,
            'discussion': {'id': 77, 'number': 12, 'title': 'Architecture RFC', 'html_url': 'https://github.com/octocat/awesome-oss/discussions/12'},
            'comment': {
                'id': 303,
                'body': 'Great proposal! We should keep webhook processing idempotent using delivery IDs.',
                'html_url': 'https://github.com/octocat/awesome-oss/discussions/12#discussioncomment-303',
                'user': {'id': 1001, 'login': 'octocat', 'type': 'User'},
                'created_at': timezone.now().isoformat(),
            },
        })
        self.assertEqual(process_webhook_event(ev_disc), 'processed')
        self.assertEqual(
            UserLearningProgress.objects.get(user=self.user, milestone__slug='participate-discussions').status,
            'completed',
        )

        # 10. Verify hybrid issue-specific LearnWithBugsGuide steps auto-verified!
        guide_res = self.client.get(f'/api/learning/guides/{self.issue_obj.id}/progress/')
        self.assertEqual(guide_res.status_code, 200)
        self.assertEqual(guide_res.data['auto_completed_count'], 3)  # commit, push, PR opened
        # Attempting to manually toggle an automatic guide step is rejected
        bad_toggle = self.client.post(
            f'/api/learning/guides/{self.issue_obj.id}/progress/',
            {'step_index': 1, 'completed': False},
            format='json',
        )
        self.assertEqual(bad_toggle.status_code, 400)
        # Manual reading step can be toggled and persisted in DB
        good_toggle = self.client.post(
            f'/api/learning/guides/{self.issue_obj.id}/progress/',
            {'step_index': 0, 'completed': True},
            format='json',
        )
        self.assertEqual(good_toggle.status_code, 200)
        self.assertEqual(good_toggle.data['completed_count'], 4)
        self.assertEqual(good_toggle.data['progress_pct'], 100)

        # 11. Verify unified reputation, badges, score breakdown, and live state_version!
        rep = DeveloperReputation.objects.get(identity=self.identity)
        self.assertGreater(rep.total_xp, 0)
        badge_slugs = set(DeveloperBadge.objects.filter(identity=self.identity).values_list('slug', flat=True))
        self.assertIn('first_repository_creator', badge_slugs)
        self.assertIn('first_commit_author', badge_slugs)
        self.assertIn('first_code_reviewer', badge_slugs)
        self.assertIn('first_merged_pr', badge_slugs)
        self.assertIn('discussion_participant', badge_slugs)
        self.assertIn('learning_guide_achiever', badge_slugs)

        breakdown = self.client.get('/api/reputation/score-breakdown/')
        self.assertEqual(breakdown.status_code, 200)
        self.assertGreater(len(breakdown.data['transactions']), 0)

        snap_after = self.client.get('/api/sync/snapshot/')
        self.assertEqual(snap_after.status_code, 200)
        self.assertGreater(snap_after.data['state_version'], initial_version)
        self.assertGreaterEqual(snap_after.data['learning_summary']['auto_completed_count'], 7)

    def test_broker_outage_keeps_webhook_pending_instead_of_500(self):
        raw = json.dumps({'action': 'created', 'repository': self.repo_payload, 'sender': {'id': 1001, 'login': 'octocat'}}).encode('utf-8')
        sig = 'sha256=' + hmac.new(b'e2e-secret', raw, hashlib.sha256).hexdigest()
        with patch('apps.reputation.views.process_webhook_event_task.delay', side_effect=ConnectionError('Redis down')):
            resp = self.client.post(
                '/api/github/webhook/',
                raw,
                content_type='application/json',
                HTTP_X_GITHUB_EVENT='repository',
                HTTP_X_GITHUB_DELIVERY='del-redis-down',
                HTTP_X_HUB_SIGNATURE_256=sig,
            )
        self.assertEqual(resp.status_code, 202)
        ev = WebhookEvent.objects.get(delivery_id='del-redis-down')
        self.assertEqual(ev.status, 'pending')

    def test_historical_sync_backfills_repos_and_completes_milestones(self):
        gql_resp = MagicMock(status_code=200, headers={'X-RateLimit-Remaining': '4900'})
        gql_resp.json.return_value = {'data': {'user': {'contributionsCollection': {
            'totalPullRequestContributions': 0,
            'totalPullRequestReviewContributions': 0,
            'totalIssueContributions': 0,
            'pullRequestContributions': {'pageInfo': {'hasNextPage': False}, 'nodes': []},
            'pullRequestReviewContributions': {'nodes': []},
            'issueContributions': {'nodes': []},
        }}}}
        search_resp = MagicMock(status_code=200, headers={'X-RateLimit-Remaining': '29'})
        search_resp.json.return_value = {'items': []}
        repos_resp = MagicMock(status_code=200, headers={'X-RateLimit-Remaining': '4899'})
        repos_resp.json.return_value = [self.repo_payload]
        events_resp = MagicMock(status_code=200, headers={'X-RateLimit-Remaining': '4898'})
        events_resp.json.return_value = [{
            'type': 'PushEvent',
            'created_at': timezone.now().isoformat(),
            'repo': {'id': 5001, 'name': 'octocat/awesome-oss'},
            'payload': {
                'ref': 'refs/heads/main',
                'commits': [{'sha': 'histsha999', 'message': 'feat: initial CLI entry point'}],
            },
        }]

        def fake_get(url, *args, **kwargs):
            if '/search/issues' in url:
                return search_resp
            if '/repos' in url:
                return repos_resp
            return events_resp

        with patch('apps.reputation.services.github_sync.requests.post', return_value=gql_resp), \
             patch('apps.reputation.services.github_sync.requests.get', side_effect=fake_get):
            summary = sync_identity_contributions(self.identity, backfill=True)

        self.assertEqual(summary['status'], 'ok')
        self.assertEqual(summary['synced_repos'], 1)
        self.assertEqual(summary['synced_commits'], 1)
        self.assertTrue(GitHubSyncState.objects.get(identity=self.identity).initial_backfill_completed)
        self.assertEqual(
            UserLearningProgress.objects.get(user=self.user, milestone__slug='create-first-repo').status,
            'completed',
        )
        self.assertEqual(
            UserLearningProgress.objects.get(user=self.user, milestone__slug='make-first-commit').status,
            'completed',
        )
        self.assertEqual(
            UserLearningProgress.objects.get(user=self.user, milestone__slug='push-your-code').status,
            'completed',
        )
