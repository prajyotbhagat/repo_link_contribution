from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.repositories.models import Issue, Repository, SavedIssue, UserProfile
from .models import CompanionMessage, CompanionProfile

User = get_user_model()


class CompanionApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username='dev@example.com', email='dev@example.com', password='pw')
        self.other = User.objects.create_user(username='other@example.com', email='other@example.com', password='pw')
        self.repo = Repository.objects.create(
            github_id=4201,
            name='py-ai-toolkit',
            owner='octo',
            full_name='octo/py-ai-toolkit',
            repo_url='https://github.com/octo/py-ai-toolkit',
            description='Beginner-friendly Python AI and machine learning toolkit',
            language='Python',
            topics=['ai', 'machine-learning', 'python'],
            stars=1800,
            good_first_issues_count=4,
            final_score=92.0,
        )
        self.issue = Issue.objects.create(
            repository=self.repo,
            github_issue_number=14,
            title='Add CLI flag for model cache',
            issue_url='https://github.com/octo/py-ai-toolkit/issues/14',
            state='open',
            difficulty=2,
            is_good_first_issue=True,
        )
        UserProfile.objects.create(user=self.other, skills=['Rust'], interests_text='other-user-secret-interest')
        SavedIssue.objects.create(user=self.other, issue=self.issue, status='saved')

    def test_profile_requires_auth_and_supports_preferences_and_reset(self):
        self.assertEqual(self.client.get('/api/companion/profile/').status_code, 401)

        self.client.force_authenticate(user=self.user)
        resp = self.client.get('/api/companion/profile/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['level'], 1)
        self.assertTrue(resp.data['personalization_enabled'])

        patch_resp = self.client.patch(
            '/api/companion/profile/',
            {
                'personalization_enabled': False,
                'preferred_languages': ['Python', 'TypeScript'],
                'widget_preferences': {'collapsed': True},
            },
            format='json',
        )
        self.assertEqual(patch_resp.status_code, 200)
        self.assertFalse(patch_resp.data['personalization_enabled'])
        self.assertTrue(patch_resp.data['widget_preferences']['collapsed'])

        CompanionMessage.objects.create(
            profile=CompanionProfile.objects.get(user=self.user),
            role='user',
            content='hello',
        )
        reset_resp = self.client.patch('/api/companion/profile/', {'reset_memory': True}, format='json')
        self.assertEqual(reset_resp.data['preferred_languages'], [])
        self.assertEqual(CompanionMessage.objects.filter(profile__user=self.user).count(), 0)

    def test_events_award_deduplicated_xp_and_achievements(self):
        # Anonymous event returns mood without persisting
        anon_resp = self.client.post('/api/companion/event/', {'event_type': 'repo_open', 'target_id': '4201'}, format='json')
        self.assertEqual(anon_resp.status_code, 200)
        self.assertEqual(anon_resp.data['xp_delta'], 0)

        self.client.force_authenticate(user=self.user)
        r1 = self.client.post('/api/companion/event/', {'event_type': 'repo_open', 'target_id': '4201'}, format='json')
        self.assertEqual(r1.status_code, 200)
        self.assertGreater(r1.data['xp_delta'], 0)
        slugs = [a['slug'] for a in r1.data['newly_earned_achievements']]
        self.assertIn('first_repo_discovered', slugs)

        # Duplicate target event awards 0 XP
        r_dup = self.client.post('/api/companion/event/', {'event_type': 'repo_open', 'target_id': '4201'}, format='json')
        self.assertEqual(r_dup.data['xp_delta'], 0)

        # Save, issue found, and PR completion milestones
        r2 = self.client.post('/api/companion/event/', {'event_type': 'repo_save', 'target_id': '4201'}, format='json')
        self.assertIn('first_repo_saved', [a['slug'] for a in r2.data['newly_earned_achievements']])

        r3 = self.client.post('/api/companion/event/', {'event_type': 'issue_save', 'target_id': '14'}, format='json')
        self.assertIn('first_issue_found', [a['slug'] for a in r3.data['newly_earned_achievements']])

        r4 = self.client.post('/api/companion/event/', {'event_type': 'contribution_complete', 'target_id': 'pr-1'}, format='json')
        self.assertIn('first_pull_request', [a['slug'] for a in r4.data['newly_earned_achievements']])

    def test_chat_uses_real_db_suggestions_respects_auth_privacy_and_history(self):
        self.client.force_authenticate(user=self.user)

        # Validation
        bad = self.client.post('/api/companion/chat/', {'message': '   '}, format='json')
        self.assertEqual(bad.status_code, 400)

        mock_client = MagicMock()
        mock_completion = MagicMock()
        mock_completion.choices = [
            MagicMock(
                message=MagicMock(
                    content='{"message": "Let\'s explore octo/py-ai-toolkit for Python AI! 🐱", "mood": "excited", "expression": "excited"}'
                )
            )
        ]
        mock_client.chat.completions.create.return_value = mock_completion

        with patch.dict('os.environ', {'GROQ_API_KEY': 'fake-key'}), \
             patch('groq.Groq', return_value=mock_client):
            resp = self.client.post(
                '/api/companion/chat/',
                {
                    'message': 'I want to contribute to a beginner-friendly Python AI project',
                    'context': {'page': 'dashboard', 'languages': ['Python'], 'interests': ['AI']},
                },
                format='json',
            )

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['mood'], 'excited')
        self.assertEqual(resp.data['expression'], 'excited')
        self.assertEqual(len(resp.data['suggestions']), 1)
        self.assertEqual(resp.data['suggestions'][0]['full_name'], 'octo/py-ai-toolkit')

        # Ensure other user's private profile text was NOT leaked into Groq prompt
        sent_messages = mock_client.chat.completions.create.call_args.kwargs['messages']
        self.assertNotIn('other-user-secret-interest', str(sent_messages))

        # History persistence and clearing
        hist = self.client.get('/api/companion/chat/')
        self.assertEqual(hist.status_code, 200)
        self.assertEqual(len(hist.data['messages']), 2)

        cleared = self.client.delete('/api/companion/chat/')
        self.assertEqual(cleared.status_code, 200)
        self.assertEqual(self.client.get('/api/companion/chat/').data['messages'], [])

    @patch('apps.companion.views.consume_daily_ai_request', return_value=False)
    def test_chat_rate_limit_returns_429(self, _mock_limit):
        resp = self.client.post('/api/companion/chat/', {'message': 'hello radar'}, format='json')
        self.assertEqual(resp.status_code, 429)
