import uuid
from django.conf import settings
from django.db import models
from django.utils import timezone


class CompanionProfile(models.Model):
    """Persistent state, preferences, memory, and progression for Radar per user."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='companion_profile',
    )
    xp = models.PositiveIntegerField(default=0)
    level = models.PositiveSmallIntegerField(default=1)
    happiness = models.PositiveSmallIntegerField(default=85)
    energy = models.PositiveSmallIntegerField(default=90)
    current_mood = models.CharField(max_length=32, default='happy')

    personalization_enabled = models.BooleanField(default=True)
    preferred_languages = models.JSONField(default=list, blank=True)
    interests = models.JSONField(default=list, blank=True)
    widget_preferences = models.JSONField(default=dict, blank=True)
    milestones = models.JSONField(default=dict, blank=True)
    achievements = models.JSONField(default=list, blank=True)

    streak_days = models.PositiveIntegerField(default=0)
    last_active_date = models.DateField(null=True, blank=True)
    last_interaction_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Radar({self.user_id}) Lv.{self.level} ({self.xp} XP)"


class CompanionMessage(models.Model):
    """Conversation history between a user and Radar."""

    ROLE_CHOICES = (
        ('user', 'User'),
        ('assistant', 'Assistant'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    profile = models.ForeignKey(
        CompanionProfile,
        on_delete=models.CASCADE,
        related_name='messages',
    )
    role = models.CharField(max_length=16, choices=ROLE_CHOICES)
    content = models.TextField()
    mood = models.CharField(max_length=32, blank=True)
    expression = models.CharField(max_length=32, blank=True)
    suggestions = models.JSONField(default=list, blank=True)
    actions = models.JSONField(default=list, blank=True)
    context_snapshot = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['created_at']
        indexes = [
            models.Index(fields=['profile', 'created_at']),
        ]

    def __str__(self):
        return f"{self.role}: {self.content[:40]}"


class CompanionActivityEvent(models.Model):
    """Deduplicated user activity log for pet XP, moods, and achievements."""

    profile = models.ForeignKey(
        CompanionProfile,
        on_delete=models.CASCADE,
        related_name='activity_events',
    )
    event_type = models.CharField(max_length=48, db_index=True)
    dedup_key = models.CharField(max_length=160, blank=True, db_index=True)
    xp_delta = models.IntegerField(default=0)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['profile', 'event_type', 'created_at']),
            models.Index(fields=['profile', 'dedup_key']),
        ]

    def __str__(self):
        return f"{self.profile_id}:{self.event_type} (+{self.xp_delta} XP)"
