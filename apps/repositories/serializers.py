from rest_framework import serializers
from .models import Repository, Issue, UserProfile


class ProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserProfile
        fields = ['skills', 'level', 'hours_per_week', 'interests_text']

    def validate_level(self, value):
        if not 1 <= value <= 5: raise serializers.ValidationError('Level must be between 1 and 5.')
        return value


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
        from datetime import datetime, timezone
        delta = datetime.now(timezone.utc) - obj.created_at
        return delta.days

    def get_difficulty_label(self, obj):
        return 'Beginner' if obj.difficulty <= 2 else 'Intermediate' if obj.difficulty <= 3 else 'Advanced'

    def get_is_saved(self, obj):
        request = self.context.get('request')
        return bool(request and request.user.is_authenticated and obj.saves.filter(user=request.user).exists())


class RepositorySerializer(serializers.ModelSerializer):
    recent_issues = serializers.SerializerMethodField()
    recent_issues_count = serializers.SerializerMethodField()
    is_starred = serializers.SerializerMethodField()

    class Meta:
        model = Repository
        fields = '__all__'

    def get_recent_issues(self, obj):
        """Return issues created in the last 5 days."""
        from datetime import datetime, timezone, timedelta
        cutoff = datetime.now(timezone.utc) - timedelta(days=5)
        issues = obj.issues.filter(created_at__gte=cutoff).order_by('-created_at')[:10]
        return IssueSerializer(issues, many=True).data

    def get_recent_issues_count(self, obj):
        from datetime import datetime, timezone, timedelta
        cutoff = datetime.now(timezone.utc) - timedelta(days=5)
        return obj.issues.filter(created_at__gte=cutoff).count()

    def get_is_starred(self, obj):
        request = self.context.get('request')
        if not request or not request.user.is_authenticated:
            return False
        return obj.watches.filter(user=request.user).exists()
