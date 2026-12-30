from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
import uuid


class GitHubIdentity(models.Model):
    """Developer identity anchored by immutable GitHub numeric user ID."""

    ACCOUNT_TYPES = [
        ('User', 'User'),
        ('Bot', 'Bot'),
        ('Organization', 'Organization'),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='github_identity',
    )
    github_user_id = models.BigIntegerField(unique=True, db_index=True)
    username = models.CharField(max_length=255, db_index=True)
    display_name = models.CharField(max_length=255, blank=True)
    avatar_url = models.URLField(blank=True)
    profile_url = models.URLField(blank=True)
    bio = models.TextField(blank=True)
    company = models.CharField(max_length=255, blank=True)
    location = models.CharField(max_length=255, blank=True)
    blog = models.URLField(blank=True)
    public_repos = models.PositiveIntegerField(default=0)
    followers = models.PositiveIntegerField(default=0)
    account_type = models.CharField(max_length=32, choices=ACCOUNT_TYPES, default='User')
    is_bot = models.BooleanField(default=False, db_index=True)

    # Encrypted OAuth token — never serialized to API responses
    oauth_access_token_encrypted = models.TextField(blank=True)
    oauth_scopes = models.CharField(max_length=255, blank=True)
    connected_at = models.DateTimeField(null=True, blank=True)
    last_synced_at = models.DateTimeField(null=True, blank=True)
    sync_etag = models.CharField(max_length=255, blank=True)
    sync_status = models.CharField(max_length=32, default='idle')
    is_verified = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['username']
        indexes = [
            models.Index(fields=['username', 'is_bot']),
        ]

    def clean(self):
        if self.github_user_id is None or self.github_user_id <= 0:
            raise ValidationError('github_user_id must be a positive GitHub numeric ID.')

    def __str__(self):
        return f"{self.username} (#{self.github_user_id})"


class GitHubInstallation(models.Model):
    """GitHub App installation record with subscribed repositories."""

    installation_id = models.BigIntegerField(unique=True, db_index=True)
    account_id = models.BigIntegerField(db_index=True)
    account_login = models.CharField(max_length=255, db_index=True)
    account_type = models.CharField(max_length=32, default='User')
    target_type = models.CharField(max_length=32, default='User')
    repository_selection = models.CharField(max_length=32, default='selected')
    permissions = models.JSONField(default=dict, blank=True)
    events = models.JSONField(default=list, blank=True)
    installed_repositories = models.ManyToManyField(
        'repositories.Repository',
        blank=True,
        related_name='github_installations',
    )
    suspended_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']

    def __str__(self):
        return f"Installation {self.installation_id} ({self.account_login})"


