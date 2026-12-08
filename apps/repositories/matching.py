import logging
import os

from django.conf import settings

logger = logging.getLogger(__name__)


def cosine_similarity(v1, v2):
    dot = sum(a * b for a, b in zip(v1, v2))
    norm1 = sum(a * a for a in v1) ** .5
    norm2 = sum(b * b for b in v2) ** .5
    return dot / (norm1 * norm2) if norm1 and norm2 else 0.0


def embed_text(text):
    """Return an embedding when configured; callers always have a lexical fallback."""
    if not os.getenv('GEMINI_API_KEY') or not text.strip():
        return None
    try:
        from google import genai
        result = genai.Client(api_key=os.environ['GEMINI_API_KEY']).models.embed_content(
            model=settings.GEMINI_EMBEDDING_MODEL, contents=text[:5000]
        )
        return result.embeddings[0].values
    except Exception:
        logger.exception('Embedding generation failed')
        return None


def issue_difficulty(issue):
    text = f'{issue.title} {issue.body or ""}'.lower()
    score = 35.0 + min(len(text) / 200, 25)
    score += min(len(issue.labels or []) * 5, 20)
    if issue.is_good_first_issue: score -= 25
    if any(word in text for word in ('architecture', 'migration', 'security', 'performance')): score += 20
    return round(max(0, min(100, score)), 1)


def lexical_score(skills, issue):
    haystack = f'{issue.title} {issue.body or ""} {" ".join(issue.labels or [])}'.lower()
    return sum(skill.lower() in haystack for skill in skills) / max(len(skills), 1)
