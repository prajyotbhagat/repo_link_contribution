from datetime import datetime, timezone, timedelta
from rest_framework import serializers
from .models import Repository, Issue, UserProfile


class ProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserProfile
        fields = ['skills', 'level', 'hours_per_week', 'interests_text']

    def validate_level(self, value):
        if not 1 <= value <= 5: raise serializers.ValidationError('Level must be between 1 and 5.')
        return value


class RecentIssueSerializer(serializers.ModelSerializer):
    days_ago = serializers.SerializerMethodField()
    difficulty_label = serializers.SerializerMethodField()

    class Meta:
        model = Issue
        fields = [
            'id', 'github_issue_number', 'title', 'issue_url',
            'state', 'labels', 'created_at', 'days_ago',
            'is_good_first_issue', 'difficulty', 'est_hours', 'comment_count',
            'difficulty_label',
        ]

    def get_days_ago(self, obj):
        if not obj.created_at:
            return None
        return (datetime.now(timezone.utc) - obj.created_at).days

    def get_difficulty_label(self, obj):
        return 'Beginner' if obj.difficulty <= 2 else 'Intermediate' if obj.difficulty <= 3 else 'Advanced'


class IssueSerializer(serializers.ModelSerializer):
    days_ago = serializers.SerializerMethodField()
    difficulty_label = serializers.SerializerMethodField()
    is_saved = serializers.SerializerMethodField()
    repository_name = serializers.CharField(source='repository.full_name', read_only=True)

    class Meta:
        model = Issue
        fields = [
            'id', 'github_issue_number', 'title', 'issue_url',
            'state', 'labels', 'created_at', 'days_ago',
            'is_good_first_issue', 'ai_summary', 'ai_learning_guide', 'guide_structured', 'difficulty_score', 'difficulty', 'est_hours', 'comment_count',
            'difficulty_label', 'is_saved',
            'repository_name',
        ]

    def get_days_ago(self, obj):
        if not obj.created_at:
            return None
        delta = datetime.now(timezone.utc) - obj.created_at
        return delta.days

    def get_difficulty_label(self, obj):
        return 'Beginner' if obj.difficulty <= 2 else 'Intermediate' if obj.difficulty <= 3 else 'Advanced'

    def get_is_saved(self, obj):
        request = self.context.get('request')
        return bool(request and request.user.is_authenticated and obj.saves.filter(user=request.user).exists())


class RepositoryListSerializer(serializers.ModelSerializer):
    """Lightweight serializer for list/discovery views (omits readme & embedding)."""
    recent_issues = serializers.SerializerMethodField()
    recent_issues_count = serializers.SerializerMethodField()
    is_starred = serializers.SerializerMethodField()

    class Meta:
        model = Repository
        exclude = ['readme', 'embedding']

    def get_recent_issues(self, obj):
        prefetched = getattr(obj, 'prefetched_recent_issues', None)
        if prefetched is not None:
            issues = prefetched[:10]
        else:
            cutoff = datetime.now(timezone.utc) - timedelta(days=5)
            issues = obj.issues.filter(created_at__gte=cutoff).order_by('-created_at')[:10]
        return RecentIssueSerializer(issues, many=True).data

    def get_recent_issues_count(self, obj):
        annotated = getattr(obj, 'annotated_recent_issues_count', None)
        if annotated is not None:
            return annotated
        prefetched = getattr(obj, 'prefetched_recent_issues', None)
        if prefetched is not None:
            return len(prefetched)
        cutoff = datetime.now(timezone.utc) - timedelta(days=5)
        return obj.issues.filter(created_at__gte=cutoff).count()

    def get_is_starred(self, obj):
        annotated = getattr(obj, 'annotated_is_starred', None)
        if annotated is not None:
            return bool(annotated)
        request = self.context.get('request')
        if not request or not request.user.is_authenticated:
            return False
        return obj.watches.filter(user=request.user).exists()


class RepositorySerializer(serializers.ModelSerializer):
    recent_issues = serializers.SerializerMethodField()
    recent_issues_count = serializers.SerializerMethodField()
    is_starred = serializers.SerializerMethodField()

    class Meta:
        model = Repository
        exclude = ['embedding']

    def get_recent_issues(self, obj):
        """Return issues created in the last 5 days."""
        cutoff = datetime.now(timezone.utc) - timedelta(days=5)
        issues = obj.issues.filter(created_at__gte=cutoff).order_by('-created_at')[:10]
        return IssueSerializer(issues, many=True).data

    def get_recent_issues_count(self, obj):
        cutoff = datetime.now(timezone.utc) - timedelta(days=5)
        return obj.issues.filter(created_at__gte=cutoff).count()

    def get_is_starred(self, obj):
        request = self.context.get('request')
        if not request or not request.user.is_authenticated:
            return False
        return obj.watches.filter(user=request.user).exists()
