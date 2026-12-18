import json
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import (
    AuditLog,
    Contribution,
    DeveloperReputation,
    GitHubIdentity,
    GitHubInstallation,
    ReputationNotification,
    WebhookEvent,
)
from .serializers import BadgeSerializer, ContributionSerializer, DeveloperIdentitySerializer, NotificationSerializer
from .services.badges import get_badge_catalog
from .services.github_oauth import (
    build_oauth_authorize_url,
    connect_github_account,
    disconnect_github_account,
    is_oauth_configured,
    verify_oauth_state,
)
from .services.levels import compute_level
from .services.ranking import get_developer_ranks, get_leaderboard, get_leaderboard_filters
from .services.scoring import award_contribution_score, rebuild_developer_reputation, reverse_contribution_score
from .services.webhook_processor import SUPPORTED_WEBHOOK_EVENTS, verify_github_signature
from .tasks import process_webhook_event_task, sync_identity_task


def _page_params(request):
    try:
        return (
            max(1, int(request.query_params.get('page', 1))),
            min(100, max(1, int(request.query_params.get('page_size', 25)))),
        )
    except (TypeError, ValueError):
        return 1, 25


def _resolve_public_identity(username: str) -> GitHubIdentity:
    identity = (
        GitHubIdentity.objects.filter(username__iexact=username, is_bot=False)
        .order_by('-is_verified', '-updated_at')
        .first()
    )
    if not identity:
        raise Http404('Developer profile not found.')
    return identity


def _identity_payload(identity: GitHubIdentity) -> dict:
    rep = DeveloperReputation.objects.filter(identity=identity).first() or rebuild_developer_reputation(identity)
    level_progress = compute_level(rep.total_xp)
    return {
        'developer': DeveloperIdentitySerializer(identity).data,
        'reputation': {
            'total_xp': rep.total_xp,
            'monthly_xp': rep.monthly_xp,
            'rolling_90d_xp': rep.rolling_90d_xp,
            'level': rep.level,
            'level_title': rep.level_title,
            'level_progress': level_progress,
            'verified_contributions_count': rep.verified_contributions_count,
            'merged_prs_count': rep.merged_prs_count,
            'reviews_count': rep.reviews_count,
            'issues_count': rep.issues_count,
            'docs_prs_count': rep.docs_prs_count,
            'distinct_repositories_count': rep.distinct_repositories_count,
            'language_xp': rep.language_xp,
            'topic_xp': rep.topic_xp,
            'last_verified_contribution_at': rep.last_verified_contribution_at,
        },
        'ranks': get_developer_ranks(identity),
        'badges': BadgeSerializer(identity.badges.all(), many=True).data,
        'badge_catalog': get_badge_catalog(identity, rep),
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
                identity = connect_github_account(
                    user=request.user,
                    code=code,
                    redirect_uri=request.data.get('redirect_uri', ''),
                )
            except PermissionError as exc:
                return Response({'detail': str(exc)}, status=status.HTTP_409_CONFLICT)
            except (ValueError, TypeError) as exc:
                return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
            sync_identity_task.delay(identity.id, backfill=True)
            return Response(_identity_payload(identity), status=status.HTTP_201_CREATED)
        url, oauth_state = build_oauth_authorize_url(
            user_id=request.user.id,
            redirect_uri=request.data.get('redirect_uri', ''),
        )
        return Response({'authorize_url': url, 'state': oauth_state, 'scope': 'read:user'})


class GitHubProfileView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        identity = GitHubIdentity.objects.filter(user=request.user).first()
        callback_uri = (getattr(settings, 'GITHUB_OAUTH_REDIRECT_URI', '') or '').strip()
        if not identity:
            return Response({
                'connected': False,
                'oauth_configured': is_oauth_configured(),
                'oauth_redirect_uri': callback_uri,
                'developer': None,
            })
        return Response({
            'connected': True,
            'oauth_configured': is_oauth_configured(),
            'oauth_redirect_uri': callback_uri,
            **_identity_payload(identity),
        })


class GitHubAppView(APIView):
    """Public GitHub App installation metadata for repository owners."""
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        slug = getattr(settings, 'GITHUB_APP_SLUG', 'reporadar') or 'reporadar'
        install_url = f"https://github.com/apps/{slug}/installations/new"
        active_count = GitHubInstallation.objects.filter(is_active=True).count()
        return Response({
            'app_slug': slug,
            'install_url': install_url,
            'active_installations_count': active_count,
            'oauth_configured': is_oauth_configured(),
        })


class GitHubOAuthCallbackView(APIView):
    """Server-side OAuth callback; tokens never traverse the browser."""
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request):
        success_url = getattr(settings, 'GITHUB_OAUTH_SUCCESS_URL', '/#/reputation?github=connected')
        oauth_error = request.query_params.get('error', '')
        if oauth_error:
            sep = '&' if '?' in success_url else '?'
            return HttpResponseRedirect(
                f"{success_url.split('?')[0]}{sep}{urlencode({'oauth_error': oauth_error})}"
            )
        user_id = verify_oauth_state(request.query_params.get('state', ''))
        code = request.query_params.get('code', '')
        if not user_id or not code:
            return Response({'detail': 'Invalid or expired OAuth state.'}, status=status.HTTP_400_BAD_REQUEST)
        user = get_object_or_404(get_user_model(), pk=user_id)
        try:
            identity = connect_github_account(user=user, code=code)
        except (ValueError, PermissionError) as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        sync_identity_task.delay(identity.id, backfill=True)
        return HttpResponseRedirect(success_url)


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
                    'event_type': event_type,
                    'action': str(payload.get('action') or ''),
                    'signature_valid': True,
                    'repository_full_name': repo.get('full_name', ''),
                    'payload': payload,
                    'status': 'pending' if event_type in SUPPORTED_WEBHOOK_EVENTS else 'ignored',
                },
            )
        except IntegrityError:
            event, created = WebhookEvent.objects.get_or_create(delivery_id=delivery_id)
        if not created:
            return Response({'accepted': True, 'duplicate': True, 'delivery_id': delivery_id}, status=status.HTTP_202_ACCEPTED)
        if event_type in SUPPORTED_WEBHOOK_EVENTS:
            process_webhook_event_task.delay(event.id)
        return Response(
            {'accepted': True, 'delivery_id': delivery_id, 'supported': event_type in SUPPORTED_WEBHOOK_EVENTS},
            status=status.HTTP_202_ACCEPTED,
        )


