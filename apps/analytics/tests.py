from django.test import SimpleTestCase

from apps.analytics.summarizer import _cache_key


class AiCacheKeyTests(SimpleTestCase):
    def test_cache_key_is_independent_of_dictionary_order(self):
        first = {
            "model": "example-model",
            "generation_config": {"temperature": 0.2, "max_tokens": 100},
            "messages": [{"role": "system", "content": "Be concise."}],
        }
        second = {
            "messages": [{"content": "Be concise.", "role": "system"}],
            "generation_config": {"max_tokens": 100, "temperature": 0.2},
            "model": "example-model",
        }

        self.assertEqual(_cache_key("guide", first), _cache_key("guide", second))

    def test_cache_key_changes_for_any_output_affecting_setting(self):
        request = {"model": "example-model", "contents": "Prompt", "generation_config": {"temperature": 0.2}}
        changed = {"model": "example-model", "contents": "Prompt", "generation_config": {"temperature": 0.8}}

        self.assertNotEqual(_cache_key("summary", request), _cache_key("summary", changed))