class WebhookEvent(models.Model):
    """Idempotent GitHub webhook delivery log."""

    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('processing', 'Processing'),
        ('processed', 'Processed'),
        ('ignored', 'Ignored'),
        ('failed', 'Failed'),
    ]

    delivery_id = models.CharField(max_length=128, unique=True, db_index=True)
    event_type = models.CharField(max_length=64, db_index=True)
    action = models.CharField(max_length=64, blank=True, db_index=True)
    signature_valid = models.BooleanField(default=False)
    installation = models.ForeignKey(
        GitHubInstallation,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='webhook_events',
    )
    repository_full_name = models.CharField(max_length=255, blank=True, db_index=True)
    payload = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='pending', db_index=True)
    error_message = models.TextField(blank=True)
    retry_count = models.PositiveIntegerField(default=0)
    received_at = models.DateTimeField(auto_now_add=True, db_index=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-received_at']
        indexes = [
            models.Index(fields=['event_type', 'status']),
            models.Index(fields=['repository_full_name', 'received_at']),
        ]

    def __str__(self):
        return f"{self.event_type}:{self.action or '-'} ({self.delivery_id})"


class Contribution(models.Model):
    """Verified or pending open-source contribution tracked for reputation."""

    CONTRIBUTION_TYPES = [
        ('merged_pr', 'Merged Pull Request'),
        ('accepted_issue_resolution', 'Accepted Issue Resolution'),
        ('approved_review', 'Approved Code Review'),
        ('substantial_review_feedback', 'Substantial Review Feedback'),
        ('merged_docs_pr', 'Merged Documentation PR'),
        ('meaningful_bug_report', 'Meaningful Bug Report'),
        ('significant_feature_pr', 'Significant Feature Contribution'),
        ('verified_release_contribution', 'Verified Release Contribution'),
        ('repo_created', 'Repository Created'),
        ('discussion', 'Discussion Started'),
        ('discussion_comment', 'Discussion Comment'),
        ('pr_opened', 'Opened Pull Request'),
        ('commit', 'Commit'),
    ]

    VERIFICATION_STATES = [
        ('pending', 'Pending'),
        ('verified', 'Verified'),
        ('rejected', 'Rejected'),
        ('under_review', 'Under Review'),
        ('reversed', 'Reversed'),
    ]

    SOURCE_TYPES = [
        ('webhook', 'GitHub Webhook'),
        ('oauth_sync', 'GitHub OAuth Sync'),
        ('graphql_sync', 'GitHub GraphQL Sync'),
        ('manual_admin', 'Admin Verification'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    identity = models.ForeignKey(
        GitHubIdentity,
        on_delete=models.CASCADE,
        related_name='reputation_contributions',
    )
    repository = models.ForeignKey(
        'repositories.Repository',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='reputation_contributions',
    )
    webhook_event = models.ForeignKey(
        WebhookEvent,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='contributions',
    )
    repository_full_name = models.CharField(max_length=255, db_index=True)
    repository_language = models.CharField(max_length=100, blank=True, db_index=True)
    repository_topics = models.JSONField(default=list, blank=True)

    external_key = models.CharField(max_length=255, unique=True, db_index=True)
    contribution_type = models.CharField(max_length=40, choices=CONTRIBUTION_TYPES, db_index=True)
    verification_status = models.CharField(
        max_length=24,
        choices=VERIFICATION_STATES,
        default='pending',
        db_index=True,
    )
    source = models.CharField(max_length=24, choices=SOURCE_TYPES, default='webhook')

    title = models.CharField(max_length=500)
    description = models.TextField(blank=True)
    github_url = models.URLField(blank=True)
    github_number = models.IntegerField(null=True, blank=True)
    commit_sha = models.CharField(max_length=64, blank=True, db_index=True)
    pr_state = models.CharField(max_length=32, blank=True)
    is_merged = models.BooleanField(default=False)
    is_documentation = models.BooleanField(default=False)
    is_reverted = models.BooleanField(default=False)
    suspicious_flag = models.BooleanField(default=False, db_index=True)
    suspicious_reason = models.TextField(blank=True)

    complexity_score = models.FloatField(default=0.5)
    repository_significance = models.FloatField(default=0.5)
    metadata = models.JSONField(default=dict, blank=True)

    occurred_at = models.DateTimeField(default=timezone.now, db_index=True)
    verified_at = models.DateTimeField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-occurred_at']
        indexes = [
            models.Index(fields=['identity', 'verification_status', 'occurred_at']),
            models.Index(fields=['repository_language', 'verification_status']),
            models.Index(fields=['contribution_type', 'verification_status']),
        ]

    def clean(self):
        if not 0.0 <= self.complexity_score <= 2.0:
            raise ValidationError('complexity_score must be between 0.0 and 2.0.')
        if not 0.0 <= self.repository_significance <= 2.0:
            raise ValidationError('repository_significance must be between 0.0 and 2.0.')

    def __str__(self):
        return f"{self.identity.username} - {self.contribution_type} ({self.verification_status})"


class ContributionScore(models.Model):
    """Immutable-style reputation ledger entry. Source of truth for all XP."""

    TX_TYPES = [
        ('award', 'Award'),
        ('reversal', 'Reversal'),
        ('adjustment', 'Administrative Adjustment'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    identity = models.ForeignKey(
        GitHubIdentity,
        on_delete=models.CASCADE,
        related_name='score_transactions',
    )
    contribution = models.ForeignKey(
        Contribution,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name='score_transactions',
    )
    repository = models.ForeignKey(
        'repositories.Repository',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='score_transactions',
    )
    contribution_type = models.CharField(max_length=40, db_index=True)
    transaction_type = models.CharField(max_length=24, choices=TX_TYPES, default='award', db_index=True)
    idempotency_key = models.CharField(max_length=255, unique=True, db_index=True)

    base_points = models.IntegerField()
    impact_multiplier = models.FloatField()
    final_points = models.IntegerField()
    scoring_rule_version = models.CharField(max_length=32, default='v1.0')
    verification_status = models.CharField(max_length=24, default='verified')
    calculation_details = models.JSONField(default=dict, blank=True)
    reason = models.TextField(blank=True)

    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='admin_score_adjustments',
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['identity', 'created_at']),
            models.Index(fields=['transaction_type', 'created_at']),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError('ContributionScore ledger entries are immutable and cannot be modified.')
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.identity.username}: {self.final_points:+d} XP ({self.transaction_type})"


class DeveloperReputation(models.Model):
    """Materialized aggregate reputation metrics rebuilt from ContributionScore ledger."""

    identity = models.OneToOneField(
        GitHubIdentity,
        on_delete=models.CASCADE,
        related_name='reputation',
    )
    total_xp = models.IntegerField(default=0, db_index=True)
    monthly_xp = models.IntegerField(default=0, db_index=True)
    rolling_90d_xp = models.IntegerField(default=0, db_index=True)
    level = models.PositiveSmallIntegerField(default=1, db_index=True)
    level_title = models.CharField(max_length=32, default='Explorer')

    verified_contributions_count = models.PositiveIntegerField(default=0, db_index=True)
    merged_prs_count = models.PositiveIntegerField(default=0)
    reviews_count = models.PositiveIntegerField(default=0)
    issues_count = models.PositiveIntegerField(default=0)
    docs_prs_count = models.PositiveIntegerField(default=0)
    distinct_repositories_count = models.PositiveIntegerField(default=0, db_index=True)

    language_xp = models.JSONField(default=dict, blank=True)
    topic_xp = models.JSONField(default=dict, blank=True)
    last_verified_contribution_at = models.DateTimeField(null=True, blank=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = [
            '-total_xp',
            '-verified_contributions_count',
            '-distinct_repositories_count',
            '-last_verified_contribution_at',
        ]
        indexes = [
            models.Index(fields=['-total_xp', '-verified_contributions_count']),
            models.Index(fields=['-monthly_xp', '-verified_contributions_count']),
            models.Index(fields=['-rolling_90d_xp', '-verified_contributions_count']),
        ]

    def __str__(self):
        return f"{self.identity.username}: {self.total_xp} XP (Lv.{self.level} {self.level_title})"


class DeveloperBadge(models.Model):
    """Achievement badges earned automatically by developers."""

    identity = models.ForeignKey(
        GitHubIdentity,
        on_delete=models.CASCADE,
        related_name='badges',
    )
    slug = models.CharField(max_length=64, db_index=True)
    name = models.CharField(max_length=128)
    description = models.TextField()
    tier = models.CharField(max_length=24, default='bronze')
    criteria_snapshot = models.JSONField(default=dict, blank=True)
    awarded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('identity', 'slug')
        ordering = ['-awarded_at']

    def __str__(self):
        return f"{self.identity.username} - {self.name}"


class LeaderboardSnapshot(models.Model):
    """Historical leaderboard rank snapshots for rank movement tracking."""

    scope = models.CharField(max_length=80, db_index=True)
    period_key = models.CharField(max_length=32, db_index=True)
    identity = models.ForeignKey(
        GitHubIdentity,
        on_delete=models.CASCADE,
        related_name='leaderboard_snapshots',
    )
    rank = models.PositiveIntegerField()
    score = models.IntegerField()
    verified_contributions_count = models.PositiveIntegerField(default=0)
    captured_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        unique_together = ('scope', 'period_key', 'identity')
        ordering = ['rank']
        indexes = [
            models.Index(fields=['scope', 'period_key', 'rank']),
        ]

    def __str__(self):
        return f"{self.scope} [{self.period_key}] #{self.rank} {self.identity.username}"


class ReputationNotification(models.Model):
    """In-app notifications for verified contributions, XP, levels, badges, and rank changes."""

    KINDS = [
        ('contribution_verified', 'Contribution Verified'),
        ('commit_registered', 'Commit Registered'),
        ('points_awarded', 'Points Awarded'),
        ('level_up', 'Level Up'),
        ('badge_earned', 'Badge Earned'),
        ('milestone_completed', 'Learning Milestone Completed'),
        ('rank_change', 'Rank Change'),
        ('score_reversed', 'Score Reversed'),
        ('sync_completed', 'GitHub Sync Completed'),
        ('sync_failed', 'GitHub Sync Failed'),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name='reputation_notifications',
    )
    identity = models.ForeignKey(
        GitHubIdentity,
        on_delete=models.CASCADE,
        related_name='notifications',
    )
    kind = models.CharField(max_length=32, choices=KINDS, db_index=True)
    idempotency_key = models.CharField(max_length=255, unique=True, null=True, blank=True, db_index=True)
    title = models.CharField(max_length=255)
    message = models.TextField()
    metadata = models.JSONField(default=dict, blank=True)
    is_read = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['identity', 'is_read', 'created_at']),
        ]

    def __str__(self):
        return f"{self.identity.username}: {self.title}"


class AuditLog(models.Model):
    """Administrative & anti-abuse audit log."""

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='reputation_audit_logs',
    )
    action = models.CharField(max_length=64, db_index=True)
    target_type = models.CharField(max_length=64)
    target_id = models.CharField(max_length=128)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.action} on {self.target_type}:{self.target_id}"


