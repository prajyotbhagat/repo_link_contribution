from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    AuthStatusView, LoginView, LogoutView, RegisterView, RepositoryViewSet, 
    ChatStartView, ChatMessageView, ProfileView, IssueMatchesView, ContributionsView,
    GuideFeedbackView, MaintainerClaimView, MaintainerDashboardView, MaintainerStatsView,
    MaintainerGuideView, SavedIssuesView, IssueFeedbackKindView, StructuredGuideView,
    LiveRepositorySearchView, LiveRepositoryCommitsView, LiveRepositoryContributorsView,
    LiveRepositorySuggestView,
)

router = DefaultRouter()
router.register(r'repos', RepositoryViewSet, basename='repository')

urlpatterns = [

    path('auth/me/', AuthStatusView.as_view(), name='auth-me'),
    path('auth/register/', RegisterView.as_view(), name='auth-register'),
    path('auth/login/', LoginView.as_view(), name='auth-login'),
    path('auth/logout/', LogoutView.as_view(), name='auth-logout'),
    path('chat/start/', ChatStartView.as_view(), name='chat-start'),
    path('chat/<uuid:session_id>/message/', ChatMessageView.as_view(), name='chat-message'),
    path('profile/', ProfileView.as_view(), name='profile'),
    path('matches/issues/', IssueMatchesView.as_view(), name='issue-matches'),
    path('matches/', IssueMatchesView.as_view(), name='matches'),
    path('saved-issues/', SavedIssuesView.as_view(), name='saved-issues'),
    path('saved-issues/<int:saved_id>/', SavedIssuesView.as_view(), name='saved-issue-detail'),
    path('issues/<int:issue_id>/feedback-kind/', IssueFeedbackKindView.as_view(), name='issue-feedback-kind'),
    path('issues/<int:issue_id>/structured-guide/', StructuredGuideView.as_view(), name='structured-guide'),
    path('contributions/', ContributionsView.as_view(), name='contributions'),
    path('contributions/<int:contribution_id>/', ContributionsView.as_view(), name='contribution-detail'),
    path('issues/<int:issue_id>/feedback/', GuideFeedbackView.as_view(), name='guide-feedback'),
    path('maintainer/claim/', MaintainerClaimView.as_view(), name='maintainer-claim'),
    path('maintainer/repositories/', MaintainerDashboardView.as_view(), name='maintainer-repositories'),
    path('maintainer/repositories/<int:repo_id>/stats/', MaintainerStatsView.as_view(), name='maintainer-stats'),
    path('maintainer/issues/<int:issue_id>/guide/', MaintainerGuideView.as_view(), name='maintainer-guide'),
    path('repositories/search', LiveRepositorySearchView.as_view(), name='live-repo-search-noslash'),
    path('repositories/search/', LiveRepositorySearchView.as_view(), name='live-repo-search'),
    path('repositories/commits', LiveRepositoryCommitsView.as_view(), name='live-repo-commits-noslash'),
    path('repositories/commits/', LiveRepositoryCommitsView.as_view(), name='live-repo-commits'),
    path('repositories/contributors', LiveRepositoryContributorsView.as_view(), name='live-repo-contributors-noslash'),
    path('repositories/contributors/', LiveRepositoryContributorsView.as_view(), name='live-repo-contributors'),
    path('repositories/suggest', LiveRepositorySuggestView.as_view(), name='live-repo-suggest-noslash'),
    path('repositories/suggest/', LiveRepositorySuggestView.as_view(), name='live-repo-suggest'),
    path('', include(router.urls)),
]
