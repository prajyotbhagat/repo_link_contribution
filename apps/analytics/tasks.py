from celery import shared_task


@shared_task(name='analytics.embed_profile')
def embed_profile(profile_id):
    """Generate profile vectors off the request path to keep onboarding fast."""
    from apps.repositories.models import UserProfile
    from apps.repositories.matching import embed_text
    profile = UserProfile.objects.filter(id=profile_id).first()
    if not profile:
        return {'status': 'missing'}
    text = f"Skills: {', '.join(profile.skills)}. Interests: {profile.interests_text}. Experience level: {profile.level}/5."
    profile.embedding = embed_text(text)
    profile.save(update_fields=['embedding', 'updated_at'])
    return {'status': 'ok', 'embedded': bool(profile.embedding)}


@shared_task(name='analytics.backfill_issue_difficulty')
def backfill_issue_difficulty():
    from apps.repositories.models import Issue
    from apps.repositories.matching import calculate_difficulty
    count = 0
    for issue in Issue.objects.iterator():
        issue.difficulty, issue.est_hours = calculate_difficulty(issue)
        issue.save(update_fields=['difficulty', 'est_hours'])
        count += 1
    return {'updated': count}
