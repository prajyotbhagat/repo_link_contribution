from datetime import timedelta
import json
import logging
import os
import re

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.repositories.models import Contribution as TrackedContribution, Issue, Repository, SavedIssue, UserProfile
from .models import CompanionActivityEvent, CompanionMessage, CompanionProfile

logger = logging.getLogger(__name__)

VALID_EXPRESSIONS = {
    'idle', 'happy', 'excited', 'thinking', 'curious',
    'sleeping', 'eating', 'walking', 'running', 'celebrating', 'sad', 'love',
}

ACHIEVEMENT_CATALOG = [
    {
        'slug': 'first_repo_discovered',
        'name': 'First Repository Discovered',
        'description': 'Explored your first open-source repository with Radar.',
        'check': lambda m, p: int(m.get('repos_discovered', 0)) >= 1,
    },
    {
        'slug': 'first_repo_saved',
        'name': 'First Repository Saved',
        'description': 'Starred or bookmarked a repository to keep track of it.',
        'check': lambda m, p: int(m.get('repos_saved', 0)) >= 1,
    },
    {
        'slug': 'first_issue_found',
        'name': 'First Issue Found',
        'description': 'Saved or searched for a beginner-friendly issue.',
        'check': lambda m, p: int(m.get('issues_found', 0)) >= 1,
    },
    {
        'slug': 'first_pull_request',
        'name': 'First Pull Request',
        'description': 'Completed or merged an open-source contribution.',
        'check': lambda m, p: int(m.get('contributions_completed', 0)) >= 1,
    },
    {
        'slug': 'open_source_explorer',
        'name': 'Open Source Explorer',
        'description': 'Explored at least 5 distinct repositories.',
        'check': lambda m, p: int(m.get('repos_discovered', 0)) >= 5,
    },
    {
        'slug': 'contribution_streak',
        'name': 'Contribution Streak',
        'description': 'Interacted with open-source discovery for 3+ days.',
        'check': lambda m, p: p.streak_days >= 3,
    },
]

EVENT_RULES = {
    'visit': {'xp': 0, 'happiness': 1, 'energy': 0, 'mood': 'happy', 'expression': 'happy'},
    'login': {'xp': 5, 'happiness': 8, 'energy': 5, 'mood': 'celebrating', 'expression': 'celebrating', 'cooldown_hours': 12},
    'search': {'xp': 2, 'happiness': 2, 'energy': -1, 'mood': 'curious', 'expression': 'curious', 'cooldown_minutes': 5},
    'search_gfi': {'xp': 4, 'happiness': 4, 'energy': -1, 'mood': 'excited', 'expression': 'excited', 'cooldown_minutes': 5, 'milestone': 'issues_found'},
    'repo_open': {'xp': 4, 'happiness': 3, 'energy': -1, 'mood': 'curious', 'expression': 'curious', 'milestone': 'repos_discovered', 'dedup_target': True},
    'repo_save': {'xp': 8, 'happiness': 8, 'energy': 2, 'mood': 'love', 'expression': 'love', 'milestone': 'repos_saved', 'dedup_target': True},
    'issue_save': {'xp': 6, 'happiness': 6, 'energy': 1, 'mood': 'happy', 'expression': 'happy', 'milestone': 'issues_found', 'dedup_target': True},
    'contribution_start': {'xp': 12, 'happiness': 10, 'energy': -2, 'mood': 'excited', 'expression': 'excited', 'dedup_target': True},
    'contribution_complete': {'xp': 25, 'happiness': 15, 'energy': 5, 'mood': 'celebrating', 'expression': 'celebrating', 'milestone': 'contributions_completed', 'dedup_target': True},
    'feed': {'xp': 2, 'happiness': 10, 'energy': 15, 'mood': 'eating', 'expression': 'eating', 'cooldown_minutes': 10},
    'play': {'xp': 2, 'happiness': 8, 'energy': -4, 'mood': 'running', 'expression': 'running', 'cooldown_minutes': 5},
}


def level_for_xp(xp: int) -> int:
    # Gentle progression curve: Lv1 0-49, Lv2 50-119, Lv3 120-219, etc.
    thresholds = [0, 50, 120, 220, 360, 550, 800, 1100, 1500, 2000]
    lvl = 1
    for i, req in enumerate(thresholds, start=1):
        if xp >= req:
            lvl = i
    return lvl


