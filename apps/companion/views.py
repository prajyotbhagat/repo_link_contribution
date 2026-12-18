from django.core.cache import cache
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.repositories.limits import consume_daily_ai_request
from .models import CompanionMessage
from .services import (
    VALID_EXPRESSIONS,
    get_or_create_profile,
    record_companion_event,
    generate_radar_response,
    serialize_profile,
)


def _rate_limit_key(request) -> str:
    if request.user and request.user.is_authenticated:
        return f"companion:{request.user.id}"
    ip = (request.META.get('HTTP_X_FORWARDED_FOR') or request.META.get('REMOTE_ADDR') or 'anon').split(',')[0].strip()
    return f"companion:anon:{ip}"


class CompanionChatView(APIView):
    """Context-aware AI conversation endpoint for Radar."""
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        if not request.user or not request.user.is_authenticated:
            return Response({'messages': [], 'profile': None})
        profile = get_or_create_profile(request.user)
        msgs = list(profile.messages.order_by('-created_at')[:30])[::-1]
        return Response({
            'messages': [
                {
                    'id': str(m.id),
                    'role': m.role,
                    'content': m.content,
                    'mood': m.mood,
                    'expression': m.expression,
                    'suggestions': m.suggestions,
                    'actions': m.actions,
                    'created_at': m.created_at.isoformat(),
                }
                for m in msgs
            ],
            'profile': serialize_profile(profile),
        })

    def post(self, request):
        message = (request.data.get('message') or '').strip()
        if not message:
            return Response({'detail': 'Message cannot be blank.'}, status=status.HTTP_400_BAD_REQUEST)
        if len(message) > 1500:
            return Response({'detail': 'Message exceeds maximum length (1500 characters).'}, status=status.HTTP_400_BAD_REQUEST)

        context = request.data.get('context') or {}
        if not isinstance(context, dict):
            return Response({'detail': 'Context must be a JSON object.'}, status=status.HTTP_400_BAD_REQUEST)

        history = request.data.get('history') or []
        if not isinstance(history, list):
            history = []

        if not consume_daily_ai_request(_rate_limit_key(request)):
            return Response(
                {'detail': 'Daily Radar AI chat budget reached. Try again tomorrow!'},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        payload = generate_radar_response(
            user=request.user,
            user_message=message,
            context=context,
            client_history=history,
        )
        return Response(payload, status=status.HTTP_200_OK)

    def delete(self, request):
        if not request.user or not request.user.is_authenticated:
            return Response({'cleared': True})
        profile = get_or_create_profile(request.user)
        deleted, _ = CompanionMessage.objects.filter(profile=profile).delete()
        return Response({'cleared': True, 'deleted_count': deleted})


class CompanionEventView(APIView):
    """Receive frontend activity events and return Radar reaction + progression updates."""
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        event_type = (request.data.get('event_type') or '').strip()
        if not event_type:
            return Response({'detail': 'event_type is required.'}, status=status.HTTP_400_BAD_REQUEST)
        target_id = str(request.data.get('target_id') or '')[:100]
        metadata = request.data.get('metadata') or {}
        if not isinstance(metadata, dict):
            metadata = {}

        if not request.user or not request.user.is_authenticated:
            return Response({
                'xp_delta': 0,
                'mood': 'happy',
                'expression': 'happy',
                'newly_earned_achievements': [],
                'profile': None,
            })

        profile = get_or_create_profile(request.user)
        res = record_companion_event(
            profile,
            event_type=event_type,
            target_id=target_id,
            metadata=metadata,
        )
        return Response(res, status=status.HTTP_200_OK)


class CompanionProfileView(APIView):
    """Read or update authenticated user's Radar profile, preferences, and memory."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        profile = get_or_create_profile(request.user)
        return Response(serialize_profile(profile))

    def patch(self, request):
        profile = get_or_create_profile(request.user)
        data = request.data or {}

        if data.get('reset_memory'):
            profile.preferred_languages = []
            profile.interests = []
            CompanionMessage.objects.filter(profile=profile).delete()

        if 'personalization_enabled' in data:
            profile.personalization_enabled = bool(data['personalization_enabled'])

        if 'preferred_languages' in data and isinstance(data['preferred_languages'], list):
            profile.preferred_languages = [str(x).strip()[:32] for x in data['preferred_languages'] if str(x).strip()][:10]

        if 'interests' in data and isinstance(data['interests'], list):
            profile.interests = [str(x).strip()[:40] for x in data['interests'] if str(x).strip()][:12]

        if 'widget_preferences' in data and isinstance(data['widget_preferences'], dict):
            merged = dict(profile.widget_preferences or {})
            for k in ('collapsed', 'hidden', 'position', 'sound_muted', 'proactive_tips'):
                if k in data['widget_preferences']:
                    merged[k] = data['widget_preferences'][k]
            profile.widget_preferences = merged

        if 'current_mood' in data and str(data['current_mood']).lower() in VALID_EXPRESSIONS:
            profile.current_mood = str(data['current_mood']).lower()

        profile.save()
        return Response(serialize_profile(profile))
