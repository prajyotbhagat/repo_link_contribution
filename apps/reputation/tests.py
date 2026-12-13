import hashlib
import hmac
import json
from unittest.mock import patch

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from .models import ContributionScore, DeveloperReputation, GitHubIdentity, WebhookEvent
from .services.scoring import award_contribution_score, compute_multiplier, reverse_contribution_score
from .services.verification import process_pull_request_event


@override_settings(GITHUB_WEBHOOK_SECRET='test-secret')
class WebhookSecurityTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def post_delivery(self, valid=True, delivery='delivery-1'):
        raw = json.dumps({'action': 'opened', 'repository': {'id': 9, 'full_name': 'octo/demo'}}).encode()
        digest = hmac.new(b'test-secret', raw, hashlib.sha256).hexdigest()
        return self.client.post('/api/github/webhook/', raw, content_type='application/json',
            HTTP_X_GITHUB_EVENT='pull_request', HTTP_X_GITHUB_DELIVERY=delivery,
            HTTP_X_HUB_SIGNATURE_256=f'sha256={digest}' if valid else 'sha256=invalid')

    @patch('apps.reputation.views.process_webhook_event_task.delay')
    def test_valid_signature_persists_and_queues_delivery(self, delay):
        self.assertEqual(self.post_delivery().status_code, 202)
        self.assertTrue(WebhookEvent.objects.get(delivery_id='delivery-1').signature_valid)
        delay.assert_called_once()

    def test_invalid_signature_is_rejected(self):
        self.assertEqual(self.post_delivery(valid=False).status_code, 401)
        self.assertFalse(WebhookEvent.objects.exists())

    @patch('apps.reputation.views.process_webhook_event_task.delay')
    def test_duplicate_delivery_is_not_enqueued_twice(self, delay):
        self.post_delivery(); response = self.post_delivery()
        self.assertTrue(response.data['duplicate'])
        self.assertEqual(WebhookEvent.objects.count(), 1)
        delay.assert_called_once()


class ScoringAndVerificationTests(TestCase):
    def setUp(self):
        self.identity = GitHubIdentity.objects.create(github_user_id=101, username='dev')

    def test_merged_pr_is_scored_once_and_reversal_rebuilds_total(self):
        contribution = process_pull_request_event(action='closed', source='graphql_sync',
            pr={'number': 7, 'title': 'Useful change', 'merged': True, 'merged_at': '2026-01-01T00:00:00Z', 'user': {'id': 101, 'login': 'dev'}, 'changed_files': 2, 'additions': 10},
            repo_payload={'id': 22, 'full_name': 'org/repo', 'language': 'Python'})
        first = award_contribution_score(contribution); again = award_contribution_score(contribution)
        self.assertEqual(first.id, again.id)
        self.assertEqual(ContributionScore.objects.filter(contribution=contribution, transaction_type='award').count(), 1)
        self.assertGreater(DeveloperReputation.objects.get(identity=self.identity).total_xp, 0)
        reverse_contribution_score(contribution, reason='Reverted upstream')
        self.assertEqual(DeveloperReputation.objects.get(identity=self.identity).total_xp, 0)

    def test_unvalidated_webhook_merge_is_never_scored(self):
        contribution = process_pull_request_event(action='closed', source='webhook',
            pr={'number': 8, 'title': 'Change', 'merged': True, 'user': {'id': 101, 'login': 'dev'}},
            repo_payload={'id': 22, 'full_name': 'org/repo'}, live_validated=False)
        self.assertEqual(contribution.verification_status, 'under_review')
        self.assertFalse(ContributionScore.objects.filter(contribution=contribution).exists())

    def test_multiplier_matches_configured_formula(self):
        self.assertEqual(compute_multiplier(2, 2), 1.2)