class GitHubSyncState(models.Model):
    """Incremental synchronization, rate-limit, retry, and live-version state per GitHub identity."""

    STATUS_CHOICES = [
        ('idle', 'Idle'),
        ('queued', 'Queued'),
        ('syncing', 'Syncing'),
        ('ok', 'Synchronized'),
        ('error', 'Failed'),
        ('rate_limited', 'Rate Limited'),
        ('no_token', 'Token Missing'),
    ]

    identity = models.OneToOneField(
        GitHubIdentity,
        on_delete=models.CASCADE,
        related_name='sync_state',
    )
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default='idle', db_index=True)
    initial_backfill_completed = models.BooleanField(default=False)
    last_started_at = models.DateTimeField(null=True, blank=True)
    last_synced_at = models.DateTimeField(null=True, blank=True, db_index=True)
    last_success_at = models.DateTimeField(null=True, blank=True)
    next_retry_at = models.DateTimeField(null=True, blank=True, db_index=True)
    incremental_cursor = models.CharField(max_length=128, blank=True)
    etag = models.CharField(max_length=255, blank=True)
    consecutive_failures = models.PositiveIntegerField(default=0)
    last_error = models.TextField(blank=True)
    last_summary = models.JSONField(default=dict, blank=True)
    rate_limit_remaining = models.IntegerField(null=True, blank=True)
    rate_limit_reset_at = models.DateTimeField(null=True, blank=True)
    state_version = models.BigIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=['status', 'next_retry_at']),
        ]

    def bump_version(self, save: bool = True) -> int:
        self.state_version = (self.state_version or 0) + 1
        if save:
            self.save(update_fields=['state_version', 'updated_at'])
        return self.state_version

    def __str__(self):
        return f"SyncState({self.identity.username}: {self.status} v{self.state_version})"


