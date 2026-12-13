from django.contrib import admin

from .models import (
    AuditLog, Contribution, ContributionScore, DeveloperBadge, DeveloperReputation,
    GitHubIdentity, GitHubInstallation, LeaderboardSnapshot, ReputationNotification,
    WebhookEvent,
)
from .services.scoring import reverse_contribution_score


@admin.register(Contribution)
class ContributionAdmin(admin.ModelAdmin):
    list_display = ('title', 'identity', 'repository_full_name', 'contribution_type', 'verification_status', 'suspicious_flag', 'occurred_at')
    list_filter = ('verification_status', 'contribution_type', 'suspicious_flag')
    search_fields = ('title', 'repository_full_name', 'identity__username', 'external_key')
    readonly_fields = ('id', 'external_key', 'metadata', 'created_at', 'updated_at')
    actions = ('reverse_selected_scores',)

    @admin.action(description='Reverse selected verified contribution scores')
    def reverse_selected_scores(self, request, queryset):
        count = 0
        for contribution in queryset.filter(verification_status='verified'):
            if reverse_contribution_score(contribution, reason='Administrative review reversal', actor=request.user):
                count += 1
        self.message_user(request, f'Reversed {count} contribution ledger entries.')


@admin.register(GitHubIdentity)
class GitHubIdentityAdmin(admin.ModelAdmin):
    list_display = ('username', 'github_user_id', 'user', 'is_verified', 'is_bot', 'sync_status')
    search_fields = ('username', 'github_user_id')
    readonly_fields = ('oauth_access_token_encrypted',)


@admin.register(WebhookEvent)
class WebhookEventAdmin(admin.ModelAdmin):
    list_display = ('delivery_id', 'event_type', 'action', 'status', 'retry_count', 'received_at')
    list_filter = ('event_type', 'status')
    search_fields = ('delivery_id', 'repository_full_name')
    readonly_fields = ('payload', 'signature_valid', 'received_at', 'processed_at')


for model in (GitHubInstallation, ContributionScore, DeveloperReputation, DeveloperBadge, LeaderboardSnapshot, ReputationNotification, AuditLog):
    admin.site.register(model)
