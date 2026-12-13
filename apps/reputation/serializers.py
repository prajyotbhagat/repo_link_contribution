from rest_framework import serializers

from .models import Contribution, DeveloperBadge, GitHubIdentity, ReputationNotification


class BadgeSerializer(serializers.ModelSerializer):
    class Meta:
        model = DeveloperBadge
        fields = ('slug', 'name', 'description', 'tier', 'criteria_snapshot', 'awarded_at')


class ContributionSerializer(serializers.ModelSerializer):
    points_earned = serializers.SerializerMethodField()

    class Meta:
        model = Contribution
        fields = (
            'id', 'repository_full_name', 'repository_language', 'repository_topics',
            'contribution_type', 'verification_status', 'title', 'description',
            'github_url', 'github_number', 'is_merged', 'is_documentation',
            'suspicious_flag', 'occurred_at', 'verified_at', 'points_earned',
        )

    def get_points_earned(self, obj):
        return sum(tx.final_points for tx in obj.score_transactions.all())


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReputationNotification
        fields = ('id', 'kind', 'title', 'message', 'metadata', 'is_read', 'created_at')


class DeveloperIdentitySerializer(serializers.ModelSerializer):
    class Meta:
        model = GitHubIdentity
        fields = (
            'github_user_id', 'username', 'display_name', 'avatar_url', 'profile_url',
            'bio', 'company', 'location', 'blog', 'public_repos', 'followers',
            'is_verified', 'connected_at', 'last_synced_at', 'sync_status',
        )