class LearningMilestone(models.Model):
    """Ordered learning journey milestone evaluated automatically from verified GitHub activity when verifiable."""

    CATEGORY_CHOICES = [
        ('github_activity', 'GitHub Activity'),
        ('education', 'Conceptual / Educational'),
    ]

    VERIFICATION_MODE_CHOICES = [
        ('automatic', 'Automatic (GitHub Verified)'),
        ('manual', 'Manual (Self-Report)'),
    ]

    slug = models.CharField(max_length=64, unique=True, db_index=True)
    title = models.CharField(max_length=180)
    description = models.TextField()
    guide_tip = models.TextField(blank=True)
    category = models.CharField(max_length=32, choices=CATEGORY_CHOICES, default='github_activity')
    verification_mode = models.CharField(max_length=24, choices=VERIFICATION_MODE_CHOICES, default='automatic', db_index=True)
    condition_type = models.CharField(max_length=64, db_index=True)
    condition_config = models.JSONField(default=dict, blank=True)
    order = models.PositiveIntegerField(default=0, db_index=True)
    prerequisite = models.ForeignKey(
        'self',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='unlocks',
    )
    xp_reward = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['order', 'id']

    def __str__(self):
        return f"{self.order}. {self.title} ({self.verification_mode})"


class UserLearningProgress(models.Model):
    """Per-user completion record and GitHub evidence link for each LearningMilestone."""

    STATUS_CHOICES = [
        ('locked', 'Locked'),
        ('pending', 'Pending'),
        ('completed', 'Completed'),
    ]

    COMPLETED_VIA_CHOICES = [
        ('', 'Not completed'),
        ('auto_github', 'Verified GitHub Activity'),
        ('manual', 'Manual Completion'),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='learning_progress',
    )
    milestone = models.ForeignKey(
        LearningMilestone,
        on_delete=models.CASCADE,
        related_name='user_progress',
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='locked', db_index=True)
    completed_via = models.CharField(max_length=24, choices=COMPLETED_VIA_CHOICES, blank=True, default='')
    evidence_contribution = models.ForeignKey(
        Contribution,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='milestone_completions',
    )
    evidence_url = models.URLField(blank=True)
    evidence_title = models.CharField(max_length=300, blank=True)
    evidence_repo = models.CharField(max_length=255, blank=True)
    evidence_metadata = models.JSONField(default=dict, blank=True)
    unlocked_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('user', 'milestone')
        ordering = ['milestone__order', 'id']
        indexes = [
            models.Index(fields=['user', 'status']),
        ]

    def __str__(self):
        return f"{self.user_id}:{self.milestone.slug} ({self.status})"


