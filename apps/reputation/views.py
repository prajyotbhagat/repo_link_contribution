import json

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Contribution, DeveloperReputation, GitHubIdentity, ReputationNotification, WebhookEvent
from .serializers import BadgeSerializer, ContributionSerializer, DeveloperIdentitySerializer, NotificationSerializer
from .services.github_oauth import (
    build_oauth_authorize_url, complete_oauth_connection, disconnect_github_account,
    is_oauth_configured, verify_oauth_state,
)
from .services.ranking import get_developer_ranks, get_leaderboard
from .services.scoring import rebuild_developer_reputation
from .services.webhook_processor import SUPPORTED_WEBHOOK_EVENTS, verify_github_signature
from .tasks import process_webhook_event_task, sync_identity_task


def _page_params(request):
    try:
        return max(1, int(request.query_params.get('page', 1))), min(100, max(1, int(request.query_params.get('page_size', 25))))
    except (TypeError, ValueError):
        return 1, 25


def _identity_payload(identity):
    rep = getattr(identity, 'reputation', None) or rebuild_developer_reputation(identity)
    return {
        'developer': DeveloperIdentitySerializer(identity).data,
        'reputation': {
            'total_xp': rep.total_xp, 'monthly_xp': rep.monthly_xp,
            'rolling_90d_xp': rep.rolling_90d_xp, 'level': rep.level,
            'level_title': rep.level_title, 'verified_contributions_count': rep.verified_contributions_count,
            'merged_prs_count': rep.merged_prs_count, 'reviews_count': rep.reviews_count,
            'issues_count': rep.issues_count, 'docs_prs_count': rep.docs_prs_count,
            'distinct_repositories_count': rep.distinct_repositories_count,
            'language_xp': rep.language_xp, 'topic_xp': rep.topic_xp,
            'last_verified_contribution_at': rep.last_verified_contribution_at,
        },
        'ranks': get_developer_ranks(identity),
        'badges': BadgeSerializer(identity.badges.all(), many=True).data,
    }