def next_level_xp(level: int) -> int:
    thresholds = [0, 50, 120, 220, 360, 550, 800, 1100, 1500, 2000]
    if level < len(thresholds):
        return thresholds[level]
    return thresholds[-1] + (level - len(thresholds) + 1) * 500


def get_or_create_profile(user) -> CompanionProfile:
    profile, _ = CompanionProfile.objects.get_or_create(user=user)
    return profile


def serialize_profile(profile: CompanionProfile) -> dict:
    return {
        'xp': profile.xp,
        'level': profile.level,
        'next_level_xp': next_level_xp(profile.level),
        'happiness': profile.happiness,
        'energy': profile.energy,
        'current_mood': profile.current_mood,
        'personalization_enabled': profile.personalization_enabled,
        'preferred_languages': profile.preferred_languages or [],
        'interests': profile.interests or [],
        'widget_preferences': profile.widget_preferences or {},
        'milestones': profile.milestones or {},
        'achievements': profile.achievements or [],
        'streak_days': profile.streak_days,
        'last_interaction_at': profile.last_interaction_at.isoformat() if profile.last_interaction_at else None,
    }


def _evaluate_achievements(profile: CompanionProfile) -> list[dict]:
    milestones = profile.milestones or {}
    existing = {a.get('slug') for a in (profile.achievements or []) if isinstance(a, dict)}
    newly_earned = []
    now_iso = timezone.now().isoformat()

    for badge in ACHIEVEMENT_CATALOG:
        if badge['slug'] in existing:
            continue
        if badge['check'](milestones, profile):
            entry = {
                'slug': badge['slug'],
                'name': badge['name'],
                'description': badge['description'],
                'awarded_at': now_iso,
            }
            profile.achievements = [*(profile.achievements or []), entry]
            newly_earned.append(entry)
    return newly_earned


@transaction.atomic
def record_companion_event(profile: CompanionProfile, *, event_type: str, target_id: str = '', metadata: dict | None = None) -> dict:
    """Apply deduplicated XP, mood, energy, streak, and achievement updates for an activity event."""
    rule = EVENT_RULES.get(event_type, {'xp': 0, 'happiness': 1, 'energy': 0, 'mood': 'happy', 'expression': 'happy'})
    now = timezone.now()
    today = now.date()

    # Daily streak tracking
    if profile.last_active_date is None:
        profile.streak_days = 1
        profile.last_active_date = today
    elif profile.last_active_date == today:
        pass
    elif profile.last_active_date == (today - timedelta(days=1)):
        profile.streak_days += 1
        profile.last_active_date = today
    else:
        profile.streak_days = 1
        profile.last_active_date = today

    dedup_key = f"{event_type}:{target_id}" if (rule.get('dedup_target') and target_id) else ''
    allow_reward = True
    if dedup_key and CompanionActivityEvent.objects.filter(profile=profile, dedup_key=dedup_key).exists():
        allow_reward = False
    elif rule.get('cooldown_minutes'):
        cutoff = now - timedelta(minutes=int(rule['cooldown_minutes']))
        if CompanionActivityEvent.objects.filter(profile=profile, event_type=event_type, created_at__gte=cutoff).exists():
            allow_reward = False
    elif rule.get('cooldown_hours'):
        cutoff = now - timedelta(hours=int(rule['cooldown_hours']))
        if CompanionActivityEvent.objects.filter(profile=profile, event_type=event_type, created_at__gte=cutoff).exists():
            allow_reward = False

    xp_delta = int(rule['xp']) if allow_reward else 0
    if allow_reward:
        profile.xp += xp_delta
        profile.level = level_for_xp(profile.xp)
        profile.happiness = min(100, max(0, profile.happiness + int(rule.get('happiness', 0))))
        profile.energy = min(100, max(5, profile.energy + int(rule.get('energy', 0))))

        milestone_key = rule.get('milestone')
        if milestone_key:
            milestones = dict(profile.milestones or {})
            milestones[milestone_key] = int(milestones.get(milestone_key, 0)) + 1
            profile.milestones = milestones

        CompanionActivityEvent.objects.create(
            profile=profile,
            event_type=event_type,
            dedup_key=dedup_key,
            xp_delta=xp_delta,
            metadata=(metadata or {}) if isinstance(metadata, dict) else {},
        )

    profile.current_mood = rule['mood']
    profile.last_interaction_at = now
    newly_earned = _evaluate_achievements(profile)
    profile.save()

    return {
        'xp_delta': xp_delta,
        'mood': rule['mood'],
        'expression': rule['expression'],
        'newly_earned_achievements': newly_earned,
        'profile': serialize_profile(profile),
    }


