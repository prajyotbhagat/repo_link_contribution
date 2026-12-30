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
    ContributionScore,
    DeveloperReputation,
    GitHubIdentity,
    GitHubInstallation,
    GitHubSyncState,
    GuideStepProgress,
    ReputationNotification,
    WebhookEvent,
)
from apps.repositories.models import Issue as RepoIssue
from .serializers import BadgeSerializer, ContributionSerializer, DeveloperIdentitySerializer, NotificationSerializer
from .services.badges import get_badge_catalog
from .services.events import bump_identity_version, get_or_create_sync_state
from .services.github_oauth import (
    build_oauth_authorize_url,
    connect_github_account,
    disconnect_github_account,
    is_oauth_configured,
    verify_oauth_state,
)
from .services.learning import (
    classify_guide_step,
    complete_manual_milestone,
    evaluate_issue_guide_steps,
    get_learning_journey_payload,
)
from .services.levels import compute_level
from .services.ranking import get_developer_ranks, get_leaderboard, get_leaderboard_filters
from .services.scoring import (
    award_contribution_score,
    get_scoring_config,
    get_scoring_rule_version,
    rebuild_developer_reputation,
    reverse_contribution_score,
)
from .services.webhook_processor import SUPPORTED_WEBHOOK_EVENTS, verify_github_signature
from .tasks import process_webhook_event_task, sync_identity_task


def _serialize_sync_state(identity: GitHubIdentity | None) -> dict:
    if not identity:
        return {
            'status': 'disconnected',
            'initial_backfill_completed': False,
            'last_synced_at': None,
            'last_success_at': None,
            'next_retry_at': None,
            'consecutive_failures': 0,
            'last_error': '',
            'last_summary': {},
            'rate_limit_remaining': None,
            'state_version': 0,
        }
    st = GitHubSyncState.objects.filter(identity=identity).first()
    if not st:
        return {
            'status': identity.sync_status or 'idle',
            'initial_backfill_completed': False,
            'last_synced_at': identity.last_synced_at.isoformat() if identity.last_synced_at else None,
            'last_success_at': identity.last_synced_at.isoformat() if identity.last_synced_at else None,
            'next_retry_at': None,
            'consecutive_failures': 0,
            'last_error': '',
            'last_summary': {},
            'rate_limit_remaining': None,
            'state_version': 1,
        }
    return {
        'status': st.status,
        'initial_backfill_completed': st.initial_backfill_completed,
        'last_started_at': st.last_started_at.isoformat() if st.last_started_at else None,
        'last_synced_at': st.last_synced_at.isoformat() if st.last_synced_at else None,
        'last_success_at': st.last_success_at.isoformat() if st.last_success_at else None,
        'next_retry_at': st.next_retry_at.isoformat() if st.next_retry_at else None,
        'consecutive_failures': st.consecutive_failures,
        'last_error': st.last_error,
        'last_summary': st.last_summary or {},
        'rate_limit_remaining': st.rate_limit_remaining,
        'rate_limit_reset_at': st.rate_limit_reset_at.isoformat() if st.rate_limit_reset_at else None,
        'state_version': st.state_version,
    }


def _safe_delay(task, *args, **kwargs) -> bool:
    """Queue a Celery task safely without crashing the HTTP request during temporary Redis outages."""
    try:
        task.delay(*args, **kwargs)
        return True
    except Exception:
        return False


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
        'sync_state': _serialize_sync_state(identity),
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
            get_or_create_sync_state(identity)
            _safe_delay(sync_identity_task, identity.id, backfill=True)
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
        get_or_create_sync_state(identity)
        _safe_delay(sync_identity_task, identity.id, backfill=True)
        return HttpResponseRedirect(success_url)


class GitHubSyncView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        identity = GitHubIdentity.objects.filter(user=request.user).first()
        if not identity or not identity.oauth_access_token_encrypted:
            return Response({'detail': 'Connect GitHub before requesting a sync.'}, status=status.HTTP_409_CONFLICT)
        sync_state = get_or_create_sync_state(identity)
        backfill = bool(request.data.get('backfill'))
        sync_state.status = 'queued'
        sync_state.save(update_fields=['status', 'updated_at'])
        queued = _safe_delay(sync_identity_task, identity.id, backfill=backfill)
        return Response(
            {
                'accepted': True,
                'queued': queued,
                'sync_status': 'queued' if queued else 'pending_retry',
                'sync_state': _serialize_sync_state(identity),
            },
            status=status.HTTP_202_ACCEPTED,
        )


class GitHubSyncStatusView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        identity = GitHubIdentity.objects.filter(user=request.user).first()
        return Response({
            'connected': bool(identity),
            'username': identity.username if identity else '',
            'sync_state': _serialize_sync_state(identity),
        })


class GitHubSyncRetryView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        identity = GitHubIdentity.objects.filter(user=request.user).first()
        if not identity or not identity.oauth_access_token_encrypted:
            return Response({'detail': 'Connect GitHub before retrying sync.'}, status=status.HTTP_409_CONFLICT)
        sync_state = get_or_create_sync_state(identity)
        sync_state.status = 'queued'
        sync_state.next_retry_at = None
        sync_state.last_error = ''
        sync_state.save(update_fields=['status', 'next_retry_at', 'last_error', 'updated_at'])
        queued = _safe_delay(sync_identity_task, identity.id, backfill=not sync_state.initial_backfill_completed)
        return Response(
            {
                'accepted': True,
                'queued': queued,
                'sync_status': 'queued' if queued else 'pending_retry',
                'sync_state': _serialize_sync_state(identity),
            },
            status=status.HTTP_202_ACCEPTED,
        )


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
            _safe_delay(process_webhook_event_task, event.id)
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