class GitHubConnectView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        if request.data.get('disconnect'):
            return Response({'disconnected': disconnect_github_account(user=request.user)})
        if not is_oauth_configured():
            return Response({'detail': 'GitHub OAuth is not configured.'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        code = request.data.get('code')
        if code:
            state_user_id = verify_oauth_state(request.data.get('state', ''))
            if state_user_id != request.user.id:
                return Response({'detail': 'Invalid or expired OAuth state.'}, status=status.HTTP_400_BAD_REQUEST)
            try:
                identity = complete_oauth_connection(user=request.user, code=code, redirect_uri=request.data.get('redirect_uri', ''))
            except PermissionError as exc:
                return Response({'detail': str(exc)}, status=status.HTTP_409_CONFLICT)
            except (ValueError, TypeError) as exc:
                return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
            sync_identity_task.delay(identity.id, backfill=True)
            return Response(_identity_payload(identity), status=status.HTTP_201_CREATED)
        url, oauth_state = build_oauth_authorize_url(user_id=request.user.id, redirect_uri=request.data.get('redirect_uri', ''))
        return Response({'authorize_url': url, 'state': oauth_state, 'scope': 'read:user'})


class GitHubProfileView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        identity = GitHubIdentity.objects.filter(user=request.user).first()
        if not identity:
            return Response({'connected': False, 'developer': None})
        return Response({'connected': True, **_identity_payload(identity)})


class GitHubOAuthCallbackView(APIView):
    """Server-side OAuth callback; tokens never traverse the browser."""
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request):
        user_id = verify_oauth_state(request.query_params.get('state', ''))
        code = request.query_params.get('code', '')
        if not user_id or not code:
            return Response({'detail': 'Invalid or expired OAuth state.'}, status=status.HTTP_400_BAD_REQUEST)
        user = get_object_or_404(get_user_model(), pk=user_id)
        try:
            identity = complete_oauth_connection(user=user, code=code)
        except (ValueError, PermissionError) as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        sync_identity_task.delay(identity.id, backfill=True)
        return HttpResponseRedirect(getattr(settings, 'GITHUB_OAUTH_SUCCESS_URL', '/#/reputation?github=connected'))


class GitHubSyncView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        identity = GitHubIdentity.objects.filter(user=request.user).first()
        if not identity or not identity.oauth_access_token_encrypted:
            return Response({'detail': 'Connect GitHub before requesting a sync.'}, status=status.HTTP_409_CONFLICT)
        sync_identity_task.delay(identity.id, backfill=bool(request.data.get('backfill')))
        return Response({'accepted': True, 'sync_status': 'queued'}, status=status.HTTP_202_ACCEPTED)


class GitHubWebhookView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def post(self, request):
        raw_body = request.body
        signature = request.headers.get('X-Hub-Signature-256', '')
        event_type = request.headers.get('X-GitHub-Event', '')
        delivery_id = request.headers.get('X-GitHub-Delivery', '')
        if not delivery_id or not event_type:
            return Response({'detail': 'Missing required GitHub delivery headers.'}, status=status.HTTP_400_BAD_REQUEST)
        if not verify_github_signature(raw_body, signature):
            return Response({'detail': 'Invalid webhook signature.'}, status=status.HTTP_401_UNAUTHORIZED)
        try:
            payload = json.loads(raw_body.decode('utf-8'))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return Response({'detail': 'Invalid JSON webhook payload.'}, status=status.HTTP_400_BAD_REQUEST)
        if not isinstance(payload, dict):
            return Response({'detail': 'Webhook payload must be an object.'}, status=status.HTTP_400_BAD_REQUEST)
        repo = payload.get('repository') or {}
        try:
            event, created = WebhookEvent.objects.get_or_create(
                delivery_id=delivery_id,
                defaults={
                    'event_type': event_type, 'action': str(payload.get('action') or ''),
                    'signature_valid': True, 'repository_full_name': repo.get('full_name', ''), 'payload': payload,
                    'status': 'pending' if event_type in SUPPORTED_WEBHOOK_EVENTS else 'ignored',
                },
            )
        except IntegrityError:
            event, created = WebhookEvent.objects.get_or_create(delivery_id=delivery_id)
        if not created:
            return Response({'accepted': True, 'duplicate': True, 'delivery_id': delivery_id}, status=status.HTTP_202_ACCEPTED)
        if event_type in SUPPORTED_WEBHOOK_EVENTS:
            process_webhook_event_task.delay(event.id)
        return Response({'accepted': True, 'delivery_id': delivery_id, 'supported': event_type in SUPPORTED_WEBHOOK_EVENTS}, status=status.HTTP_202_ACCEPTED)


class MyReputationView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        identity = get_object_or_404(GitHubIdentity, user=request.user)
        return Response(_identity_payload(identity))


class DeveloperProfileView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request, username):
        identity = get_object_or_404(GitHubIdentity, username__iexact=username, is_bot=False)
        return Response(_identity_payload(identity))


class DeveloperContributionsView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request, username):
        identity = get_object_or_404(GitHubIdentity, username__iexact=username, is_bot=False)
        qs = Contribution.objects.filter(identity=identity).select_related('repository').prefetch_related('score_transactions')
        state = request.query_params.get('status')
        kind = request.query_params.get('type')
        if state: qs = qs.filter(verification_status=state)
        if kind: qs = qs.filter(contribution_type=kind)
        page, page_size = _page_params(request)
        total = qs.count()
        items = qs[(page - 1) * page_size:page * page_size]
        return Response({'count': total, 'page': page, 'page_size': page_size, 'results': ContributionSerializer(items, many=True).data})


class DeveloperBadgesView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request, username):
        identity = get_object_or_404(GitHubIdentity, username__iexact=username, is_bot=False)
        return Response({'results': BadgeSerializer(identity.badges.all(), many=True).data})


class DeveloperActivityView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request, username):
        identity = get_object_or_404(GitHubIdentity, username__iexact=username, is_bot=False)
        items = Contribution.objects.filter(identity=identity, verification_status='verified').order_by('-occurred_at')[:100]
        points_by_day = {}
        for item in items:
            points_by_day[item.occurred_at.date().isoformat()] = points_by_day.get(item.occurred_at.date().isoformat(), 0) + sum(tx.final_points for tx in item.score_transactions.all())
        return Response({'activity': ContributionSerializer(items, many=True).data, 'points_by_day': points_by_day})


class NotificationsView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        qs = ReputationNotification.objects.filter(user=request.user)
        return Response({'results': NotificationSerializer(qs[:50], many=True).data})


class LeaderboardView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request, scope='global', language='', topic=''):
        page, page_size = _page_params(request)
        return Response(get_leaderboard(scope=scope, language=language, topic=topic, search=request.query_params.get('search', ''), sort_by=request.query_params.get('sort', 'score'), page=page, page_size=page_size))
