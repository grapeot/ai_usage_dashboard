"""Tests for pricing_config."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pricing_config
from pricing_config import get_pricing, calc_cost, calc_cost_from_parts


@pytest.mark.parametrize('model', ['glm-5.4', 'glm-5.4:cloud', 'ollama-cloud/glm-5.4:cloud'])
def test_glm54_cloud_reference_price(model):
    assert get_pricing(model) == {'input': 1.40, 'cached': 0.26, 'output': 4.40}


def test_configured_local_provider_overrides_model_price_without_affecting_cloud(monkeypatch):
    monkeypatch.delenv('AI_USAGE_LOCAL_PROVIDERS', raising=False)
    monkeypatch.setattr(pricing_config, '_local_provider_file_value', lambda: ' Lab-Server , test-box ')
    assert get_pricing('glm-5.3-flash', ' Lab-Server ') == get_pricing('local-free')
    assert get_pricing('lab-server/glm-5.3-flash') == get_pricing('local-free')
    assert get_pricing('glm-5.3-flash', 'ollama-cloud')['input'] == 0.15
    monkeypatch.setenv('AI_USAGE_LOCAL_PROVIDERS', '')
    assert get_pricing('lab-server/glm-5.3-flash') is None


def test_local_glm53_flash_uses_api_equivalent_rate(monkeypatch):
    monkeypatch.setenv('AI_USAGE_LOCAL_PROVIDERS', 'lab-server')
    for pricing in (get_pricing('lab-server/glm_5.3_flash'), get_pricing('glm_5.3_flash', 'lab-server')):
        assert calc_cost_from_parts(pricing, input_non_cached=2_000_000,
                                    input_cached=3_000_000, output=500_000) == pytest.approx(0.64)


class TestGetPricing:
    def test_direct_match(self):
        # GPT-5.6 promotional pricing (audit 2026-09-15).
        assert get_pricing("gpt-5.6-sol") == {"input": 4.0, "cached": 0.4, "cache_write": 5.0, "output": 20.0}
        assert get_pricing("gpt-5.6-terra") == {"input": 2.0, "cached": 0.2, "cache_write": 2.5, "output": 12.0}
        assert get_pricing("gpt-5.6-luna") == {"input": 0.2, "cached": 0.02, "cache_write": 0.25, "output": 1.2}
        assert get_pricing("gpt-6-astra") == {"input": 10.0, "cached": 1.0, "cache_write": 12.5, "output": 50.0}
        # GPT-6 Sol / Luna (2026-09-22): 50% below GPT-5.6 promo.
        assert get_pricing("gpt-6-sol") == {"input": 2.0, "cached": 0.2, "cache_write": 2.5, "output": 10.0}
        assert get_pricing("gpt-6-luna") == {"input": 0.1, "cached": 0.01, "cache_write": 0.125, "output": 0.5}
        # GPT-6.1 Sol (2026-09-29): Sol rates but cached input halved to $0.10.
        assert get_pricing("gpt-6.1-sol") == {"input": 2.0, "cached": 0.1, "cache_write": 2.5, "output": 10.0}
        assert get_pricing("gpt-5.5") == {"input": 5.0, "cached": 0.5, "output": 30.0}
        assert get_pricing("gpt-5.4") == {"input": 2.5, "cached": 0.25, "output": 15.0}
        assert get_pricing("gpt-5.4-mini") == {"input": 0.75, "cached": 0.075, "output": 4.5}
        assert get_pricing("gpt-5.4-mini-fast") == {"input": 0.75, "cached": 0.075, "output": 4.5}
        assert get_pricing("gpt-5.2") == {"input": 1.75, "cached": 0.175, "output": 14.0}
        assert get_pricing("gpt-5.3-codex") == {"input": 1.75, "cached": 0.175, "output": 14.0}
        # xAI current Text API models; retired slugs bill at grok-4.3 rates.
        assert get_pricing("grok-4.3") == {"input": 1.25, "cached": 0.125, "output": 2.5}
        assert get_pricing("grok-4") == {"input": 1.25, "cached": 0.125, "output": 2.5}
        assert get_pricing("grok-4-1-fast") == {"input": 1.25, "cached": 0.125, "output": 2.5}
        assert get_pricing("grok-code-fast-1") == {"input": 1.0, "cached": 0.2, "output": 2.0}
        assert get_pricing("grok-4.5") == {"input": 2.0, "cached": 0.3, "output": 6.0}
        assert get_pricing("xai/grok-4.5") == {"input": 2.0, "cached": 0.3, "output": 6.0}
        assert get_pricing("x-ai/grok-4.5") == {"input": 2.0, "cached": 0.3, "output": 6.0}
        assert get_pricing("grok-4.5-fast") == {"input": 4.0, "cached": 1.0, "output": 18.0}
        # grok-4.6 and grok-4.7 are distinct billable models (both $2/$0.50/$6);
        # 4.6 must not fall through to the grok-4.3 legacy bucket.
        assert get_pricing("grok-4.6") == {"input": 2.0, "cached": 0.5, "output": 6.0}
        assert get_pricing("grok-4.6-fast") == {"input": 4.0, "cached": 1.0, "output": 12.0}
        assert get_pricing("grok-4.7") == {"input": 2.0, "cached": 0.5, "output": 6.0}
        assert get_pricing("grok-4.7-fast") == {"input": 4.0, "cached": 1.0, "output": 12.0}
        assert get_pricing("glm-5.1") == {"input": 1.4, "cached": 0.26, "output": 4.4}
        assert get_pricing("glm-5.2") == {"input": 1.4, "cached": 0.26, "output": 4.4}
        assert get_pricing("glm-5.3") == {"input": 1.4, "cached": 0.26, "output": 4.4}
        assert get_pricing("glm-5.3-flash") == {"input": 0.15, "cached": 0.03, "output": 0.5}
        assert get_pricing("glm-5") == {"input": 1.0, "cached": 0.2, "output": 3.2}
        assert get_pricing("glm-5-turbo") == {"input": 1.2, "cached": 0.24, "output": 4.0}
        assert get_pricing("gemini-3-flash") == {"input": 0.5, "output": 3.0}
        assert get_pricing("gemini-3-flash-preview") == {"input": 0.5, "output": 3.0}
        assert get_pricing("gemini-3.6-flash") == {"input": 0.75, "cached": 0.075, "output": 3.75}
        assert get_pricing("gemini-3.8-flash") == {"input": 0.75, "cached": 0.075, "output": 3.75}
        assert get_pricing("gemini-3.7-flash") == {"input": 0.75, "cached": 0.075, "output": 3.75}
        assert get_pricing("gemini-3.5-flash") == {"input": 1.5, "cached": 0.15, "output": 9.0}
        assert get_pricing("gemini-3.1-pro-preview") == {"input": 2.0, "output": 12.0}
        assert get_pricing("gemini-4-argon") == {"input": 2.0, "cached": 0.10, "output": 10.0}
        assert get_pricing("gemini-4-argon-high") == {"input": 2.0, "cached": 0.10, "output": 10.0}
        # DeepSeek peak/off-peak dual track (2026-08-16): off-peak column.
        assert get_pricing("deepseek-v4-flash") == {"input": 0.22, "cached": 0.007, "output": 0.66}
        # v4-pro requests route to V4.1 Flash at flash rates since 2026-09-14.
        assert get_pricing("deepseek-v4-pro") == {"input": 0.22, "cached": 0.007, "output": 0.66}
        assert get_pricing("claude-fable-5") == {"input": 10.0, "cache_read": 1.0, "cache_write": 12.5, "cache_write_1h": 20.0, "output": 50.0}
        assert get_pricing("claude-fable-5-1") == {"input": 10.0, "cache_read": 0.25, "cache_write": 12.5, "cache_write_1h": 20.0, "output": 50.0}
        assert get_pricing("grok-build-0.1") == {"input": 1.0, "cached": 0.2, "output": 2.0}
        assert get_pricing("kimi-k2.6") == {"input": 0.95, "cached": 0.16, "output": 4.0}
        assert get_pricing("minimax-m3") == {"input": 0.3, "cached": 0.06, "output": 1.2}
        # Alibaba Model Studio international (Singapore) rates.
        assert get_pricing("qwen3.5-397b-a17b") == {"input": 0.6, "output": 3.6}
        assert get_pricing("qwen3.8-27b") == {"input": 0.5, "output": 3.0}
        assert get_pricing("qwen-3.8-27b") == {"input": 0.5, "output": 3.0}
        # OpenRouter rates (verified via openrouter.ai/api/v1/models, 2026-09-24).
        assert get_pricing("qwen/qwen3.8-27b") == {"input": 0.42, "cached": 0.085, "output": 3.0}
        assert get_pricing("openrouter/qwen/qwen3.8-27b") == get_pricing("qwen/qwen3.8-27b")
        # OpenRouter :free variant bills $0.
        assert get_pricing("qwen/qwen3.8-27b:free") == {"input": 0.0, "cached": 0.0, "output": 0.0}

    def test_alias_antigravity(self):
        p = get_pricing("antigravity-gemini-3-flash")
        assert p == {"input": 0.5, "output": 3.0}
        assert get_pricing("antigravity-gemini-3-pro") == {"input": 2.0, "output": 12.0}

    def test_alias_deepseek_legacy_ids(self):
        assert get_pricing("deepseek-chat") == {"input": 0.22, "cached": 0.007, "output": 0.66}
        assert get_pricing("deepseek-reasoner") == {"input": 0.22, "cached": 0.007, "output": 0.66}

    def test_kimi_k31_pricing(self):
        assert get_pricing("kimi-k3.1-pro") == {"input": 2.0, "cached": 0.2, "cache_write": 2.0, "output": 10.0}
        assert get_pricing("kimi-k3.1-pro-highspeed") == {"input": 4.0, "cached": 0.2, "cache_write": 4.0, "output": 20.0}
        assert get_pricing("kimi-k3") == {"input": 3.0, "cached": 0.3, "cache_write": 3.0, "output": 15.0}

    def test_kimi_provider_prefixes_and_aliases(self):
        assert get_pricing("moonshotai-cn/kimi-k3.1-pro") == get_pricing("kimi-k3.1-pro")
        assert get_pricing("kimi-code-plan-cn/k3.1-pro") == get_pricing("kimi-k3.1-pro")
        assert get_pricing("kimi-code-plan-global/k3.1-pro-highspeed") == get_pricing("kimi-k3.1-pro-highspeed")
        assert get_pricing("k3-256k") == get_pricing("kimi-k3")
        assert get_pricing("k3") == get_pricing("kimi-k3")
        assert get_pricing("kimi-for-coding-highspeed") == get_pricing("kimi-k2.7-code-highspeed")
        # Evaluation-preview coding ids price at the underlying model.
        assert get_pricing("coding-kimi-k3.1-pro") == get_pricing("kimi-k3.1-pro")
        # Suffix variants must not fall through to the base Pro rate.
        assert get_pricing("kimi-k3.1-pro-highspeed:cloud") == get_pricing("kimi-k3.1-pro-highspeed")

    def test_deepseek_prefix_match(self):
        assert get_pricing("deepseek-v4-flash-thinking") == {"input": 0.22, "cached": 0.007, "output": 0.66}
        assert get_pricing("deepseek-v4.1-flash") == {"input": 0.22, "cached": 0.007, "output": 0.66}

    def test_case_insensitive(self):
        assert get_pricing("GPT-5.3-CODEX") == get_pricing("gpt-5.3-codex")
        assert get_pricing("GROK-4") == get_pricing("grok-4")

    def test_claude_variants(self):
        assert get_pricing("claude-opus-4.6") == {"input": 5.0, "cache_read": 0.5, "cache_write": 6.25, "cache_write_1h": 10.0, "output": 25.0}
        assert get_pricing("claude-sonnet-4.6") == {"input": 3.0, "cache_read": 0.3, "cache_write": 3.75, "cache_write_1h": 6.0, "output": 15.0}

    def test_claude_opus_5(self):
        # Opus 5 same base price as Opus 4.8/4.6; standard Anthropic cache rates.
        assert get_pricing("claude-opus-5") == {"input": 5.0, "cache_read": 0.5, "cache_write": 6.25, "cache_write_1h": 10.0, "output": 25.0}
        assert get_pricing("claude-opus-5-thinking-high") == get_pricing("claude-opus-5")
        # Generic opus fallback still resolves to 4.6 when no version digit present.
        assert get_pricing("claude-opus-unknown") == get_pricing("claude-opus-4.6")

    def test_claude_opus_5_5(self):
        # Opus 5.5 (2026-09-22): $4/$20, cache read down to $0.20.
        assert get_pricing("claude-opus-5-5") == {"input": 4.0, "cache_read": 0.2, "cache_write": 5.0, "cache_write_1h": 8.0, "output": 20.0}
        assert get_pricing("claude-opus-5.5") == get_pricing("claude-opus-5-5")
        assert get_pricing("claude-opus-5-5-thinking-high") == get_pricing("claude-opus-5-5")
        assert get_pricing("claude-opus-5-5") != get_pricing("claude-opus-5")

    def test_cursor_composer(self):
        # Standard $0.50/$2.50; Fast $3.00/$15.00 (Cursor official blog).
        assert get_pricing("cursor-composer-2.5") == {"input": 0.5, "output": 2.5}
        assert get_pricing("cursor-composer-2.5-fast") == {"input": 3.0, "output": 15.0}
        assert get_pricing("composer-2.5-fast") == get_pricing("cursor-composer-2.5-fast")
        assert get_pricing("composer-2.5") == get_pricing("cursor-composer-2.5")

    def test_claude_fast_variant(self):
        # Fast mode is a request parameter priced at 2x standard ($10/$50).
        assert get_pricing("claude-opus-4-6-fast") == {"input": 10.0, "cache_read": 1.0, "cache_write": 12.5, "cache_write_1h": 20.0, "output": 50.0}
        assert get_pricing("claude-opus-5-fast") == get_pricing("claude-opus-fast")

    def test_claude_sonnet_5(self):
        # Sonnet 5 $2/$10 launch price became the long-term standard price.
        assert get_pricing("claude-sonnet-5") == {"input": 2.0, "cache_read": 0.2, "cache_write": 2.5, "cache_write_1h": 4.0, "output": 10.0}
        assert get_pricing("claude-sonnet-5-thinking") == get_pricing("claude-sonnet-5")

    def test_claude_sonnet_5_5(self):
        # Sonnet 5.5: cache reads are 5% of input, unlike Sonnet 5's 10%.
        assert get_pricing("claude-sonnet-5-5") == {"input": 2.0, "cache_read": 0.1, "cache_write": 2.5, "cache_write_1h": 4.0, "output": 10.0}
        assert get_pricing("claude-sonnet-5.5") == get_pricing("claude-sonnet-5-5")
        assert get_pricing("claude-sonnet-5-5-thinking") == get_pricing("claude-sonnet-5-5")

    def test_openai_fast_and_reasoning_suffixes(self):
        # Fast mode = 2x standard for GPT models (per-token premium).
        assert get_pricing("gpt-5.6-sol-fast") == {"input": 8.0, "cached": 0.8, "cache_write": 10.0, "output": 40.0}
        assert get_pricing("gpt-5.6-terra-fast") == {"input": 4.0, "cached": 0.4, "cache_write": 5.0, "output": 24.0}
        assert get_pricing("gpt-6-astra-fast") == {"input": 20.0, "cached": 2.0, "cache_write": 25.0, "output": 100.0}
        # Ultrafast tiers at official Ultrafast pricing-table rates (short
        # context): Astra $60/$6/$75/$300, GPT-6.1 Sol $12/$0.60/$15/$60 —
        # both 6x their standard rates.
        assert get_pricing("gpt-6-astra-ultrafast") == {"input": 60.0, "cached": 6.0, "cache_write": 75.0, "output": 300.0}
        assert get_pricing("gpt-6.1-sol-ultrafast") == {"input": 12.0, "cached": 0.6, "cache_write": 15.0, "output": 60.0}
        assert get_pricing("gpt-6-sol-fast") == {"input": 4.0, "cached": 0.4, "cache_write": 5.0, "output": 20.0}
        assert get_pricing("gpt-6.1-sol-fast") == {"input": 4.0, "cached": 0.2, "cache_write": 5.0, "output": 20.0}
        # pro/low/medium/high are reasoning parameters, priced at base rate.
        assert get_pricing("gpt-5.6-sol-pro") == get_pricing("gpt-5.6-sol")
        assert get_pricing("gpt-6-astra-low") == get_pricing("gpt-6-astra")

    def test_grok_aliases(self):
        # Retired grok-4.20/grok-4-1-fast slugs redirect to grok-4.3 billing.
        assert get_pricing("grok-4-1-fast-non-reasoning") == {"input": 1.25, "cached": 0.125, "output": 2.5}
        assert get_pricing("grok-4-1-fast-reasoning") == {"input": 1.25, "cached": 0.125, "output": 2.5}
        assert get_pricing("grok-4.20-experimental-beta-0304-non-reasoning") == {"input": 1.25, "cached": 0.125, "output": 2.5}
        assert get_pricing("xai/grok-4.7") == get_pricing("grok-4.7")
        assert get_pricing("cursor-grok-4.7-high") == get_pricing("grok-4.7")
        assert get_pricing("grok-4.7-fast-reasoning") == get_pricing("grok-4.7-fast")
        # grok-4.6 aliases + regression guard: 4.6 must price at its own rate,
        # never fall through to the grok-4.3 legacy bucket.
        assert get_pricing("xai/grok-4.6") == get_pricing("grok-4.6")
        assert get_pricing("cursor-grok-4.6-high") == get_pricing("grok-4.6")
        assert get_pricing("grok-4.6-fast-reasoning") == get_pricing("grok-4.6-fast")
        assert get_pricing("grok-4.6") != get_pricing("grok-4.3")

    def test_glm_52_and_gemini_36(self):
        assert get_pricing("zai/glm-5.2") == get_pricing("glm-5.2")
        assert get_pricing("antigravity-gemini-3.6-flash") == get_pricing("gemini-3.6-flash")

    def test_local_free_models(self):
        free = {"input": 0.0, "cached": 0.0, "output": 0.0}
        assert get_pricing("lmstudio/qwen3.8-27b-mlx") == free
        assert get_pricing("lmstudio/qwen3.8-27b-mlx@4bit") == free
        assert get_pricing("muse-glimmer:30b-mlx") == free
        assert get_pricing("nemotron-3.5-lightning:30b-mlx") == free
        # llama.cpp / MTPLX packs are local inference runtimes.
        assert get_pricing("llamacpp/qwen3.8-flash-next") == free
        assert get_pricing("mtplx/flash-next-mplx-pack") == free
        # Local NVFP4 quantized builds (SGLang/RadixArk) bill $0.
        assert get_pricing("qwen38/RadixArk/Qwen3.8-27B-NVFP4") == free
        assert get_pricing("qwen3.8-27b", "qwen38") == free
        assert get_pricing("qwen38/qwen3.8-27b") == free
        assert get_pricing("lmstudio/gpt-6.1-sol") == free
        assert get_pricing("qwen3.8-27b")["input"] == 0.5

    @pytest.mark.parametrize("model", [
        "gemini-4-hydrogen", "gemini-4-hydrogen-high",
        "antigravity-gemini-4-hydrogen-xhigh",
    ])
    def test_hydrogen_standard_pricing(self, model):
        pricing = get_pricing(model)
        assert pricing == {"input": 1.5, "cached": 0.075, "output": 7.5}
        assert calc_cost_from_parts(
            pricing, input_non_cached=1_000_000,
            input_cached=1_000_000, output=1_000_000,
        ) == pytest.approx(9.075)

    def test_ollama_cloud_prefix(self):
        # Ollama Cloud serves third-party models at their official rates.
        assert get_pricing("ollama-cloud/glm-5.3-flash") == get_pricing("glm-5.3-flash")
        assert get_pricing("ollama-cloud/glm-5.2") == get_pricing("glm-5.2")
        assert get_pricing("zai/glm-5.3-flash") == get_pricing("glm-5.3-flash")
        # DSH deepseek-official provider prefix collapses to the billable model.
        assert get_pricing("deepseek-official/deepseek-flash") == get_pricing("deepseek-v4-flash")
        assert get_pricing("deepseek-official/deepseek-v4.1-flash-expires-on-0910") == get_pricing("deepseek-v4-flash")

    def test_gemini_31_pro_alias(self):
        assert get_pricing("gemini-3.1-pro") == get_pricing("gemini-3.1-pro-preview")

    def test_new_model_aliases(self):
        assert get_pricing("qwen3.5:397b") == {"input": 0.6, "output": 3.6}
        assert get_pricing("qwen3.5:397b-cloud") == {"input": 0.6, "output": 3.6}
        assert get_pricing("minimax-m3:cloud") == get_pricing("minimax-m3")
        assert get_pricing("kimi-k2.6:cloud") == get_pricing("kimi-k2.6")

    def test_unknown_returns_none(self):
        assert get_pricing("unknown-model-xyz") is None
        assert get_pricing("") is None

    @pytest.mark.parametrize("model, expected", [
        ("gpt-6.1-terra", {"input": 1.0, "cached": 0.05, "cache_write": 1.25, "output": 5.0}),
        ("gpt-6.1-terra-fast", {"input": 2.0, "cached": 0.1, "cache_write": 2.5, "output": 10.0}),
        ("gemini-4-carbon", {"input": 2.0, "cached": 0.1, "output": 10.0}),
        ("antigravity-gemini-4-carbon-high", {"input": 2.0, "cached": 0.1, "output": 10.0}),
        ("claude-fable-5-2", {"input": 8.0, "cache_read": 0.2, "cache_write": 10.0, "cache_write_1h": 16.0, "output": 40.0}),
        ("claude-fable-5.2-thinking", {"input": 8.0, "cache_read": 0.2, "cache_write": 10.0, "cache_write_1h": 16.0, "output": 40.0}),
        ("claude-fable-5-2-fast", {"input": 16.0, "cache_read": 0.4, "cache_write": 20.0, "cache_write_1h": 32.0, "output": 80.0}),
        ("claude-fable-5.2-fast", {"input": 16.0, "cache_read": 0.4, "cache_write": 20.0, "cache_write_1h": 32.0, "output": 80.0}),
        ("claude-haiku-5-5", {"input": 0.1, "cache_read": 0.01, "cache_write": 0.125, "cache_write_1h": 0.2, "output": 0.5}),
        ("claude-haiku-5.5", {"input": 0.1, "cache_read": 0.01, "cache_write": 0.125, "cache_write_1h": 0.2, "output": 0.5}),
    ])
    def test_november_models_do_not_fall_through_to_legacy_prices(self, model, expected):
        assert get_pricing(model) == expected

    def test_internal_auto_review_remains_unpriced(self):
        # This is not a public model id; do not invent a rate or alias.
        assert get_pricing("codex-auto-review") is None


class TestCalcCost:
    def test_basic(self):
        p = {"input": 1.0, "output": 2.0}
        # 1M input + 1M output = 1 + 2 = $3
        assert abs(calc_cost(p, 1_000_000, 1_000_000) - 3.0) < 0.01

    def test_with_cached(self):
        p = {"input": 1.0, "cached": 0.1, "output": 2.0}
        # 500k non-cached input + 500k cached + 100k output
        cost = calc_cost(p, 1_000_000, 100_000, cached_tokens=500_000)
        expected = 0.5 * 1.0 + 0.5 * 0.1 + 0.1 * 2.0  # 0.5 + 0.05 + 0.2 = 0.75
        assert abs(cost - expected) < 0.01

    def test_codex_example(self):
        p = get_pricing("gpt-5.3-codex")
        # 1M input, 100k cached, 50k output
        cost = calc_cost(p, 1_000_000, 50_000, cached_tokens=100_000)
        expected = 0.9 * 1.75 + 0.1 * 0.175 + 0.05 * 14.0  # 1.575 + 0.0175 + 0.7 = 2.29
        assert abs(cost - expected) < 0.01

    def test_zero_pricing_returns_zero(self):
        assert calc_cost(None, 1_000_000, 1_000_000) == 0.0

    def test_with_cache_write_and_cache_read(self):
        p = {"input": 3.0, "cache_read": 0.3, "cache_write": 3.75, "cache_write_1h": 6.0, "output": 15.0}
        cost = calc_cost(
            p,
            input_tokens=300_000,
            output_tokens=100_000,
            cached_tokens=200_000,
            cache_write_tokens=50_000,
            cache_write_1h_tokens=25_000,
        )
        expected = (0.1 * 3.0) + (0.2 * 0.3) + (0.05 * 3.75) + (0.025 * 6.0) + (0.1 * 15.0)
        assert abs(cost - expected) < 0.01

    def test_gpt_5_6_cache_write_rate(self):
        p = get_pricing("gpt-5.6-sol")
        cost = calc_cost(p, input_tokens=0, cache_write_tokens=1_000_000)
        assert cost == 5.0


class TestCalcCostFromParts:
    """The canonical three-part split is the preferred entry point."""

    def test_parts_match_wrapper(self):
        p = get_pricing("glm-5.3-flash")
        # The three-part form takes non-cached and cached input separately;
        # the wrapper takes a cache-inclusive total. They must agree.
        parts = calc_cost_from_parts(p, input_non_cached=1_000_000, input_cached=1_000_000, output=100_000)
        wrapper = calc_cost(p, input_tokens=2_000_000, output_tokens=100_000, cached_tokens=1_000_000)
        assert parts == wrapper

    def test_non_cached_is_not_zeroed_by_negative_guard(self):
        # The bug class this API prevents: passing a non-cached count as a
        # cache-inclusive total made `non_cached = max(0, total - cached)`
        # collapse to 0 and silently drop the input cost.
        p = get_pricing("glm-5.3-flash")
        cost = calc_cost_from_parts(p, input_non_cached=1_000_000, input_cached=0, output=0)
        assert cost == 1_000_000 * 0.15 / 1_000_000

    def test_codex_ccusage_fields(self):
        # ccusage emits `inputTokens` (non-cached) + `cacheReadTokens`; mapping
        # them to the split bills cache instead of dropping it. Synthetic
        # numbers; the point is the field names, not the magnitudes.
        p = get_pricing("glm-5.3-flash")
        cost = calc_cost_from_parts(p, input_non_cached=1_000, input_cached=10_000, output=500)
        expected = 1_000 * 0.15 / 1e6 + 10_000 * 0.03 / 1e6 + 500 * 0.5 / 1e6
        assert abs(cost - expected) < 1e-12
        # If cache were silently ignored (billed at $0), the cost would drop.
        no_cache = calc_cost_from_parts(p, input_non_cached=1_000, input_cached=0, output=500)
        assert cost > no_cache

    def test_none_pricing_returns_zero(self):
        assert calc_cost_from_parts(None, input_non_cached=1_000_000) == 0.0

    @pytest.mark.parametrize("model, expected", [
        # Daily totals across short-context requests:
        # 100K non-cached + 1M cached + 10K output. Anthropic adds
        # 20K 5-minute cache writes and 10K 1-hour writes.
        ("gpt-6.1-terra", 0.2),
        ("gemini-4-carbon", 0.4),
        ("claude-fable-5-2", 1.76),
        ("claude-haiku-5-5", 0.0295),
        ("claude-sonnet-5-5", 0.49),
    ])
    def test_november_rates_cost_each_token_category(self, model, expected):
        cost = calc_cost_from_parts(
            get_pricing(model),
            input_non_cached=100_000,
            input_cached=1_000_000,
            output=10_000,
            cache_write=20_000 if model.startswith("claude-") else 0,
            cache_write_1h=10_000 if model.startswith("claude-") else 0,
        )
        assert cost == pytest.approx(expected)
