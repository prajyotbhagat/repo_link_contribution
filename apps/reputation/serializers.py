from rest_framework import serializers

from .models import Contribution, DeveloperBadge, GitHubIdentity, ReputationNotification


class BadgeSerializer(serializers.ModelSerializer):
    class Meta:
        model = DeveloperBadge
        fields = ('slug', 'name', 'description', 'tier', 'criteria_snapshot', 'awarded_at')


class ContributionSerializer(serializers.ModelSerializer):
    points_earned = serializers.SerializerMethodField()
    score_breakdown = serializers.SerializerMethodField()

    class Meta:
        model = Contribution
        fields = (
            'id', 'repository_full_name', 'repository_language', 'repository_topics',
            'contribution_type', 'verification_status', 'source', 'title', 'description',
            'github_url', 'github_number', 'commit_sha', 'is_merged', 'is_documentation',
            'suspicious_flag', 'suspicious_reason', 'occurred_at', 'verified_at',
            'points_earned', 'score_breakdown',
        )

    def get_points_earned(self, obj):
        return sum(tx.final_points for tx in obj.score_transactions.all())

    def get_score_breakdown(self, obj):
        txs = list(obj.score_transactions.all())
        if not txs:
            return None
        return [
            {
                'transaction_type': tx.transaction_type,
                'base_points': tx.base_points,
                'impact_multiplier': tx.impact_multiplier,
                'final_points': tx.final_points,
                'scoring_rule_version': tx.scoring_rule_version,
                'details': tx.calculation_details,
                'reason': tx.reason,
                'created_at': tx.created_at.isoformat() if tx.created_at else None,
            }
            for tx in txs
        ]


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