class GuideStepProgress(models.Model):
    """Persistent hybrid progress for issue-specific Learn with Guide steps."""

    VERIFICATION_MODE_CHOICES = [
        ('automatic', 'Automatic (GitHub Verified)'),
        ('manual', 'Manual (Self-Report)'),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='guide_step_progress',
    )
    issue = models.ForeignKey(
        'repositories.Issue',
        on_delete=models.CASCADE,
        related_name='guide_step_progress',
    )
    step_index = models.PositiveIntegerField()
    step_title = models.CharField(max_length=255, blank=True)
    verification_mode = models.CharField(max_length=24, choices=VERIFICATION_MODE_CHOICES, default='manual')
    is_completed = models.BooleanField(default=False, db_index=True)
    completed_via = models.CharField(max_length=24, blank=True, default='')
    evidence_contribution = models.ForeignKey(
        Contribution,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='guide_step_completions',
    )
    evidence_url = models.URLField(blank=True)
    evidence_summary = models.CharField(max_length=300, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('user', 'issue', 'step_index')
        ordering = ['issue_id', 'step_index']
        indexes = [
            models.Index(fields=['user', 'issue']),
        ]

    def __str__(self):
        return f"Guide({self.user_id}, issue={self.issue_id}, step={self.step_index}, done={self.is_completed})"


class OutboxEvent(models.Model):
    """Transactional outbox ensuring consistent downstream delivery of contribution events."""

    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('published', 'Published'),
        ('failed', 'Failed'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event_type = models.CharField(max_length=64, db_index=True)
    dedup_key = models.CharField(max_length=255, unique=True, null=True, blank=True, db_index=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name='outbox_events',
    )
    identity = models.ForeignKey(
        GitHubIdentity,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name='outbox_events',
    )
    payload = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='pending', db_index=True)
    attempts = models.PositiveIntegerField(default=0)
    last_error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['created_at']
        indexes = [
            models.Index(fields=['status', 'created_at']),
        ]

    def __str__(self):
        return f"Outbox({self.event_type}, {self.status})"
