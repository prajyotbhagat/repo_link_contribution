from django.urls import path

from . import views

urlpatterns = [
    path('github/connect/', views.GitHubConnectView.as_view(), name='github-connect'),
    path('github/callback/', views.GitHubOAuthCallbackView.as_view(), name='github-callback'),
    path('github/profile/', views.GitHubProfileView.as_view(), name='github-profile'),
    path('github/app/', views.GitHubAppView.as_view(), name='github-app'),
    path('github/sync/', views.GitHubSyncView.as_view(), name='github-sync'),
    path('github/sync/status/', views.GitHubSyncStatusView.as_view(), name='github-sync-status'),
    path('github/sync/retry/', views.GitHubSyncRetryView.as_view(), name='github-sync-retry'),
    path('github/webhook/', views.GitHubWebhookView.as_view(), name='github-webhook'),
    path('sync/snapshot/', views.SyncSnapshotView.as_view(), name='sync-snapshot'),
    path('learning/milestones/', views.LearningMilestonesView.as_view(), name='learning-milestones'),
    path('learning/milestones/<slug:slug>/complete/', views.LearningMilestoneCompleteView.as_view(), name='learning-milestone-complete'),
    path('learning/guides/<int:issue_id>/progress/', views.GuideProgressView.as_view(), name='guide-progress'),
    path('reputation/score-breakdown/', views.ScoreBreakdownView.as_view(), name='reputation-score-breakdown'),
    path('developers/me/reputation/', views.MyReputationView.as_view(), name='my-reputation'),
    path('developers/me/notifications/', views.NotificationsView.as_view(), name='reputation-notifications'),
    path('developers/me/notifications/mark-read/', views.NotificationsMarkReadView.as_view(), name='reputation-notifications-mark-read'),
    path('developers/<str:username>/', views.DeveloperProfileView.as_view(), name='developer-profile'),
    path('developers/<str:username>/contributions/', views.DeveloperContributionsView.as_view(), name='developer-contributions'),
    path('developers/<str:username>/badges/', views.DeveloperBadgesView.as_view(), name='developer-badges'),
    path('developers/<str:username>/activity/', views.DeveloperActivityView.as_view(), name='developer-activity'),
    path('leaderboard/filters/', views.LeaderboardFiltersView.as_view(), name='leaderboard-filters'),
    path('leaderboard/global/', views.LeaderboardView.as_view(), {'scope': 'global'}, name='leaderboard-global'),
    path('leaderboard/monthly/', views.LeaderboardView.as_view(), {'scope': 'monthly'}, name='leaderboard-monthly'),
    path('leaderboard/90-days/', views.LeaderboardView.as_view(), {'scope': '90d'}, name='leaderboard-90d'),
    path('leaderboard/languages/<str:language>/', views.LeaderboardView.as_view(), {'scope': 'global'}, name='leaderboard-language'),
    path('leaderboard/topics/<str:topic>/', views.LeaderboardView.as_view(), {'scope': 'global'}, name='leaderboard-topic'),
    path('reputation/admin/contributions/<uuid:contribution_id>/review/', views.AdminContributionReviewView.as_view(), name='admin-contribution-review'),
]