class LearningMilestonesView(APIView):
    """Return the user's Learn with Guide journey with automatic GitHub verification evidence."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response(get_learning_journey_payload(request.user, evaluate=True))


class LearningMilestoneCompleteView(APIView):
    """Allow manual completion ONLY for non-verifiable educational milestones."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, slug):
        try:
            complete_manual_milestone(request.user, slug)
        except LookupError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except PermissionError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except ValueError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_409_CONFLICT)

        identity = GitHubIdentity.objects.filter(user=request.user).first()
        if identity:
            rebuild_developer_reputation(identity)
            bump_identity_version(identity)
        return Response(get_learning_journey_payload(request.user, evaluate=True))


class GuideProgressView(APIView):
    """Hybrid progress for issue-specific LearnWithBugsGuide steps (auto GitHub + persisted manual steps)."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, issue_id):
        issue = get_object_or_404(RepoIssue.objects.select_related('repository'), pk=issue_id)
        return Response(evaluate_issue_guide_steps(request.user, issue))

    def post(self, request, issue_id):
        issue = get_object_or_404(RepoIssue.objects.select_related('repository'), pk=issue_id)
        try:
            step_index = int(request.data.get('step_index'))
        except (TypeError, ValueError):
            return Response({'detail': 'Valid step_index is required.'}, status=status.HTTP_400_BAD_REQUEST)

        guide = issue.guide_structured if isinstance(issue.guide_structured, dict) else {}
        raw_steps = guide.get('steps') or []
        if step_index < 0 or step_index >= len(raw_steps):
            return Response({'detail': 'step_index out of range.'}, status=status.HTTP_400_BAD_REQUEST)

        step = raw_steps[step_index] if isinstance(raw_steps[step_index], dict) else {}
        mode, _ = classify_guide_step(step)
        if mode == 'automatic':
            return Response(
                {'detail': 'This step is verified automatically from your GitHub activity and cannot be toggled manually.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        is_completed = bool(request.data.get('completed', True))
        GuideStepProgress.objects.update_or_create(
            user=request.user,
            issue=issue,
            step_index=step_index,
            defaults={
                'step_title': str(step.get('title') or f"Step {step_index + 1}")[:255],
                'verification_mode': 'manual',
                'is_completed': is_completed,
                'completed_via': 'manual' if is_completed else '',
                'completed_at': timezone.now() if is_completed else None,
            },
        )
        return Response(evaluate_issue_guide_steps(request.user, issue))


class SyncSnapshotView(APIView):
    """Lightweight unified live snapshot powering Dashboard, AppShell, Profile, Learning & Notifications."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        identity = GitHubIdentity.objects.filter(user=request.user).first()
        sync_state = _serialize_sync_state(identity)
        notifs_qs = ReputationNotification.objects.filter(user=request.user)
        unread_count = notifs_qs.filter(is_read=False).count()

        reputation = None
        ranks = {'global_rank': None, 'monthly_rank': None, 'rolling_90d_rank': None}
        badges_count = 0
        recent_contributions = []

        if identity:
            rep = DeveloperReputation.objects.filter(identity=identity).first() or rebuild_developer_reputation(identity)
            level_progress = compute_level(rep.total_xp)
            reputation = {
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
            }
            ranks = get_developer_ranks(identity)
            badges_count = identity.badges.count()
            recent_qs = (
                Contribution.objects.filter(identity=identity)
                .prefetch_related('score_transactions')
                .order_by('-occurred_at')[:5]
            )
            recent_contributions = ContributionSerializer(recent_qs, many=True).data

        learning = get_learning_journey_payload(request.user, evaluate=False)

        return Response({
            'connected': bool(identity),
            'username': identity.username if identity else '',
            'state_version': sync_state['state_version'],
            'sync_state': sync_state,
            'reputation': reputation,
            'ranks': ranks,
            'badges_count': badges_count,
            'recent_contributions': recent_contributions,
            'learning_summary': learning['summary'],
            'notifications': {
                'unread_count': unread_count,
                'results': NotificationSerializer(notifs_qs[:15], many=True).data,
            },
        })


class ScoreBreakdownView(APIView):
    """Transparent scoring configuration and personal ledger breakdown."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        identity = GitHubIdentity.objects.filter(user=request.user).first()
        transactions = []
        if identity:
            tx_qs = (
                ContributionScore.objects.filter(identity=identity)
                .select_related('contribution')
                .order_by('-created_at')[:50]
            )
            transactions = [
                {
                    'id': str(tx.id),
                    'contribution_type': tx.contribution_type,
                    'transaction_type': tx.transaction_type,
                    'base_points': tx.base_points,
                    'impact_multiplier': tx.impact_multiplier,
                    'final_points': tx.final_points,
                    'scoring_rule_version': tx.scoring_rule_version,
                    'calculation_details': tx.calculation_details,
                    'reason': tx.reason,
                    'repository_full_name': tx.contribution.repository_full_name if tx.contribution_id else '',
                    'github_url': tx.contribution.github_url if tx.contribution_id else '',
                    'created_at': tx.created_at.isoformat(),
                }
                for tx in tx_qs
            ]
        return Response({
            'rule_version': get_scoring_rule_version(),
            'scoring_config': get_scoring_config(),
            'transactions': transactions,
        })
