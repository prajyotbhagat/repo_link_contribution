from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from .github_app import GitHubAppAuth


class GitHubAppAuthTests(SimpleTestCase):
    @patch('apps.crawler.github_app.requests.post')
    def test_installation_token_is_reused_until_near_expiry(self, post):
        post.return_value = Mock(
            json=lambda: {'token': 'installation-token'},
            raise_for_status=Mock(),
        )
        auth = GitHubAppAuth(app_id='1', installation_id='2', private_key='pem')
        with patch.object(auth, '_app_jwt', return_value='signed-jwt'):
            self.assertEqual(auth.headers()['Authorization'], 'Bearer installation-token')
            self.assertEqual(auth.headers()['Authorization'], 'Bearer installation-token')

        self.assertEqual(post.call_count, 1)
        self.assertNotIn('token ', auth.headers()['Authorization'].lower())
        self.assertEqual(post.call_args.kwargs['headers']['Authorization'], 'Bearer signed-jwt')

    def test_unconfigured_app_has_no_personal_token_fallback(self):
        auth = GitHubAppAuth(app_id='', installation_id='', private_key='')
        self.assertNotIn('Authorization', auth.headers())