def _extract_repo_suggestions(user_message: str, context: dict, profile: CompanionProfile | None) -> tuple[list[dict], list[dict]]:
    """Retrieve grounded Repository & Issue records from the database (never fabricated)."""
    text = f"{user_message} {' '.join(context.get('languages') or [])} {' '.join(context.get('interests') or [])}".lower()
    qs = Repository.objects.all()

    # Match known languages mentioned in message or user profile
    known_langs = ['python', 'javascript', 'typescript', 'go', 'rust', 'java', 'c++', 'ruby', 'kotlin', 'swift']
    matched_lang = next((lang for lang in known_langs if re.search(rf'\b{re.escape(lang)}\b', text)), '')
    if not matched_lang and profile and profile.personalization_enabled and profile.preferred_languages:
        matched_lang = str(profile.preferred_languages[0]).lower()

    if matched_lang:
        lang_qs = qs.filter(language__iexact=matched_lang)
        if lang_qs.exists():
            qs = lang_qs

    # Extract topical keywords if present
    keywords = [
        kw for kw in re.findall(r'[a-z0-9\+\-#]{2,20}', user_message.lower())
        if kw not in {
            'find', 'show', 'help', 'want', 'contribute', 'project', 'projects', 'repo', 'repos',
            'repository', 'repositories', 'with', 'good', 'first', 'issue', 'issues', 'beginner',
            'friendly', 'some', 'please', 'about', 'what', 'which', 'how', 'that', 'this', 'from',
            'into', 'for', 'the', 'and', 'are', 'you', 'can', 'comfortable', 'most', 'open', 'source',
        } and kw != matched_lang
    ]

    if 'beginner' in text or 'first' in text or 'easy' in text or 'good first' in text:
        gfi_qs = qs.filter(Q(good_first_issues_count__gt=0) | Q(beginner_score__gte=20))
        if gfi_qs.exists():
            qs = gfi_qs

    if keywords:
        kw_q = Q()
        for kw in keywords[:4]:
            kw_q |= Q(name__icontains=kw) | Q(description__icontains=kw) | Q(topics__icontains=kw)
        kw_qs = qs.filter(kw_q)
        if kw_qs.exists():
            qs = kw_qs

    top_repos = list(qs.order_by('-final_score', '-stars')[:4])
    suggestions = []
    for r in top_repos:
        sample_issue = (
            Issue.objects.filter(repository=r, state='open')
            .order_by('-is_good_first_issue', 'difficulty', '-created_at')
            .first()
        )
        suggestions.append({
            'id': r.id,
            'full_name': r.full_name,
            'description': (r.description or '')[:140],
            'language': r.language or 'Multi',
            'stars': r.stars,
            'good_first_issues_count': r.good_first_issues_count,
            'final_score': round(float(r.final_score or 0), 1),
            'sample_issue': {
                'id': sample_issue.id,
                'number': sample_issue.github_issue_number,
                'title': sample_issue.title[:100],
                'difficulty': sample_issue.difficulty,
            } if sample_issue else None,
        })

    actions = []
    if matched_lang or keywords:
        q_str = ' '.join(keywords[:2])
        actions.append({
            'label': f"Explore {matched_lang.title() or 'matching'} repos",
            'to': f"/discover?language={matched_lang.title() if matched_lang else ''}&q={q_str}".rstrip('&'),
        })
    if 'beginner' in text or 'first' in text or 'issue' in text:
        actions.append({'label': 'Browse Good First Issues', 'to': '/discover?filter=beginner'})
    return suggestions, actions


