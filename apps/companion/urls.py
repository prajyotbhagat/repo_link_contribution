from django.urls import path
from .views import CompanionChatView, CompanionEventView, CompanionProfileView

urlpatterns = [
    path('companion/chat/', CompanionChatView.as_view(), name='companion-chat'),
    path('companion/event/', CompanionEventView.as_view(), name='companion-event'),
    path('companion/profile/', CompanionProfileView.as_view(), name='companion-profile'),
]
