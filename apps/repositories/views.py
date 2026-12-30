import math
import os
from datetime import datetime, timezone, timedelta
from django.contrib.auth import authenticate, get_user_model
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.exceptions import TokenError
from django.views.decorators.cache import cache_page
from django.utils.decorators import method_decorator
import logging
from django.conf import settings
from django.db import transaction
from django.db.models import Count, Exists, OuterRef, Prefetch, Q

from .models import (Repository, RepositoryWatch, Issue, BeginnerChatSession, ChatMessage,
                     UserProfile, SavedIssue, Contribution, RepositoryClaim, GuideFeedback, IssueFeedback)
from .serializers import RepositorySerializer, RepositoryListSerializer, IssueSerializer, ProfileSerializer
from .limits import consume_daily_ai_request
from .matching import lexical_score, cosine_similarity as embedding_similarity
from .github_service import (
    DEFAULT_COMMITS_PER_PAGE,
    DEFAULT_CONTRIBUTORS_PER_PAGE,
    MAX_PER_PAGE,
    GitHubServiceError,
    LiveGitHubRepositoryService,
    enforce_client_rate_limit,
    parse_bool_flag,
    parse_bounded_int,
)

logger = logging.getLogger(__name__)

User = get_user_model()

def cosine_similarity(v1, v2):
    dot_product = sum(a * b for a, b in zip(v1, v2))
    norm_v1 = math.sqrt(sum(a * a for a in v1))
    norm_v2 = math.sqrt(sum(b * b for b in v2))
    if norm_v1 == 0 or norm_v2 == 0:
        return 0.0
    return dot_product / (norm_v1 * norm_v2)


def serialize_user(user):
    return {
        'id': user.id,
        'email': user.email,
        'username': user.get_username(),
    }


class AuthStatusView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        if not request.user.is_authenticated:
            return Response({'authenticated': False, 'user': None})
        return Response({'authenticated': True, 'user': serialize_user(request.user)})


class RegisterView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        email = (request.data.get('email') or '').strip().lower()
        password = request.data.get('password') or ''

        if not email or not password:
            return Response({'detail': 'Email and password are required.'}, status=status.HTTP_400_BAD_REQUEST)

        if User.objects.filter(email__iexact=email).exists():
            return Response({'detail': 'An account with that email already exists.'}, status=status.HTTP_400_BAD_REQUEST)

        user = User.objects.create_user(username=email, email=email, password=password)
        refresh = RefreshToken.for_user(user)
        return Response({
            'authenticated': True,
            'user': serialize_user(user),
            'access': str(refresh.access_token),
            'refresh': str(refresh),
        }, status=status.HTTP_201_CREATED)


class LoginView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        email = (request.data.get('email') or '').strip().lower()
        password = request.data.get('password') or ''

        if not email or not password:
            return Response({'detail': 'Email and password are required.'}, status=status.HTTP_400_BAD_REQUEST)

        user = User.objects.filter(email__iexact=email).first()
        if not user:
            return Response({'detail': 'Invalid email or password.'}, status=status.HTTP_400_BAD_REQUEST)

        authenticated_user = authenticate(request, username=user.username, password=password)
        if not authenticated_user:
            return Response({'detail': 'Invalid email or password.'}, status=status.HTTP_400_BAD_REQUEST)

        refresh = RefreshToken.for_user(authenticated_user)
        return Response({
            'authenticated': True,
            'user': serialize_user(authenticated_user),
            'access': str(refresh.access_token),
            'refresh': str(refresh),
        })


class LogoutView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        try:
            refresh_token = request.data.get('refresh')
            if refresh_token:
                token = RefreshToken(refresh_token)
                token.blacklist()
        except TokenError:
            pass
        return Response({'authenticated': False, 'user': None})


class RepositoryViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Repository.objects.all()
    serializer_class = RepositorySerializer

    def get_serializer_class(self):
        if self.action in ('list', 'top', 'recommendations'):
            return RepositoryListSerializer
        return RepositorySerializer

    def _optimize_list_queryset(self, qs, user):
        cutoff = datetime.now(timezone.utc) - timedelta(days=5)
        recent_issues_qs = (
            Issue.objects.filter(created_at__gte=cutoff)
            .only(
                'id', 'repository_id', 'github_issue_number', 'title', 'issue_url',
                'state', 'labels', 'created_at', 'is_good_first_issue',
                'difficulty', 'est_hours', 'comment_count',
            )
            .order_by('-created_at')
        )
        qs = qs.defer('readme', 'embedding').annotate(
            annotated_recent_issues_count=Count(
                'issues',
                filter=Q(issues__created_at__gte=cutoff),
                distinct=True,
            )
        ).prefetch_related(
            Prefetch('issues', queryset=recent_issues_qs, to_attr='prefetched_recent_issues')
        )
        if user and user.is_authenticated:
            qs = qs.annotate(
                annotated_is_starred=Exists(
                    RepositoryWatch.objects.filter(repository=OuterRef('pk'), user=user)
                )
            )
        return qs

    def get_queryset(self):
        if self.action == 'list':
            return self._optimize_list_queryset(Repository.objects.all(), self.request.user)
        return Repository.objects.defer('embedding')

    @action(detail=False, methods=['get'])
    def top(self, request):
        limit = min(int(request.query_params.get('limit', 500)), 500)
        top_repos = self._optimize_list_queryset(
            Repository.objects.order_by('-final_score'), request.user
        )[:limit]
        serializer = self.get_serializer(top_repos, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=['get'])
    def recent_issues(self, request, pk=None):
        """GET /api/repos/{id}/recent_issues/ — open issues from the last 5 days."""
        repo = self.get_object()
        cutoff = datetime.now(timezone.utc) - timedelta(days=5)
        issues = repo.issues.filter(
            created_at__gte=cutoff, state='open'
        ).order_by('-created_at')
        serializer = IssueSerializer(issues, many=True)
        return Response({
            'repository': repo.full_name,
            'count': issues.count(),
            'issues': serializer.data,
        })

    @action(detail=False, methods=['get'])
    def recommendations(self, request):
        query = request.query_params.get('query', '').strip()
        language = request.query_params.get('language')
        limit = min(int(request.query_params.get('limit', 50)), 500)

        repos = Repository.objects.all()

        if language:
            repos = repos.filter(language__iexact=language)

        api_key = os.environ.get("GEMINI_API_KEY")

        # Robust check to see if database has vector embeddings populated
        has_embeddings = False
        if query and api_key:
            has_embeddings = repos.exclude(embedding__isnull=True).exclude(embedding=[]).exists()

        if query and api_key and has_embeddings:
            try:
                from google import genai
                client = genai.Client(api_key=api_key)
                result = client.models.embed_content(model=settings.GEMINI_EMBEDDING_MODEL, contents=query)
                query_embedding = result.embeddings[0].values

                repos_list = list(repos.only('id', 'embedding'))
                scored_repos = []
                for repo in repos_list:
                    if repo.embedding:
                        sim = cosine_similarity(query_embedding, repo.embedding)
                        scored_repos.append((sim, repo.id))
                    else:
                        scored_repos.append((-1.0, repo.id))

                scored_repos.sort(key=lambda x: x[0], reverse=True)
                ordered_ids = [repo_id for _, repo_id in scored_repos[:limit]]
                repo_map = {
                    r.id: r
                    for r in self._optimize_list_queryset(
                        Repository.objects.filter(id__in=ordered_ids), request.user
                    )
                }
                repos_res = [repo_map[rid] for rid in ordered_ids if rid in repo_map]

                serializer = self.get_serializer(repos_res, many=True)
                return Response(serializer.data)
            except Exception:
                logger.exception("Query embedding generation failed")

        # --- FALLBACK TEXT SEARCH ---
        # If semantic search is unavailable, unsupported, or fails, run standard SQL keyword matching
        if query:
            words = query.split()
            q_objects = Q()
            for word in words:
                q_objects &= (
                    Q(name__icontains=word) |
                    Q(description__icontains=word) |
                    Q(language__icontains=word) |
                    Q(owner__icontains=word)
                )
            repos = repos.filter(q_objects)

        repos = self._optimize_list_queryset(repos.order_by('-final_score'), request.user)[:limit]
        serializer = self.get_serializer(repos, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def star(self, request, pk=None):
        repo = self.get_object()
        watch, created = RepositoryWatch.objects.get_or_create(user=request.user, repository=repo)
        return Response({
            'starred': True,
            'created': created,
            'repository_id': repo.id,
            'watch_id': watch.id,
        })

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def unstar(self, request, pk=None):
        repo = self.get_object()
        deleted, _ = RepositoryWatch.objects.filter(user=request.user, repository=repo).delete()
        return Response({
            'starred': False,
            'deleted': bool(deleted),
            'repository_id': repo.id,
        })

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def save_issue(self, request, pk=None):
        issue = Issue.objects.filter(repository_id=pk, id=request.data.get('issue_id')).first()
        if not issue:
            return Response({'detail': 'Issue not found.'}, status=status.HTTP_404_NOT_FOUND)
        saved, created = SavedIssue.objects.get_or_create(user=request.user, issue=issue)
        return Response({'saved': True, 'created': created, 'issue_id': issue.id})

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def unsave_issue(self, request, pk=None):
        deleted, _ = SavedIssue.objects.filter(user=request.user, issue_id=request.data.get('issue_id'), issue__repository_id=pk).delete()
        return Response({'saved': False, 'deleted': bool(deleted)})


class ProfileView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        return Response({'email': request.user.email, **ProfileSerializer(profile).data})

    def _save(self, request, partial):
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        serializer = ProfileSerializer(profile, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        profile = serializer.save(skills=[x.strip()[:64] for x in serializer.validated_data.get('skills', profile.skills) if x.strip()][:20])
        from apps.analytics.tasks import embed_profile
        transaction.on_commit(lambda: embed_profile.delay(profile.id))
        return Response({'email': request.user.email, **ProfileSerializer(profile).data}, status=status.HTTP_200_OK)

    def put(self, request): return self._save(request, partial=False)
    def patch(self, request): return self._save(request, partial=True)


class IssueMatchesView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        limit = min(max(int(request.query_params.get('limit', 20)), 1), 50)
        language = request.query_params.get('language', '').strip()
        max_difficulty = min(max(int(request.query_params.get('max_difficulty', 5)), 1), 5)
        issues = Issue.objects.select_related('repository').filter(state='open', difficulty__lte=max_difficulty)
        if language: issues = issues.filter(repository__language__iexact=language)
        issues = list(issues.order_by('-created_at')[:300])
        cold_start = not profile.skills and not profile.interests_text
        if cold_start:
            issues = [i for i in issues if i.is_good_first_issue or (i.repository.beginner_score >= 10 and i.repository.maintenance_score >= 50)]
        dismissed = list(IssueFeedback.objects.filter(user=request.user, kind='not_relevant').select_related('issue').exclude(issue__embedding__isnull=True))
        matches = []
        for issue in issues:
            semantic = max(0, embedding_similarity(profile.embedding, issue.embedding)) if profile.embedding and issue.embedding else 0
            skill = lexical_score(profile.skills, issue)
            difficulty_fit = 1 - abs(profile.level - issue.difficulty) / 4
            maintenance = issue.repository.maintenance_score / 100
            age = max(0, (datetime.now(timezone.utc) - issue.created_at).days) if issue.created_at else 30
            recency = math.exp(-age / 30)
            score = .35 * semantic + .25 * skill + .20 * difficulty_fit + .12 * maintenance + .08 * recency
            # Explicit not-relevant feedback lowers semantically similar issues.
            if issue.embedding and any(embedding_similarity(issue.embedding, f.issue.embedding) > .7 for f in dismissed): score -= .20
            reasons = []
            skills = [s for s in profile.skills if s.lower() in f"{issue.repository.language or ''} {' '.join(issue.repository.topics)}".lower()]
            if skills: reasons.append(f"Uses {', '.join(skills[:2])}")
            if abs(profile.level - issue.difficulty) <= 1: reasons.append('Right difficulty for you')
            if issue.repository.maintenance_score >= 70: reasons.append('Maintainers respond fast')
            if issue.is_good_first_issue: reasons.append('Labeled good first issue')
            matches.append((score, issue, reasons[:3]))
        matches.sort(key=lambda item: item[0], reverse=True)
        result = []
        for score, issue, reasons in matches[:limit]:
            result.append({'issue': IssueSerializer(issue, context={'request': request}).data, 'repo': {'id': issue.repository_id, 'full_name': issue.repository.full_name, 'language': issue.repository.language, 'maintenance_score': issue.repository.maintenance_score}, 'match': round(max(0, score) * 100), 'reasons': reasons, 'difficulty': issue.difficulty, 'est_hours': issue.est_hours})
        return Response({'results': result, 'cold_start': cold_start})


class SavedIssuesView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    def get(self, request):
        saved = SavedIssue.objects.filter(user=request.user).select_related('issue__repository').order_by('-updated_at')
        results = [
            {
                'id': x.id,
                'status': x.status,
                'updated_at': x.updated_at.isoformat() if x.updated_at else None,
                'issue': IssueSerializer(x.issue, context={'request': request}).data,
            }
            for x in saved
        ]
        # Authoritative contribution counts per repository from the user's linked GitHub identity
        user_contributions_by_repo = {}
        try:
            from django.db.models import Count
            from apps.reputation.models import Contribution as RepContribution, GitHubIdentity
            identity = GitHubIdentity.objects.filter(user=request.user).first()
            if identity:
                rows = (
                    RepContribution.objects.filter(identity=identity, verification_status='verified')
                    .values('repository_full_name')
                    .annotate(c=Count('id'))
                )
                user_contributions_by_repo = {
                    (r['repository_full_name'] or '').lower(): r['c']
                    for r in rows if r.get('repository_full_name')
                }
        except Exception:
            user_contributions_by_repo = {}

        status_counts = {}
        for item in results:
            st = item['status']
            status_counts[st] = status_counts.get(st, 0) + 1

        return Response({
            'results': results,
            'status_counts': status_counts,
            'user_contributions_by_repo': user_contributions_by_repo,
        })
    def post(self, request):
        issue = Issue.objects.filter(id=request.data.get('issue_id')).first()
        if not issue: return Response({'detail': 'Issue not found.'}, status=404)
        status_value = request.data.get('status', 'saved')
        if status_value not in dict(SavedIssue.STATUS_CHOICES): return Response({'detail': 'Invalid status.'}, status=400)
        saved, created = SavedIssue.objects.update_or_create(user=request.user, issue=issue, defaults={'status': status_value})
        return Response({'id': saved.id, 'status': saved.status}, status=201 if created else 200)
    def patch(self, request, saved_id):
        saved = SavedIssue.objects.filter(id=saved_id, user=request.user).first()
        if not saved: return Response({'detail': 'Saved issue not found.'}, status=404)
        if request.data.get('status') not in dict(SavedIssue.STATUS_CHOICES): return Response({'detail': 'Invalid status.'}, status=400)
        saved.status = request.data['status']; saved.save(update_fields=['status', 'updated_at'])
        return Response({'id': saved.id, 'status': saved.status})
    def delete(self, request, saved_id):
        deleted, _ = SavedIssue.objects.filter(id=saved_id, user=request.user).delete()
        return Response(status=204 if deleted else 404)


class IssueFeedbackKindView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    def post(self, request, issue_id):
        kind = request.data.get('kind')
        if kind not in dict(IssueFeedback.KINDS): return Response({'detail': 'Invalid feedback kind.'}, status=400)
        IssueFeedback.objects.get_or_create(user=request.user, issue_id=issue_id, kind=kind)
        return Response({'kind': kind}, status=201)


class StructuredGuideView(APIView):
    """Lazy web-only guide generation. Notification email code never calls this."""
    permission_classes = [permissions.AllowAny]

    def get(self, request, issue_id):
        issue = Issue.objects.filter(id=issue_id).first()
        if not issue:
            return Response({'detail': 'Issue not found.'}, status=404)
        from apps.analytics.summarizer import generate_structured_learning_guide, is_valid_structured_learning_guide
        force = request.query_params.get('force') in ('1', 'true', 'True')
        if force or not is_valid_structured_learning_guide(issue.guide_structured):
            guide = generate_structured_learning_guide(
                issue.title, issue.body or '', issue.difficulty, issue.est_hours
            )
            if not is_valid_structured_learning_guide(guide):
                return Response({'detail': 'The guide could not be generated. Please try again.'}, status=503)
            issue.guide_structured = guide
            issue.save(update_fields=['guide_structured'])
        return Response({'guide_structured': issue.guide_structured})


class ContributionsView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        items = Contribution.objects.filter(user=request.user).select_related('issue__repository').order_by('-updated_at')
        return Response({'contributions': [{'id': x.id, 'status': x.status, 'note': x.note, 'updated_at': x.updated_at, 'issue': IssueSerializer(x.issue, context={'request': request}).data} for x in items]})

    def post(self, request):
        issue = Issue.objects.filter(id=request.data.get('issue_id')).first()
        if not issue: return Response({'detail': 'Issue not found.'}, status=404)
        item, _ = Contribution.objects.update_or_create(user=request.user, issue=issue, defaults={'status': request.data.get('status', 'planned'), 'note': (request.data.get('note') or '')[:1000]})
        return Response({'id': item.id, 'status': item.status}, status=status.HTTP_201_CREATED)

    def patch(self, request, contribution_id):
        item = Contribution.objects.filter(id=contribution_id, user=request.user).first()
        if not item: return Response({'detail': 'Contribution not found.'}, status=404)
        if request.data.get('status') in dict(Contribution.STATUS_CHOICES): item.status = request.data['status']
        if 'note' in request.data: item.note = (request.data['note'] or '')[:1000]
        item.save(); return Response({'id': item.id, 'status': item.status})


class GuideFeedbackView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, issue_id):
        if not isinstance(request.data.get('helpful'), bool): return Response({'detail': 'helpful must be boolean.'}, status=400)
        feedback, _ = GuideFeedback.objects.update_or_create(issue_id=issue_id, user=request.user, defaults={'helpful': request.data['helpful'], 'comment': (request.data.get('comment') or '')[:1000]})
        return Response({'helpful': feedback.helpful})


def approved_claim(user, repo_id):
    return user.is_staff or RepositoryClaim.objects.filter(user=user, repository_id=repo_id, status='approved').exists()


class MaintainerClaimView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    def post(self, request):
        repo = Repository.objects.filter(id=request.data.get('repository_id')).first()
        if not repo: return Response({'detail': 'Repository not found.'}, status=404)
        claim, created = RepositoryClaim.objects.get_or_create(repository=repo, user=request.user)
        if request.user.is_staff and claim.status != 'approved': claim.status = 'approved'; claim.save(update_fields=['status'])
        return Response({'repository_id': repo.id, 'status': claim.status, 'created': created}, status=201 if created else 200)


class MaintainerDashboardView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    def get(self, request):
        claims = RepositoryClaim.objects.filter(user=request.user).select_related('repository')
        return Response({'repositories': [{'id': c.repository_id, 'full_name': c.repository.full_name, 'status': c.status,
          'issues': IssueSerializer(c.repository.issues.all().order_by('-created_at')[:30], many=True, context={'request': request}).data if c.status == 'approved' or request.user.is_staff else []} for c in claims]})


class MaintainerStatsView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    def get(self, request, repo_id):
        if not approved_claim(request.user, repo_id): return Response({'detail': 'Approved maintainer claim required.'}, status=403)
        repo = Repository.objects.get(id=repo_id)
        feedback = GuideFeedback.objects.filter(issue__repository=repo)
        return Response({'watchers': repo.watches.count(), 'saved_issues': SavedIssue.objects.filter(issue__repository=repo).count(), 'contributions': Contribution.objects.filter(issue__repository=repo).count(), 'guides': repo.issues.exclude(ai_learning_guide__isnull=True).count(), 'helpful_feedback': feedback.filter(helpful=True).count(), 'unhelpful_feedback': feedback.filter(helpful=False).count()})


class MaintainerGuideView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    def patch(self, request, issue_id):
        issue = Issue.objects.select_related('repository').filter(id=issue_id).first()
        if not issue: return Response({'detail': 'Issue not found.'}, status=404)
        if not approved_claim(request.user, issue.repository_id): return Response({'detail': 'Approved maintainer claim required.'}, status=403)
        guide = (request.data.get('guide') or '').strip()
        if not guide: return Response({'detail': 'Guide cannot be blank.'}, status=400)
        issue.ai_learning_guide = guide[:12000]; issue.save(update_fields=['ai_learning_guide'])
        return Response(IssueSerializer(issue, context={'request': request}).data)


class ChatStartView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        if not consume_daily_ai_request(request.user.id):
            return Response({'error': 'Daily AI request limit reached.'}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        issue_id = request.data.get('issue_id')
        try:
            issue = Issue.objects.select_related('repository').get(id=issue_id)
        except Issue.DoesNotExist:
            return Response({'error': 'Issue not found'}, status=status.HTTP_404_NOT_FOUND)

        session = BeginnerChatSession.objects.create(
            user=request.user,
            issue=issue
        )

        repo = issue.repository
        
        system_prompt = (
            "You are a helpful programming mentor. A beginner developer wants to contribute to an open-source project.\n"
            f"Repository Name: {repo.full_name}\n"
            f"Repository Description: {repo.description}\n"
            f"Language: {repo.language}\n"
            f"Issue Title: {issue.title}\n"
            f"Issue Body: {issue.body[:2000]}\n\n"
            "Provide a brief, encouraging summary of the repository and the task. Ask them if they are ready to get started. Keep it concise."
        )

        ChatMessage.objects.create(session=session, role='system', content=system_prompt)

        api_key = os.environ.get("GROQ_API_KEY")
        if not api_key:
            return Response({'error': 'GROQ_API_KEY not configured'}, status=500)

        from groq import Groq
        client = Groq(api_key=api_key)

        try:
            chat_completion = client.chat.completions.create(
                messages=[{"role": "system", "content": system_prompt}],
                model=settings.GROQ_MODEL,
            )
            assistant_response = chat_completion.choices[0].message.content.strip()
            ChatMessage.objects.create(session=session, role='assistant', content=assistant_response)
        except Exception:
            logger.exception("Chat start completion failed")
            assistant_response = "I'm sorry, I'm having trouble connecting to my brain right now. Are you ready to get started?"
            ChatMessage.objects.create(session=session, role='assistant', content=assistant_response)

        return Response({
            'session_id': session.id,
            'message': assistant_response
        })


class ChatMessageView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, session_id):
        if not consume_daily_ai_request(request.user.id):
            return Response({'error': 'Daily AI request limit reached.'}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        user_message = request.data.get('message', '').strip()
        if not user_message:
            return Response({'error': 'Message cannot be empty'}, status=400)

        try:
            session = BeginnerChatSession.objects.get(id=session_id, user=request.user)
        except BeginnerChatSession.DoesNotExist:
            return Response({'error': 'Session not found'}, status=404)

        ChatMessage.objects.create(session=session, role='user', content=user_message)

        history = session.messages.all().order_by('created_at')
        messages = [{"role": msg.role, "content": msg.content} for msg in history]

        api_key = os.environ.get("GROQ_API_KEY")
        if not api_key:
            return Response({'error': 'GROQ_API_KEY not configured'}, status=500)

        from groq import Groq
        client = Groq(api_key=api_key)

        try:
            chat_completion = client.chat.completions.create(
                messages=messages,
                model=settings.GROQ_MODEL,
            )
            assistant_response = chat_completion.choices[0].message.content.strip()
            ChatMessage.objects.create(session=session, role='assistant', content=assistant_response)
        except Exception:
            logger.exception("Chat completion failed")
            assistant_response = "Sorry, I encountered an error while thinking."
            ChatMessage.objects.create(session=session, role='assistant', content=assistant_response)

        return Response({'message': assistant_response})



def _client_rate_key(request) -> str:
    if getattr(request, 'user', None) and request.user.is_authenticated:
        return f'u:{request.user.id}'
    forwarded = (request.META.get('HTTP_X_FORWARDED_FOR') or '').split(',')[0].strip()
    return f'ip:{forwarded or request.META.get("REMOTE_ADDR") or "anon"}'


class LiveRepositorySearchView(APIView):
    """GET /api/repositories/search?name=owner/repo[&refresh=true]

    Fetches fresh repository metadata, languages, commits, contributors, and
    recent activity directly from GitHub REST API with short-TTL Redis caching.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        raw_name = request.query_params.get('name') or request.query_params.get('repo') or ''
        refresh = parse_bool_flag(request.query_params.get('refresh'))
        commits_page = parse_bounded_int(request.query_params.get('commits_page'), 1, 1, 100)
        commits_per_page = parse_bounded_int(
            request.query_params.get('commits_per_page'), DEFAULT_COMMITS_PER_PAGE, 1, MAX_PER_PAGE
        )
        contributors_page = parse_bounded_int(request.query_params.get('contributors_page'), 1, 1, 100)
        contributors_per_page = parse_bounded_int(
            request.query_params.get('contributors_per_page'), DEFAULT_CONTRIBUTORS_PER_PAGE, 1, MAX_PER_PAGE
        )

        try:
            enforce_client_rate_limit(_client_rate_key(request), scope='repo_search')
            service = LiveGitHubRepositoryService()
            payload = service.fetch_repository(
                raw_name,
                refresh=refresh,
                commits_page=commits_page,
                commits_per_page=commits_per_page,
                contributors_page=contributors_page,
                contributors_per_page=contributors_per_page,
            )
            return Response(payload)
        except GitHubServiceError as exc:
            response = Response(exc.to_payload(), status=exc.status_code)
            if exc.extra.get('retry_after'):
                response['Retry-After'] = str(exc.extra['retry_after'])
            return response


class LiveRepositoryCommitsView(APIView):
    """GET /api/repositories/commits?name=owner/repo&page=2&per_page=10"""
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        raw_name = request.query_params.get('name') or ''
        page = parse_bounded_int(request.query_params.get('page'), 1, 1, 100)
        per_page = parse_bounded_int(request.query_params.get('per_page'), DEFAULT_COMMITS_PER_PAGE, 1, MAX_PER_PAGE)
        try:
            enforce_client_rate_limit(_client_rate_key(request), scope='repo_commits')
            service = LiveGitHubRepositoryService()
            return Response(service.fetch_commits(raw_name, page=page, per_page=per_page))
        except GitHubServiceError as exc:
            response = Response(exc.to_payload(), status=exc.status_code)
            if exc.extra.get('retry_after'):
                response['Retry-After'] = str(exc.extra['retry_after'])
            return response


class LiveRepositoryContributorsView(APIView):
    """GET /api/repositories/contributors?name=owner/repo&page=2&per_page=12"""
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        raw_name = request.query_params.get('name') or ''
        page = parse_bounded_int(request.query_params.get('page'), 1, 1, 100)
        per_page = parse_bounded_int(
            request.query_params.get('per_page'), DEFAULT_CONTRIBUTORS_PER_PAGE, 1, MAX_PER_PAGE
        )
        try:
            enforce_client_rate_limit(_client_rate_key(request), scope='repo_contributors')
            service = LiveGitHubRepositoryService()
            return Response(service.fetch_contributors(raw_name, page=page, per_page=per_page))
        except GitHubServiceError as exc:
            response = Response(exc.to_payload(), status=exc.status_code)
            if exc.extra.get('retry_after'):
                response['Retry-After'] = str(exc.extra['retry_after'])
            return response


class LiveRepositorySuggestView(APIView):
    """GET /api/repositories/suggest?q=react

    Lightweight autocomplete combining indexed catalog matches with cached
    GitHub Search suggestions.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        q = (request.query_params.get('q') or '').strip()
        if len(q) < 2:
            return Response({'results': []})

        results = []
        seen = set()

        # Instant local catalog matches first (zero external API cost).
        local_qs = (
            Repository.objects.filter(
                Q(full_name__icontains=q) | Q(name__icontains=q)
            )
            .only('id', 'full_name', 'description', 'language', 'stars')
            .order_by('-stars')[:5]
        )
        for repo in local_qs:
            key = repo.full_name.lower()
            if key in seen:
                continue
            seen.add(key)
            results.append({
                'full_name': repo.full_name,
                'description': (repo.description or '')[:140],
                'language': repo.language,
                'stargazers_count': int(repo.stars or 0),
                'avatar_url': '',
                'source': 'indexed',
            })

        # Fill with cached GitHub suggestions only when local matches are sparse or explicitly requested.
        include_github = parse_bool_flag(request.query_params.get('github', '1'))
        if include_github and len(results) < 6:
            try:
                enforce_client_rate_limit(_client_rate_key(request), scope='repo_suggest', limit=60)
                service = LiveGitHubRepositoryService()
                for item in service.suggest_repositories(q, limit=6):
                    key = item['full_name'].lower()
                    if key in seen:
                        continue
                    seen.add(key)
                    results.append(item)
                    if len(results) >= 8:
                        break
            except GitHubServiceError:
                pass

        return Response({'results': results})