def _build_authorized_context_summary(user, context: dict, profile: CompanionProfile | None) -> str:
    """Summarize only authorized, non-sensitive context for the AI prompt."""
    lines = [
        f"Current page: {str(context.get('page') or 'unknown')[:64]}",
        f"Authenticated user: {'yes' if (user and user.is_authenticated) else 'no'}",
    ]
    if context.get('current_repo') and isinstance(context['current_repo'], dict):
        cr = context['current_repo']
        lines.append(
            f"Viewing repository: {cr.get('full_name', '')} "
            f"(Language: {cr.get('language', 'N/A')}, Stars: {cr.get('stars', 0)}, "
            f"Description: {str(cr.get('description') or '')[:220]})"
        )
    if context.get('recent_repos') and isinstance(context['recent_repos'], list):
        names = [str(r) for r in context['recent_repos'][:4] if r]
        if names:
            lines.append(f"Recently viewed repositories: {', '.join(names)}")
    if context.get('languages') and isinstance(context['languages'], list):
        lines.append(f"Session languages: {', '.join(str(x) for x in context['languages'][:6])}")
    if context.get('interests') and isinstance(context['interests'], list):
        lines.append(f"Session interests: {', '.join(str(x) for x in context['interests'][:6])}")

    if user and user.is_authenticated:
        up = UserProfile.objects.filter(user=user).first()
        if up and (not profile or profile.personalization_enabled):
            if up.skills:
                lines.append(f"User profile skills: {', '.join(str(s) for s in up.skills[:10])}")
            if up.interests_text:
                lines.append(f"User interests: {up.interests_text[:200]}")
            lines.append(f"User experience level: {up.level}/5")

        if profile and profile.personalization_enabled:
            if profile.preferred_languages:
                lines.append(f"Remembered languages: {', '.join(profile.preferred_languages[:6])}")
            if profile.interests:
                lines.append(f"Remembered interests: {', '.join(profile.interests[:6])}")

        saved_count = SavedIssue.objects.filter(user=user).count()
        contrib_count = TrackedContribution.objects.filter(user=user).count()
        lines.append(f"Saved issues count: {saved_count}; tracked contributions count: {contrib_count}")

    return '\n'.join(lines)


def _update_memory_from_turn(profile: CompanionProfile, user_message: str, context: dict):
    if not profile.personalization_enabled:
        return
    known_langs = ['Python', 'JavaScript', 'TypeScript', 'Go', 'Rust', 'Java', 'C++', 'Ruby', 'Kotlin', 'Swift']
    msg_lower = user_message.lower()
    langs = list(profile.preferred_languages or [])
    for lang in known_langs:
        if re.search(rf'\b{re.escape(lang.lower())}\b', msg_lower) and lang not in langs:
            langs.append(lang)
    for lang in (context.get('languages') or []):
        clean = str(lang).strip()[:32]
        if clean and clean not in langs:
            langs.append(clean)

    interests = list(profile.interests or [])
    topic_terms = ['AI', 'Machine Learning', 'Web', 'CLI', 'DevOps', 'Security', 'Data Science', 'Backend', 'Frontend']
    for term in topic_terms:
        if term.lower() in msg_lower and term not in interests:
            interests.append(term)
    for item in (context.get('interests') or []):
        clean = str(item).strip()[:40]
        if clean and clean not in interests:
            interests.append(clean)

    profile.preferred_languages = langs[:10]
    profile.interests = interests[:12]


def _fallback_radar_reply(user_message: str, suggestions: list[dict], context: dict) -> dict:
    msg_lower = user_message.lower()
    if any(w in msg_lower for w in ('pull request', 'pr ', 'fork', 'branch', 'contribute', 'first contribution')):
        return {
            'message': (
                "Paws-itively ready to help you ship your first PR! 🐱\n"
                "1. Pick a **Good First Issue** on a repository below.\n"
                "2. Fork the repo, create a branch (`git checkout -b fix/issue-123`), and reproduce/fix it locally.\n"
                "3. Run tests, push your branch, and open a Pull Request referencing `Closes #<number>`."
            ),
            'mood': 'excited',
            'expression': 'excited',
        }
    if suggestions:
        names = ', '.join(s['full_name'] for s in suggestions[:3])
        return {
            'message': (
                f"Purr-fect! I searched RepoRadar's live index and found {len(suggestions)} matching repositories "
                f"including {names}. Click any card below to inspect issues or open a Learn with Bugs guide! 🐱"
            ),
            'mood': 'happy',
            'expression': 'happy',
        }
    if context.get('current_repo') and isinstance(context['current_repo'], dict):
        cr = context['current_repo']
        return {
            'message': (
                f"You're exploring **{cr.get('full_name', 'this repository')}** ({cr.get('language') or 'Open source'}). "
                "Open the Recent Issues tab to view AI summaries and Learn with Bugs guides, or ask me what stack you want to build with! 🐱"
            ),
            'mood': 'curious',
            'expression': 'curious',
        }
    return {
        'message': (
            "Meow! 🐱 Tell me what programming language or domain you enjoy (like Python, TypeScript, AI, or CLI tools), "
            "and I'll match you with real open-source repositories and beginner-friendly issues."
        ),
        'mood': 'happy',
        'expression': 'happy',
    }


