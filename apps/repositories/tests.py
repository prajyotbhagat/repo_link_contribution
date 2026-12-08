from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.core.cache import cache
from rest_framework_simplejwt.tokens import RefreshToken
from pathlib import Path
from unittest.mock import patch

from .limits import consume_daily_ai_request

from apps.repositories.models import Issue, IssueNotification, Repository, RepositoryWatch, Contribution, GuideFeedback, RepositoryClaim, UserProfile
from apps.repositories.matching import calculate_difficulty
from apps.repositories.notifications import send_issue_notifications


User = get_user_model()


class AuthAndWatchApiTests(TestCase):
    def setUp(self):
        self.repo = Repository.objects.create(
            github_id=101,
            name='demo',
            owner='octocat',
            full_name='octocat/demo',
            repo_url='https://github.com/octocat/demo',
        )

    def test_register_login_and_star_repository(self):
        register = self.client.post(
            '/api/auth/register/',
            data='{"email":"user@example.com","password":"secret123"}',
            content_type='application/json',
        )
        self.assertEqual(register.status_code, 201)
        self.assertTrue(register.json()['authenticated'])

        star = self.client.post(
            f'/api/repos/{self.repo.id}/star/',
            HTTP_AUTHORIZATION=f"Bearer {register.json()['access']}",
        )
        self.assertEqual(star.status_code, 200)
        self.assertTrue(RepositoryWatch.objects.filter(repository=self.repo).exists())

        logout = self.client.post(
            '/api/auth/logout/',
            data='{ "refresh": "' + register.json()['refresh'] + '" }',
            content_type='application/json',
            HTTP_AUTHORIZATION=f"Bearer {register.json()['access']}",
        )
        self.assertEqual(logout.status_code, 200)

        login = self.client.post(
            '/api/auth/login/',
            data='{"email":"user@example.com","password":"secret123"}',
            content_type='application/json',
        )
        self.assertEqual(login.status_code, 200)
        self.assertTrue(login.json()['authenticated'])

    def test_repo_serializer_marks_starred_for_authenticated_user(self):
        user = User.objects.create_user(username='user@example.com', email='user@example.com', password='secret123')
        RepositoryWatch.objects.create(user=user, repository=self.repo)
        from rest_framework_simplejwt.tokens import RefreshToken
        response = self.client.get(
            f'/api/repos/{self.repo.id}/',
            HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}',
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['is_starred'])

    def test_duplicate_email_registration_is_rejected_case_insensitively(self):
        first = self.client.post(
            '/api/auth/register/',
            data='{"email":"user@example.com","password":"secret123"}',
            content_type='application/json',
        )
        self.assertEqual(first.status_code, 201)

        second = self.client.post(
            '/api/auth/register/',
            data='{"email":"USER@example.com","password":"secret123"}',
            content_type='application/json',
        )
        self.assertEqual(second.status_code, 400)
        self.assertIn('already exists', second.json()['detail'])
        self.assertEqual(User.objects.filter(email__iexact='user@example.com').count(), 1)


@override_settings(
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    DEFAULT_FROM_EMAIL='noreply@test.local',
)
class NotificationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='watcher@example.com',
            email='watcher@example.com',
            password='secret123',
        )
        self.repo = Repository.objects.create(
            github_id=202,
            name='demo',
            owner='octocat',
            full_name='octocat/demo',
            repo_url='https://github.com/octocat/demo',
        )
        RepositoryWatch.objects.create(user=self.user, repository=self.repo)
        self.issue = Issue.objects.create(
            repository=self.repo,
            github_issue_number=99,
            title='Bug in setup',
            body='Complete issue body text',
            issue_url='https://github.com/octocat/demo/issues/99',
            ai_summary='Short issue summary',
        )

    def test_send_issue_notifications_sends_once_per_user_issue(self):
        sent_count = send_issue_notifications(self.issue)
        self.assertEqual(sent_count, 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Short issue summary', mail.outbox[0].body)
        self.assertIn('Complete issue body text', mail.outbox[0].body)

        sent_count_again = send_issue_notifications(self.issue)
        self.assertEqual(sent_count_again, 0)
        self.assertEqual(IssueNotification.objects.count(), 1)

    def test_notification_html_matches_pre_redesign_snapshot(self):
        self.issue.github_issue_number = 42
        self.issue.title = 'Fix parser edge case'
        self.issue.issue_url = 'https://github.com/octocat/demo/issues/42'
        self.issue.ai_summary = 'The parser fails for empty input. Validate the input before parsing.'
        self.issue.ai_learning_guide = '## Start here\n\nAdd a guard clause.\n\n```python\nif not value:\n    return None\n```'
        self.issue.body = 'Steps to reproduce:\n\n1. Pass an empty value.'
        self.issue.save()
        send_issue_notifications(self.issue)
        html = mail.outbox[0].alternatives[0][0]
        # The checked-in fixture necessarily has a terminal newline; send_mail's
        # rendered HTML does not. Strip only that file-termination newline.
        snapshot = (Path(__file__).parent / 'tests' / 'snapshots' / 'issue_notification.html').read_text().rstrip('\n')
        self.assertEqual(html, snapshot)


@override_settings(
    CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}},
    AI_CHAT_REQUESTS_PER_DAY=2,
)
class AiLimitTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_daily_budget_blocks_requests_after_limit(self):
        self.assertTrue(consume_daily_ai_request(123))
        self.assertTrue(consume_daily_ai_request(123))
        self.assertFalse(consume_daily_ai_request(123))


class ContributionFeatureTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='feature@example.com', email='feature@example.com', password='secret123')
        self.repo = Repository.objects.create(github_id=808, name='demo', owner='octocat', full_name='octocat/demo', repo_url='https://github.com/octocat/demo')
        self.issue = Issue.objects.create(repository=self.repo, github_issue_number=8, title='Add tests', body='Python testing work', issue_url='https://github.com/octocat/demo/issues/8', difficulty_score=30)
        self.auth = {'HTTP_AUTHORIZATION': f'Bearer {RefreshToken.for_user(self.user).access_token}'}

    def test_profile_contribution_and_feedback(self):
        profile = self.client.patch('/api/profile/', data='{"skills":["Python","testing"]}', content_type='application/json', **self.auth)
        self.assertEqual(profile.status_code, 200)
        created = self.client.post('/api/contributions/', data=f'{{"issue_id":{self.issue.id},"status":"in_progress"}}', content_type='application/json', **self.auth)
        self.assertEqual(created.status_code, 201)
        self.assertEqual(Contribution.objects.get().status, 'in_progress')
        feedback = self.client.post(f'/api/issues/{self.issue.id}/feedback/', data='{"helpful":true}', content_type='application/json', **self.auth)
        self.assertEqual(feedback.status_code, 200)
        self.assertTrue(GuideFeedback.objects.get().helpful)

    def test_only_approved_claim_can_edit_guide(self):
        claim = RepositoryClaim.objects.create(repository=self.repo, user=self.user)
        denied = self.client.patch(f'/api/maintainer/issues/{self.issue.id}/guide/', data='{"guide":"Edited"}', content_type='application/json', **self.auth)
        self.assertEqual(denied.status_code, 403)
        claim.status = 'approved'; claim.save()
        allowed = self.client.patch(f'/api/maintainer/issues/{self.issue.id}/guide/', data='{"guide":"Edited"}', content_type='application/json', **self.auth)
        self.assertEqual(allowed.status_code, 200)
        self.issue.refresh_from_db(); self.assertEqual(self.issue.ai_learning_guide, 'Edited')


class MatchingHeuristicTests(TestCase):
    def test_good_first_issue_is_easier_than_complex_repro(self):
        repo = Repository.objects.create(github_id=909, name='r', owner='o', full_name='o/r', repo_url='https://github.com/o/r', maintenance_score=90, language='Python', topics=['pandas'])
        easy = Issue.objects.create(repository=repo, github_issue_number=1, title='Docs typo', body='Small update', issue_url='https://github.com/o/r/issues/1', is_good_first_issue=True)
        hard = Issue.objects.create(repository=repo, github_issue_number=2, title='Refactor parser', body='Steps to reproduce\nStack trace\nMultiple files across the codebase', issue_url='https://github.com/o/r/issues/2', comment_count=12)
        self.assertLess(calculate_difficulty(easy)[0], calculate_difficulty(hard)[0])

    def test_matches_returns_weighted_issue_results(self):
        repo = Repository.objects.create(github_id=910, name='r2', owner='o', full_name='o/r2', repo_url='https://github.com/o/r2', maintenance_score=90, language='Python', topics=['testing'])
        issue = Issue.objects.create(repository=repo, github_issue_number=3, title='Python test', body='Add tests', issue_url='https://github.com/o/r2/issues/3', difficulty=1, est_hours=2, is_good_first_issue=True)
        user = User.objects.create_user(username='match@example.com', email='match@example.com', password='secret123')
        UserProfile.objects.create(user=user, skills=['Python'], level=1, hours_per_week=3)
        response = self.client.get('/api/matches/', HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(any(row['issue']['id'] == issue.id for row in response.json()['results']))


class StructuredGuideApiTests(TestCase):
    def setUp(self):
        self.repo = Repository.objects.create(github_id=911, name='structured', owner='octocat', full_name='octocat/structured', repo_url='https://github.com/octocat/structured')
        self.issue = Issue.objects.create(repository=self.repo, github_issue_number=1, title='Handle empty parser input', body='Steps to reproduce: pass an empty parser input and observe the exception. Add a guard clause and regression test.', issue_url='https://github.com/octocat/structured/issues/1')
        self.guide = {
            'title': 'Handle empty parser input', 'hook': 'Trace one safe fix.', 'bug_in_plain_english': 'Empty input reaches the parser.',
            'you_will_learn': ['Guard clauses'], 'concepts': [{'name': 'Guards', 'explanation': 'Return early.', 'analogy': 'A gate.'}],
            'where_to_look': [{'search_hint': 'parse(', 'why': 'This is the boundary.'}],
            'steps': [{'title': 'Add a guard', 'what_to_do': 'Check input.', 'why_it_works': 'It stops invalid parsing.'}],
        }

    @patch('apps.analytics.summarizer.generate_structured_learning_guide')
    def test_legacy_only_issue_generates_structured_guide_lazily(self, generate):
        generate.return_value = self.guide
        response = self.client.get(f'/api/issues/{self.issue.id}/structured-guide/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['guide_structured']['title'], self.guide['title'])
        self.issue.refresh_from_db()
        self.assertEqual(self.issue.guide_structured, self.guide)

    @patch('apps.analytics.summarizer.generate_structured_learning_guide')
    def test_invalid_or_truncated_structured_guide_returns_friendly_error(self, generate):
        self.issue.guide_structured = {'title': 'Partial response'}
        self.issue.save(update_fields=['guide_structured'])
        generate.return_value = None
        response = self.client.get(f'/api/issues/{self.issue.id}/structured-guide/')
        self.assertEqual(response.status_code, 503)
        self.assertIn('could not be generated', response.json()['detail'])
