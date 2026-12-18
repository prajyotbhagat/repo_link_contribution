"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from django.shortcuts import render
from django.views.decorators.csrf import ensure_csrf_cookie
from django.http import JsonResponse
from rest_framework_simplejwt.views import TokenRefreshView

@ensure_csrf_cookie
def frontend(request):
    return render(request, 'index.html')

@ensure_csrf_cookie
def repository_detail(request, repo_id):
    return render(request, 'repo_detail.html', {'repo_id': repo_id})

def healthcheck(request):
    return JsonResponse({'ok': True})

def privacy(request):
    return render(request, 'privacy.html')

def terms(request):
    return render(request, 'terms.html')

urlpatterns = [
    path('', frontend, name='frontend'),
    path('repos/<int:repo_id>/', repository_detail, name='repository-detail'),
    path('healthz/', healthcheck, name='healthcheck'),
    path('privacy/', privacy, name='privacy'),
    path('terms/', terms, name='terms'),
    path('admin/', admin.site.urls),
    path('api/', include('apps.repositories.urls')),
    path('api/', include('apps.reputation.urls')),
    path('api/', include('apps.companion.urls')),
    path('api/auth/token/refresh/', TokenRefreshView.as_view(), name='token-refresh'),
    path('api/crawler/', include('apps.crawler.urls')),
]
