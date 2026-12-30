"""Idempotent notification helper ensuring repeated webhook/sync events never duplicate alerts."""

from django.db import IntegrityError

from apps.reputation.models import GitHubIdentity, ReputationNotification


def notify_user_once(
    *,
    identity: GitHubIdentity,
    kind: str,
    title: str,
    message: str,
    idempotency_key: str,
    metadata: dict | None = None,
    user=None,
) -> tuple[ReputationNotification | None, bool]:
    """Create a ReputationNotification exactly once for the given idempotency_key."""
    target_user = user if user is not None else identity.user
    if idempotency_key:
        existing = ReputationNotification.objects.filter(idempotency_key=idempotency_key).first()
        if existing:
            return existing, False
    try:
        notif = ReputationNotification.objects.create(
            user=target_user,
            identity=identity,
            kind=kind,
            idempotency_key=idempotency_key or None,
            title=title[:255],
            message=message,
            metadata=metadata or {},
        )
        return notif, True
    except IntegrityError:
        existing = ReputationNotification.objects.filter(idempotency_key=idempotency_key).first()
        return existing, False