class MyReputationView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        identity = get_object_or_404(GitHubIdentity, user=request.user)
        return Response(_identity_payload(identity))


class DeveloperProfileView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request, username):
        identity = _resolve_public_identity(username)
        return Response(_identity_payload(identity))


class DeveloperContributionsView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request, username):
        identity = _resolve_public_identity(username)
        qs = Contribution.objects.filter(identity=identity).select_related('repository').prefetch_related('score_transactions')
        state = request.query_params.get('status')
        kind = request.query_params.get('type')
        language = request.query_params.get('language')
        sort = request.query_params.get('sort', 'newest')
        if state:
            qs = qs.filter(verification_status=state)
        if kind:
            qs = qs.filter(contribution_type=kind)
        if language:
            qs = qs.filter(repository_language__iexact=language)
        if sort == 'oldest':
            qs = qs.order_by('occurred_at')
        else:
            qs = qs.order_by('-occurred_at')
        page, page_size = _page_params(request)
        total = qs.count()
        items = qs[(page - 1) * page_size : page * page_size]
        return Response({
            'count': total,
            'page': page,
            'page_size': page_size,
            'total_pages': max(1, (total + page_size - 1) // page_size),
            'results': ContributionSerializer(items, many=True).data,
        })


class DeveloperBadgesView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request, username):
        identity = _resolve_public_identity(username)
        rep = getattr(identity, 'reputation', None) or rebuild_developer_reputation(identity)
        return Response({
            'results': BadgeSerializer(identity.badges.all(), many=True).data,
            'catalog': get_badge_catalog(identity, rep),
        })


