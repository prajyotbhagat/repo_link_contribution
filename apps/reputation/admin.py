from django.contrib import admin

from .models import (
    AuditLog, Contribution, ContributionScore, DeveloperBadge, DeveloperReputation,
    GitHubIdentity, GitHubInstallation, GitHubSyncState, GuideStepProgress,
    LeaderboardSnapshot, LearningMilestone, OutboxEvent, ReputationNotification,
    UserLearningProgress, WebhookEvent,
)
from .services.scoring import award_contribution_score, reverse_contribution_score


@admin.register(Contribution)
class ContributionAdmin(admin.ModelAdmin):
    list_display = ('title', 'identity', 'repository_full_name', 'contribution_type', 'verification_status', 'suspicious_flag', 'occurred_at')
    list_filter = ('verification_status', 'contribution_type', 'suspicious_flag')
    search_fields = ('title', 'repository_full_name', 'identity__username', 'external_key')
    readonly_fields = ('id', 'external_key', 'metadata', 'created_at', 'updated_at')
    actions = ('reverse_selected_scores', 'approve_under_review_contributions')

    @admin.action(description='Reverse selected verified contribution scores')
    def reverse_selected_scores(self, request, queryset):
        count = 0
        for contribution in queryset.filter(verification_status='verified'):
            if reverse_contribution_score(contribution, reason='Administrative review reversal', actor=request.user):
                count += 1
        self.message_user(request, f'Reversed {count} contribution ledger entries.')

    @admin.action(description='Approve selected under-review contributions and award XP')
    def approve_under_review_contributions(self, request, queryset):
        from django.utils import timezone
        count = 0
        for contribution in queryset.filter(verification_status__in=('under_review', 'pending')):
            contribution.verification_status = 'verified'
            contribution.suspicious_flag = False
            contribution.verified_at = timezone.now()
            contribution.save(update_fields=['verification_status', 'suspicious_flag', 'verified_at', 'updated_at'])
            AuditLog.objects.create(
                actor=request.user,
                action='admin_approve_contribution',
                target_type='Contribution',
                target_id=str(contribution.id),
                details={'external_key': contribution.external_key},
            )
            if award_contribution_score(contribution):
                count += 1
        self.message_user(request, f'Approved and scored {count} contributions.')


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


@admin.register(ContributionScore)
class ContributionScoreAdmin(admin.ModelAdmin):
    list_display = ('identity', 'contribution_type', 'transaction_type', 'base_points', 'impact_multiplier', 'final_points', 'scoring_rule_version', 'created_at')
    list_filter = ('transaction_type', 'contribution_type', 'scoring_rule_version', 'verification_status')
    search_fields = ('identity__username', 'idempotency_key', 'reason')
    readonly_fields = (
        'id', 'identity', 'contribution', 'repository', 'contribution_type',
        'transaction_type', 'idempotency_key', 'base_points', 'impact_multiplier',
        'final_points', 'scoring_rule_version', 'verification_status',
        'calculation_details', 'reason', 'performed_by', 'created_at',
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


for model in (
    GitHubInstallation, GitHubSyncState, DeveloperReputation, DeveloperBadge,
    LeaderboardSnapshot, ReputationNotification, AuditLog, LearningMilestone,
    UserLearningProgress, GuideStepProgress, OutboxEvent,
):
    admin.site.register(model)
