"""
AI summarizer for GitHub issues using Gemini API.
"""
import hashlib
import json
import logging
import os
from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)


def _cache_key(kind: str, request: dict) -> str:
    """Return a stable cache key for the complete output-affecting request.

    SHA-256 avoids oversized cache keys; collision risk is negligible for this
    cache use case. It is not a confidentiality boundary, however: prompts
    containing sensitive data should not be cached merely because the key is
    hashed.
    """
    serialized = json.dumps(
        request,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )
    digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    return f"ai:{kind}:{digest}"


def _gemini_text(prompt, generation_config):
    from google import genai
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    response = client.models.generate_content(
        model=settings.GEMINI_MODEL,
        contents=prompt,
        config=generation_config,
    )
    return response.text.strip()

def summarize_issue(title: str, body: str, max_sentences: int = 3) -> str:
    """
    Generate a concise AI summary of a GitHub issue using Gemini API.

    Args:
        title: The issue title.
        body: The issue body (markdown).
        max_sentences: Number of sentences to include in the summary.

    Returns:
        A plain-text summary string.
    """
    if not body or len(body.strip()) < 50:
        return title.strip()

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return title.strip()

    prompt = f"Summarize the following GitHub issue in a maximum of {max_sentences} sentences. Focus on the core problem and any proposed solution. Do not use markdown.\n\nTitle: {title}\nBody:\n{body[:3000]}"
    generation_config = {"temperature": settings.GEMINI_SUMMARY_TEMPERATURE}
    key = _cache_key("summary", {
        "model": settings.GEMINI_MODEL,
        "contents": prompt,
        "generation_config": generation_config,
    })
    cached = cache.get(key)
    if cached:
        return cached
    try:
        result = _gemini_text(prompt, generation_config)
        cache.set(key, result, settings.AI_CACHE_TIMEOUT)
        return result
    except Exception:
        logger.exception("Issue summary generation failed")
        return title.strip()


def generate_learning_guide(title: str, body: str, state: str = "open", merged_code: str = None) -> str:
    """
    Generate an educational guide for a GitHub issue using Groq API.
    For open issues, suggests a step-by-step solution.
    For closed/resolved interconnected issues, explains the actual merged code.
    """
    if not body or len(body.strip()) < 50:
        return "Not enough context to generate a learning guide."

    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        return "AI Learning Guide is unavailable because GROQ_API_KEY is not set."

    if state == "open":
        prompt = (
            f"You are a helpful senior developer mentoring a junior developer. "
            f"The following GitHub issue was just posted. "
            f"Create a step-by-step tutorial explaining how they could potentially solve this issue. "
            f"Include code examples and explain the real-world concepts behind it.\n\n"
            f"Title: {title}\nBody:\n{body[:3000]}"
        )
    else:
        code_context = f"\nMerged Code:\n{merged_code[:2000]}" if merged_code else ""
        prompt = (
            f"You are a helpful senior developer mentoring a junior developer. "
            f"The following GitHub issue was resolved. "
            f"Explain how this issue was actually solved using the provided merged code context. "
            f"Break down the solution so they can learn deeply how the feature or bug fix works "
            f"and connect it to real-world software engineering concepts.\n\n"
            f"Title: {title}\nBody:\n{body[:2000]}{code_context}"
        )

    messages = [{"role": "user", "content": prompt}]
    generation_config = {"temperature": settings.GROQ_LEARNING_GUIDE_TEMPERATURE}
    key = _cache_key("guide", {
        "model": settings.GROQ_MODEL,
        "messages": messages,
        "generation_config": generation_config,
    })
    cached = cache.get(key)
    if cached:
        return cached
    try:
        from groq import Groq
        client = Groq(api_key=api_key)
        chat_completion = client.chat.completions.create(
            messages=messages,
            model=settings.GROQ_MODEL,
            **generation_config,
        )
        result = chat_completion.choices[0].message.content.strip()
        cache.set(key, result, settings.AI_CACHE_TIMEOUT)
        return result
    except Exception:
        logger.exception("Learning-guide generation failed")
        return "Failed to generate learning guide."


def is_valid_structured_learning_guide(guide) -> bool:
    """Reject partial/corrupt responses before they reach the web guide view."""
    if not isinstance(guide, dict):
        return False
    required_text = ('title', 'hook', 'bug_in_plain_english')
    required_lists = ('you_will_learn', 'concepts', 'where_to_look', 'steps')
    return (
        all(isinstance(guide.get(key), str) and guide[key].strip() for key in required_text)
        and all(isinstance(guide.get(key), list) and guide[key] for key in required_lists)
    )


def generate_structured_learning_guide(title: str, body: str, difficulty: int = 2, est_hours: int = 2) -> dict | None:
    """Generate the web-only structured guide; legacy Markdown remains unchanged."""
    if not body or len(body.strip()) < 50 or not os.environ.get("GROQ_API_KEY"):
        return None
    schema = '{"title":"","hook":"","difficulty":1,"est_hours":2,"read_minutes":8,"you_will_learn":[""],"prerequisites":"","bug_in_plain_english":"","concepts":[{"name":"","explanation":"","analogy":""}],"where_to_look":[{"search_hint":"","why":""}],"steps":[{"title":"","what_to_do":"","why_it_works":"","hint_1":"","hint_2":"","code":"","language":"python"}],"solution_outline":"","verify_your_fix":[""],"common_pitfalls":[""],"pr_checklist":[""]}'
    prompt = (
        "Create a concise learning guide for this GitHub issue. Return ONLY valid JSON, with no Markdown fences, using this exact schema: "
        f"{schema}. Use at most three concepts. Ground every item in the issue; use empty arrays or strings when unknown. "
        f"Difficulty is {difficulty}/5 and estimated effort is {est_hours} hours.\n\nTitle: {title}\nBody:\n{body[:3000]}"
    )
    messages = [{"role": "user", "content": prompt}]
    generation_config = {"temperature": settings.GROQ_STRUCTURED_GUIDE_TEMPERATURE}
    key = _cache_key("structured-guide", {
        "model": settings.GROQ_MODEL,
        "messages": messages,
        "generation_config": generation_config,
    })
    cached = cache.get(key)
    if is_valid_structured_learning_guide(cached):
        return cached
    try:
        from groq import Groq
        import json
        response = Groq(api_key=os.environ["GROQ_API_KEY"]).chat.completions.create(
            messages=messages,
            model=settings.GROQ_MODEL,
            **generation_config,
        )
        result = json.loads(response.choices[0].message.content.strip())
        if not is_valid_structured_learning_guide(result):
            return None
        cache.set(key, result, settings.AI_CACHE_TIMEOUT)
        return result
    except Exception:
        logger.exception("Structured learning-guide generation failed")
        return None