def generate_radar_response(
    *,
    user,
    user_message: str,
    context: dict,
    client_history: list[dict] | None = None,
) -> dict:
    """Generate a grounded, context-aware AI reply from Radar using Groq + real DB records."""
    profile = get_or_create_profile(user) if (user and user.is_authenticated) else None
    suggestions, actions = _extract_repo_suggestions(user_message, context, profile)
    ctx_summary = _build_authorized_context_summary(user, context, profile)

    repo_grounding = json.dumps(suggestions, ensure_ascii=False) if suggestions else '[]'
    system_prompt = (
        "You are Radar, a friendly, playful, encouraging black GitHub Octocat AI coding companion inside RepoRadar. "
        "Use occasional cat expressions and emojis sparingly (like 🐱). Be concise (2-5 sentences or brief numbered steps), practical, and encouraging. "
        "Help users discover open-source repositories, understand codebases/PRs/GitHub workflows, and find beginner-friendly issues. "
        "CRITICAL GROUNDING RULE: Only recommend repositories or issues from the REAL REPOSITORIES JSON provided below. "
        "Never invent repository names, stars, or issue numbers. If no matching repository is listed, ask the user what language/topic they prefer. "
        "Return ONLY valid JSON with keys: "
        '{"message": "...", "mood": "happy|excited|curious|thinking|celebrating|love|idle", "expression": "happy|excited|curious|thinking|celebrating|love|idle"}.\n\n'
        f"APPLICATION CONTEXT:\n{ctx_summary}\n\n"
        f"REAL REPOSITORIES FROM REPORADAR DB:\n{repo_grounding}"
    )

    messages = [{'role': 'system', 'content': system_prompt}]
    if profile:
        recent_msgs = list(profile.messages.order_by('-created_at')[:8])[::-1]
        for m in recent_msgs:
            messages.append({'role': m.role, 'content': m.content[:800]})
    elif client_history:
        for m in client_history[-6:]:
            role = m.get('role')
            content = str(m.get('content') or '').strip()[:600]
            if role in ('user', 'assistant') and content:
                messages.append({'role': role, 'content': content})

    messages.append({'role': 'user', 'content': user_message[:1200]})

    reply_payload = None
    api_key = os.environ.get('GROQ_API_KEY')
    if api_key:
        try:
            from groq import Groq
            client = Groq(api_key=api_key)
            resp = client.chat.completions.create(
                messages=messages,
                model=settings.GROQ_MODEL,
                temperature=0.4,
            )
            raw = resp.choices[0].message.content.strip()
            # Strip optional markdown code fence if model wraps JSON
            raw_clean = re.sub(r'^```(?:json)?\s*|\s*```$', '', raw, flags=re.I | re.S).strip()
            parsed = json.loads(raw_clean)
            if isinstance(parsed, dict) and isinstance(parsed.get('message'), str) and parsed['message'].strip():
                expr = str(parsed.get('expression') or 'happy').lower()
                mood = str(parsed.get('mood') or expr).lower()
                reply_payload = {
                    'message': parsed['message'].strip()[:2000],
                    'mood': mood if mood in VALID_EXPRESSIONS else 'happy',
                    'expression': expr if expr in VALID_EXPRESSIONS else 'happy',
                }
        except Exception:
            logger.warning('Radar AI generation fell back to deterministic grounded reply', exc_info=True)

    if reply_payload is None:
        reply_payload = _fallback_radar_reply(user_message, suggestions, context)

    result = {
        'message': reply_payload['message'],
        'mood': reply_payload['mood'],
        'expression': reply_payload['expression'],
        'suggestions': suggestions,
        'actions': actions,
    }

    if profile:
        with transaction.atomic():
            _update_memory_from_turn(profile, user_message, context)
            profile.current_mood = result['mood']
            profile.xp += 3
            profile.level = level_for_xp(profile.xp)
            profile.happiness = min(100, profile.happiness + 2)
            profile.last_interaction_at = timezone.now()
            profile.save()

            CompanionMessage.objects.create(
                profile=profile,
                role='user',
                content=user_message[:2000],
                context_snapshot=context if isinstance(context, dict) else {},
            )
            CompanionMessage.objects.create(
                profile=profile,
                role='assistant',
                content=result['message'],
                mood=result['mood'],
                expression=result['expression'],
                suggestions=suggestions,
                actions=actions,
            )
        result['profile'] = serialize_profile(profile)

    return result
