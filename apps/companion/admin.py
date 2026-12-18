from django.contrib import admin
from .models import CompanionActivityEvent, CompanionMessage, CompanionProfile


@admin.register(CompanionProfile)
class CompanionProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'level', 'xp', 'happiness', 'energy', 'current_mood', 'personalization_enabled', 'updated_at')
    search_fields = ('user__email', 'user__username')


@admin.register(CompanionMessage)
class CompanionMessageAdmin(admin.ModelAdmin):
    list_display = ('profile', 'role', 'mood', 'created_at')
    list_filter = ('role', 'mood')


@admin.register(CompanionActivityEvent)
class CompanionActivityEventAdmin(admin.ModelAdmin):
    list_display = ('profile', 'event_type', 'xp_delta', 'created_at')
    list_filter = ('event_type',)