class DeveloperActivityView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request, username):
        identity = _resolve_public_identity(username)
        items = (
            Contribution.objects.filter(identity=identity, verification_status='verified')
            .prefetch_related('score_transactions')
            .order_by('-occurred_at')[:120]
        )
        points_by_day = {}
        count_by_day = {}
        for item in items:
            day_key = item.occurred_at.date().isoformat()
            pts = sum(tx.final_points for tx in item.score_transactions.all())
            points_by_day[day_key] = points_by_day.get(day_key, 0) + pts
            count_by_day[day_key] = count_by_day.get(day_key, 0) + 1
        return Response({
            'activity': ContributionSerializer(items[:40], many=True).data,
            'points_by_day': points_by_day,
            'count_by_day': count_by_day,
        })


class NotificationsView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        qs = ReputationNotification.objects.filter(user=request.user)
        unread_count = qs.filter(is_read=False).count()
        return Response({
            'unread_count': unread_count,
            'results': NotificationSerializer(qs[:50], many=True).data,
        })


class NotificationsMarkReadView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        qs = ReputationNotification.objects.filter(user=request.user, is_read=False)
        ids = request.data.get('ids')
        if isinstance(ids, list) and ids:
            qs = qs.filter(id__in=ids)
        updated = qs.update(is_read=True)
        return Response({'marked_read': updated, 'unread_count': ReputationNotification.objects.filter(user=request.user, is_read=False).count()})


class LeaderboardView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request, scope='global', language='', topic=''):
        page, page_size = _page_params(request)
        eff_language = language or request.query_params.get('language', '')
        eff_topic = topic or request.query_params.get('topic', '')
        return Response(
            get_leaderboard(
                scope=scope,
                language=eff_language,
                topic=eff_topic,
                search=request.query_params.get('search', ''),
                sort_by=request.query_params.get('sort', 'score'),
                page=page,
                page_size=page_size,
            )
        )


class LeaderboardFiltersView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        return Response(get_leaderboard_filters())


class AdminContributionReviewView(APIView):
    """Staff-only endpoint to inspect/approve or reverse flagged contributions with full audit logging."""
    permission_classes = [permissions.IsAdminUser]

    def post(self, request, contribution_id):
        contribution = get_object_or_404(Contribution, pk=contribution_id)
        decision = request.data.get('action')
        reason = (request.data.get('reason') or 'Administrative review').strip()

        if decision == 'approve':
            if contribution.verification_status == 'reversed':
                return Response({'detail': 'Reversed contributions cannot be auto-approved.'}, status=status.HTTP_400_BAD_REQUEST)
            contribution.verification_status = 'verified'
            contribution.suspicious_flag = False
            contribution.suspicious_reason = ''
            contribution.verified_at = timezone.now()
            contribution.save(update_fields=['verification_status', 'suspicious_flag', 'suspicious_reason', 'verified_at', 'updated_at'])
            AuditLog.objects.create(
                actor=request.user,
                action='admin_approve_contribution',
                target_type='Contribution',
                target_id=str(contribution.id),
                details={'reason': reason},
            )
            award_contribution_score(contribution)
        elif decision == 'reverse':
            reverse_contribution_score(contribution, reason=reason, actor=request.user)
        elif decision == 'reject':
            if contribution.verification_status == 'verified':
                reverse_contribution_score(contribution, reason=reason, actor=request.user)
            contribution.verification_status = 'rejected'
            contribution.suspicious_flag = True
            contribution.suspicious_reason = reason
            contribution.save(update_fields=['verification_status', 'suspicious_flag', 'suspicious_reason', 'updated_at'])
            AuditLog.objects.create(
                actor=request.user,
                action='admin_reject_contribution',
                target_type='Contribution',
                target_id=str(contribution.id),
                details={'reason': reason},
            )
        else:
            return Response({'detail': 'Invalid action. Use approve, reverse, or reject.'}, status=status.HTTP_400_BAD_REQUEST)

        return Response(ContributionSerializer(contribution).data)
