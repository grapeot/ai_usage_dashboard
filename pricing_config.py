"""
Model pricing config: lookup official API prices by model name, independent of source.
Reference: docs/rfc.md
Updated: 2026-11-16 (Hydrogen and local-provider pricing identity);
 2026-11-11 (Terra, Carbon, Fable 5.2, Haiku 5.5 and Sonnet cache rates);
 2026-10-08: GPT-6.1 Sol ultrafast added; 2026-10-04:
 GPT-6 Sol/Luna, GPT-6.1 Sol, GPT-6 Astra ultrafast, Claude Opus 5.5, Sonnet
 5.5 added; 2026-09 full pricing audit
 2026-09-15, evidence in workspace tmp/pricing_audit_20260915/;
 2026-09-24: OpenRouter Qwen3.8 27B rates, ollama-cloud / llamacpp / mtplx and
  zai/glm-5.3-flash gaps closed from a 30-day usage audit
"""
from functools import cache
import os
import re

from local_config import env_file_values
# model name -> official price ($/M tokens)
MODEL_PRICING = {
    # GPT-5.6 promotional pricing (at least through 2026-11-21); long context >272K doubles input.
    "gpt-5.6-sol": {"input": 4.0, "cached": 0.4, "cache_write": 5.0, "output": 20.0},
    "gpt-5.6-terra": {"input": 2.0, "cached": 0.2, "cache_write": 2.5, "output": 12.0},
    "gpt-5.6-luna": {"input": 0.2, "cached": 0.02, "cache_write": 0.25, "output": 1.2},
    # GPT-6 Astra (standard); fast = 2x, ultrafast = 6x (OpenAI pricing page).
    "gpt-6-astra": {"input": 10.0, "cached": 1.0, "cache_write": 12.5, "output": 50.0},
    "gpt-6-astra-ultrafast": {"input": 60.0, "cached": 6.0, "cache_write": 75.0, "output": 300.0},
    # GPT-6 Sol / Luna (2026-09-22, 50% below GPT-5.6 promo): Sol $2/$0.20/$10,
    # Luna $0.10/$0.01/$0.50. Cache writes billed at 1.25x uncached input.
    "gpt-6-sol": {"input": 2.0, "cached": 0.2, "cache_write": 2.5, "output": 10.0},
    "gpt-6-luna": {"input": 0.1, "cached": 0.01, "cache_write": 0.125, "output": 0.5},
    # GPT-6.1 Sol (2026-09-29): $2/$10 like Sol, cached input halved to $0.10.
    "gpt-6.1-sol": {"input": 2.0, "cached": 0.1, "cache_write": 2.5, "output": 10.0},
    # Standard rates, 30-minute cache writes (verified 2026-11-11):
    # https://developers.openai.com/api/docs/models/gpt-6.1-terra
    "gpt-6.1-terra": {"input": 1.0, "cached": 0.05, "cache_write": 1.25, "output": 5.0},
    # GPT-6.1 Sol Ultrafast (2026-10-08 rollout; official Ultrafast pricing
    # table: $12/M input, $0.60 cached, $15 cache writes, $60/M output,
    # short context). Community announcement frames $12/$60 as "just 1.2x
    # the cost of Astra", i.e. Astra standard $10/$50, not Astra ultrafast
    # $60/$300. Explicit entry wins over the generic gpt-*-ultrafast 6x
    # fallback, which currently coincides.
    "gpt-6.1-sol-ultrafast": {"input": 12.0, "cached": 0.6, "cache_write": 15.0, "output": 60.0},
    "gpt-5.5": {"input": 5.0, "cached": 0.5, "output": 30.0},
    "gpt-5.4": {"input": 2.5, "cached": 0.25, "output": 15.0},
    "gpt-5.4-mini": {"input": 0.75, "cached": 0.075, "output": 4.5},
    # Fast mode is a service tier, not a model; OpenAI publishes no separate
    # gpt-5.4-mini-fast price. Kept as alias of the standard rate.
    "gpt-5.4-mini-fast": {"input": 0.75, "cached": 0.075, "output": 4.5},
    "gpt-5.2": {"input": 1.75, "cached": 0.175, "output": 14.0},
    "gpt-5.2-codex": {"input": 1.75, "cached": 0.175, "output": 14.0},
    "gpt-5.3-codex": {"input": 1.75, "cached": 0.175, "output": 14.0},
    # xAI pricing (verified via /v1/language-models, 2026-09-21): the current
    # Text API table lists grok-4.6 and grok-4.7, both at $2/$0.50/$6
    # (short-context <200k); fast tier bills 2x. grok-4.5 / grok-4.3 /
    # grok-build-0.1 / grok-4.20 also remain. Keep 4.6 as its own key: historical
    # sessions carry the grok-4.6 model id and must price at the real 4.6 rate,
    # not fall through to the grok-4.3 legacy bucket.
    # grok-4 and grok-4-1-fast slugs were retired 2026-05-15 and bill at
    # grok-4.3 rates; kept here with grok-4.3 prices for cost estimation.
    "grok-4.3": {"input": 1.25, "cached": 0.125, "output": 2.5},
    # xAI docs / Cursor: base grok-4.5 = $2/$6; cached input $0.30 per models.md.
    "grok-4.5": {"input": 2.0, "cached": 0.3, "output": 6.0},
    # Cursor Fast variant for Grok 4.5 ($4/$1/$18 per Cursor docs).
    "grok-4.5-fast": {"input": 4.0, "cached": 1.0, "output": 18.0},
    # Grok 4.6: $2/$0.50/$6; still billable and used by historical sessions.
    "grok-4.6": {"input": 2.0, "cached": 0.5, "output": 6.0},
    # Cursor Fast variant for Grok 4.6 ($4/$1/$12).
    "grok-4.6-fast": {"input": 4.0, "cached": 1.0, "output": 12.0},
    # Grok 4.7 (current release 2026-09): same rates as 4.6, $2/$0.50/$6.
    "grok-4.7": {"input": 2.0, "cached": 0.5, "output": 6.0},
    # Cursor Fast variant for Grok 4.7 ($4/$1/$12).
    "grok-4.7-fast": {"input": 4.0, "cached": 1.0, "output": 12.0},
    # Retired slugs (May 15, 2026) redirected to grok-4.3 billing; keep the
    # redirected prices so legacy session ids still estimate correctly.
    "grok-4": {"input": 1.25, "cached": 0.125, "output": 2.5},
    "grok-4-1-fast": {"input": 1.25, "cached": 0.125, "output": 2.5},
    "grok-code-fast-1": {"input": 1.0, "cached": 0.2, "output": 2.0},
    "glm-5.1": {"input": 1.4, "cached": 0.26, "output": 4.4},
    # Z.ai official pricing page: GLM-5.2 matches GLM-5.1 list rates.
    "glm-5.2": {"input": 1.4, "cached": 0.26, "output": 4.4},
    # Z.ai API pricing (Aug 18, 2026): unchanged from GLM-5.2.
    "glm-5.3": {"input": 1.4, "cached": 0.26, "output": 4.4},
    # GLM-5.3-Flash list rates: https://docs.z.ai/guides/overview/pricing
    "glm-5.3-flash": {"input": 0.15, "cached": 0.03, "output": 0.5},
    # https://ollama.com/library/glm-5.4 and https://docs.z.ai/guides/overview/pricing
    "glm-5.4": {"input": 1.4, "cached": 0.26, "output": 4.4},
    "glm-5": {"input": 1.0, "cached": 0.2, "output": 3.2},
    "glm-5-turbo": {"input": 1.2, "cached": 0.24, "output": 4.0},
    "glm-5-code": {"input": 1.2, "cached": 0.3, "output": 5.0},
    "claude-sonnet-4.6": {"input": 3.0, "cache_read": 0.3, "cache_write": 3.75, "cache_write_1h": 6.0, "output": 15.0},
    # Anthropic Sonnet 5: $2/$10 launch price is now the long-term standard price.
    "claude-sonnet-5": {"input": 2.0, "cache_read": 0.2, "cache_write": 2.5, "cache_write_1h": 4.0, "output": 10.0},
    # Current Anthropic rates (verified 2026-11-11): Sonnet 5.5 cache hits
    # cost 5% of input, not Sonnet 5's 10%.
    # https://platform.claude.com/docs/en/about-claude/pricing
    "claude-sonnet-5-5": {"input": 2.0, "cache_read": 0.1, "cache_write": 2.5, "cache_write_1h": 4.0, "output": 10.0},
    "claude-opus-4.6": {"input": 5.0, "cache_read": 0.5, "cache_write": 6.25, "cache_write_1h": 10.0, "output": 25.0},
    # Fast mode is a request parameter (speed:"fast"), not a model id; Opus 5/4.8
    # fast rate is 2x standard: $10/$50 (docs.claude.com fast-mode page).
    "claude-opus-fast": {"input": 10.0, "cache_read": 1.0, "cache_write": 12.5, "cache_write_1h": 20.0, "output": 50.0},
    "claude-opus-5": {"input": 5.0, "cache_read": 0.5, "cache_write": 6.25, "cache_write_1h": 10.0, "output": 25.0},
    # Opus 5.5 (2026-09-22): 20% below Opus 5; $4/$20, cache read down 60% to $0.20.
    "claude-opus-5-5": {"input": 4.0, "cache_read": 0.2, "cache_write": 5.0, "cache_write_1h": 8.0, "output": 20.0},
    # Cursor Composer 2.5 (Cursor official blog): no published cache discount.
    # Standard $0.50/$2.50; Fast $3.00/$15.00.
    "cursor-composer-2.5": {"input": 0.5, "output": 2.5},
    "cursor-composer-2.5-fast": {"input": 3.0, "output": 15.0},
    "claude-fable-5": {"input": 10.0, "cache_read": 1.0, "cache_write": 12.5, "cache_write_1h": 20.0, "output": 50.0},
    # Fable 5.1 cache hit drops to 0.025x base input ($0.25).
    "claude-fable-5-1": {"input": 10.0, "cache_read": 0.25, "cache_write": 12.5, "cache_write_1h": 20.0, "output": 50.0},
    # Fable 5.2: $8/$40 and 2.5% cache reads. Match before legacy Fable.
    # https://platform.claude.com/docs/en/about-claude/pricing
    "claude-fable-5-2": {"input": 8.0, "cache_read": 0.2, "cache_write": 10.0, "cache_write_1h": 16.0, "output": 40.0},
    "claude-fable-5-2-fast": {"input": 16.0, "cache_read": 0.4, "cache_write": 20.0, "cache_write_1h": 32.0, "output": 80.0},
    "claude-haiku-4.5": {"input": 1.0, "cache_read": 0.1, "cache_write": 1.25, "cache_write_1h": 2.0, "output": 5.0},
    # Haiku 5.5 short-context reference rates (prompts <=100K tokens).
    # As with the other static reference prices, long-context premiums are
    # not inferred from per-day aggregates.
    # https://platform.claude.com/docs/en/about-claude/pricing
    "claude-haiku-5-5": {"input": 0.1, "cache_read": 0.01, "cache_write": 0.125, "cache_write_1h": 0.2, "output": 0.5},
    "gemini-3-flash": {"input": 0.5, "output": 3.0},
    "gemini-3-flash-preview": {"input": 0.5, "output": 3.0},
    "antigravity-gemini-3-flash": {"input": 0.5, "output": 3.0},
    # Google Gemini API / Vertex: intro Standard rates through 2026-12-31;
    # 3.8 / 3.7 share the same intro price, 3.5 is the older non-promo tier.
    "gemini-3.6-flash": {"input": 0.75, "cached": 0.075, "output": 3.75},
    "gemini-3.8-flash": {"input": 0.75, "cached": 0.075, "output": 3.75},
    "gemini-3.7-flash": {"input": 0.75, "cached": 0.075, "output": 3.75},
    "gemini-3.5-flash": {"input": 1.5, "cached": 0.15, "output": 9.0},
    # Gemini 4 Argon intro Standard rates through 2026-11-30
    # (ai.google.dev/gemini-api/docs/pricing): $2 / $0.10 cached / $10.
    # From 2026-12-01 the published rates are $4 / $0.20 / $20.
    "gemini-4-argon": {"input": 2.0, "cached": 0.10, "output": 10.0},
    # Carbon shares Argon's Standard intro rates through 2026-11-30.
    # https://ai.google.dev/gemini-api/docs/pricing#gemini-4-carbon
    "gemini-4-carbon": {"input": 2.0, "cached": 0.10, "output": 10.0},
    # Standard rates, including implicit cache hits (verified 2026-11-16).
    # https://ai.google.dev/gemini-api/docs/pricing#gemini-4-hydrogen
    "gemini-4-hydrogen": {"input": 1.5, "cached": 0.075, "output": 7.5},
    # Gemini Developer API Standard rates, with implicit caching and thinking billed as output.
    # https://ai.google.dev/gemini-api/docs/pricing#gemini-4-neon
    "gemini-4-neon": {"input": 3.0, "cached": 0.15, "output": 15.0},
    "gemini-3-pro": {"input": 2.0, "output": 12.0},
    "gemini-3.1-pro-preview": {"input": 2.0, "output": 12.0},
    # DeepSeek peak/off-peak dual-track pricing (effective 2026-08-16): cost
    # estimates use the off-peak (conservative-low) column. deepseek-v4-pro
    # requests have been routed to V4.1 Flash at flash rates since 2026-09-14.
    "deepseek-v4-flash": {"input": 0.22, "cached": 0.007, "output": 0.66},
    "deepseek-v4-pro": {"input": 0.22, "cached": 0.007, "output": 0.66},
    "deepseek-chat": {"input": 0.22, "cached": 0.007, "output": 0.66},
    "deepseek-reasoner": {"input": 0.22, "cached": 0.007, "output": 0.66},
    "grok-build-0.1": {"input": 1.0, "cached": 0.2, "output": 2.0},
    # Moonshot Kimi (2026-10-23, models.dev catalog + Kimi API pricing page).
    # K3.1 Pro launched at $2/$10, 33% below K3's $3/$15; K3.1 Pro Highspeed
    # is the same model served faster at exactly 2x input/output, cache read
    # unchanged. K2.7 Code Highspeed doubles all three rates per the catalog.
    # kimi-for-coding (K2.8 Preview, coding-plan only) has no published
    # per-token price and is intentionally left unpriced.
    "kimi-k3": {"input": 3.0, "cached": 0.3, "cache_write": 3.0, "output": 15.0},
    "kimi-k3.1-pro": {"input": 2.0, "cached": 0.2, "cache_write": 2.0, "output": 10.0},
    "kimi-k3.1-pro-highspeed": {"input": 4.0, "cached": 0.2, "cache_write": 4.0, "output": 20.0},
    "kimi-k2.7-code": {"input": 1.0, "cached": 0.2, "output": 4.0},
    "kimi-k2.7-code-highspeed": {"input": 2.0, "cached": 0.4, "output": 8.0},
    "kimi-k2.6": {"input": 0.95, "cached": 0.16, "output": 4.0},
    "minimax-m3": {"input": 0.3, "cached": 0.06, "output": 1.2},
    # Alibaba Model Studio international (Singapore) rates.
    "qwen3.5-397b-a17b": {"input": 0.6, "output": 3.6},
    "qwen3.8-27b": {"input": 0.5, "output": 3.0},
    # OpenRouter rates for Qwen3.8 27B (verified via openrouter.ai/api/v1/models,
    # 2026-09-24): input $0.42/M, cached input $0.085/M, output $3.00/M.
    "qwen/qwen3.8-27b": {"input": 0.42, "cached": 0.085, "output": 3.0},
    "local-free": {"input": 0.0, "cached": 0.0, "output": 0.0},
}

# modelID variants -> canonical model names
MODEL_ALIASES = {
    "antigravity-gemini-3-flash": "gemini-3-flash",
    "deepseek-chat": "deepseek-v4-flash",
    "deepseek-reasoner": "deepseek-v4-flash",
    # Retired xAI slugs (May 15, 2026) now bill at grok-4.3 rates.
    "grok-4-1-fast-reasoning": "grok-4.3",
    "grok-4-1-fast-non-reasoning": "grok-4.3",
    "grok-4.20-experimental-beta-0304-non-reasoning": "grok-4.3",
    "xai/grok-4.5": "grok-4.5",
    "x-ai/grok-4.5": "grok-4.5",
    "grok-4.5-fast-reasoning": "grok-4.5-fast",
    "grok-4.5-fast-non-reasoning": "grok-4.5-fast",
    "xai/grok-4.6": "grok-4.6",
    "x-ai/grok-4.6": "grok-4.6",
    "cursor-grok-4.6-high": "grok-4.6",
    "cursor-grok-4.6": "grok-4.6",
    "grok-4.6-fast-reasoning": "grok-4.6-fast",
    "grok-4.6-fast-non-reasoning": "grok-4.6-fast",
    "xai/grok-4.7": "grok-4.7",
    "x-ai/grok-4.7": "grok-4.7",
    "cursor-grok-4.7-high": "grok-4.7",
    "cursor-grok-4.7": "grok-4.7",
    "grok-4.7-fast-reasoning": "grok-4.7-fast",
    "grok-4.7-fast-non-reasoning": "grok-4.7-fast",
    "antigravity-gemini-3-pro": "gemini-3.1-pro-preview",
    # Cursor labels Gemini 3.1 Pro without the -preview suffix.
    "gemini-3.1-pro": "gemini-3.1-pro-preview",
    "qwen3.5:397b": "qwen3.5-397b-a17b",
    "qwen3.5:397b-cloud": "qwen3.5-397b-a17b",
    "qwen3.5-397b": "qwen3.5-397b-a17b",
    # OpenRouter free variant of Qwen3.8 27B bills $0.
    "qwen/qwen3.8-27b:free": "local-free",
    # Kimi For Coding plan (kimi-code-plan-cn/global) uses bare model ids.
    # kimi-for-coding itself is K2.8 Preview (no published rate); its highspeed
    # variant is canonically kimi-k2.7-code-highspeed per models.dev.
    "kimi-for-coding-highspeed": "kimi-k2.7-code-highspeed",
    "k3": "kimi-k3",
    "k3-256k": "kimi-k3",
    "k3.1-pro": "kimi-k3.1-pro",
    "k3.1-pro-highspeed": "kimi-k3.1-pro-highspeed",
    # DSH routes Z.ai GLM 5.3 through its own client; same published rates.
    "zai/glm-5.3": "glm-5.3",
    "zai/glm-5.2": "glm-5.2",
    "zai/glm-5.3-flash": "glm-5.3-flash",
    "zai/glm-5.4": "glm-5.4",
    "glm-5.4:cloud": "glm-5.4",
}

Pricing = dict[str, float]


LOCAL_PROVIDERS = frozenset({"lmstudio", "llamacpp", "mtplx", "qwen38"})
LOCAL_PROVIDERS_ENV = "AI_USAGE_LOCAL_PROVIDERS"
# Exact runtime IDs with a published API equivalent. Keep the local route in
# usage breakdowns, but use the hosted reference rate in estimated cost.
LOCAL_API_EQUIVALENTS = {"glm_5.3_flash": "glm-5.3-flash"}


@cache
def _local_provider_file_value() -> str:
    # Read once per process; pricing runs on every usage record.
    return dict(env_file_values()).get(LOCAL_PROVIDERS_ENV, "")


@cache
def _configured_local_providers(value: str) -> frozenset[str]:
    return frozenset(part for item in value.split(",") if (part := item.strip().lower()))


def _is_local_provider(provider: str) -> bool:
    if not provider:
        return False
    if provider in LOCAL_PROVIDERS:
        return True
    value = os.environ.get(LOCAL_PROVIDERS_ENV)
    if value is None:
        value = _local_provider_file_value()
    return provider in _configured_local_providers(value)


def pricing_model_id(provider_id: str, model_id: str) -> str:
    """Keep local routing identity when reducing usage to per-model totals."""
    provider = (provider_id or "").lower().strip()
    if _is_local_provider(provider) and not model_id.lower().startswith(provider + "/"):
        return f"{provider}/{model_id}"
    return model_id


def get_pricing(model_id: str, provider_id: str = "") -> Pricing | None:
    """Look up pricing by model_id with alias support. Returns {input, cached?, output} or None."""
    model_lower = pricing_model_id(provider_id, model_id or "").lower().strip()
    if not model_lower:
        return None
    prefix, separator, model = model_lower.partition("/")
    is_local = separator and _is_local_provider(prefix)
    if not separator or is_local:
        equivalent = LOCAL_API_EQUIVALENTS.get(model if is_local else model_lower)
        if equivalent:
            return MODEL_PRICING[equivalent].copy()
    if is_local:
        return MODEL_PRICING["local-free"].copy()
    # Strip common provider prefixes from OpenRouter / OpenCode-style ids.
    # ollama-cloud serves third-party models (Z.ai, DeepSeek, ...) at their
    # official rates, so the bare model id prices correctly. Loop so ids like
    # "deepseek-official/deepseek-flash" and "qwen38/RadixArk/Qwen3.8-27B-NVFP4"
    # collapse to the billable model name.
    while "/" in model_lower:
        prefix, remainder = model_lower.split("/", 1)
        if prefix in {"xai", "x-ai", "openrouter", "opencode", "ollama-cloud", "deepseek-official", "moonshotai", "moonshotai-cn", "kimi-code-plan-cn", "kimi-code-plan-global"} and remainder:
            model_lower = remainder
            continue
        break
    # direct match
    if model_lower in MODEL_PRICING:
        return MODEL_PRICING[model_lower].copy()
    # alias mapping
    if model_lower in MODEL_ALIASES:
        canonical = MODEL_ALIASES[model_lower]
        return MODEL_PRICING.get(canonical, {}).copy()
    if (model_id or "").lower().strip() in MODEL_ALIASES:
        canonical = MODEL_ALIASES[(model_id or "").lower().strip()]
        return MODEL_PRICING.get(canonical, {}).copy()
    # OpenAI Fast mode (service_tier=priority/fast) is billed at 2x standard
    # rates; usage records surface it as a "-fast" suffix on the model id.
    # -pro / -low / -medium / -high suffixes are reasoning parameters, not
    # separate billing models, so they price at the base model rate.
    if model_lower.startswith("gpt-"):
        base = re.sub(r"-(fast|ultrafast|pro|low|medium|high)$", "", model_lower)
        if base != model_lower:
            base_pricing = MODEL_PRICING.get(base)
            if base_pricing:
                if model_lower.endswith("-ultrafast"):
                    return {k: v * 6.0 for k, v in base_pricing.items()}
                if model_lower.endswith("-fast"):
                    return {k: v * 2.0 for k, v in base_pricing.items()}
                return base_pricing.copy()
    # partial match: antigravity-gemini-* -> gemini-*
    if "antigravity-" in model_lower:
        base = model_lower.replace("antigravity-", "")
        if base in MODEL_PRICING:
            return MODEL_PRICING[base].copy()
        if "gemini-3-flash" in model_lower:
            return MODEL_PRICING["gemini-3-flash"].copy()
        if "gemini-3-pro" in model_lower:
            return MODEL_PRICING["gemini-3-pro"].copy()
    # Claude variants
    if "opus" in model_lower and "claude" in model_lower:
        # Opus 5.5 is its own (cheaper) tier; Opus 5 / 4.8 / 4.6 share $5/$25.
        # Fast mode (request parameter) bills at 2x standard.
        if "fast" in model_lower:
            return MODEL_PRICING["claude-opus-fast"].copy()
        if "5-5" in model_lower or "5.5" in model_lower:
            return MODEL_PRICING["claude-opus-5-5"].copy()
        return MODEL_PRICING["claude-opus-5"].copy()
    if "fable" in model_lower and "claude" in model_lower:
        if "5-2" in model_lower or "5.2" in model_lower:
            key = "claude-fable-5-2-fast" if "fast" in model_lower else "claude-fable-5-2"
            return MODEL_PRICING[key].copy()
        if "5-1" in model_lower or "5.1" in model_lower:
            return MODEL_PRICING["claude-fable-5-1"].copy()
        return MODEL_PRICING["claude-fable-5"].copy()
    if "sonnet" in model_lower and "claude" in model_lower:
        if "sonnet-5-5" in model_lower or "sonnet-5.5" in model_lower:
            return MODEL_PRICING["claude-sonnet-5-5"].copy()
        if "sonnet-5" in model_lower:
            return MODEL_PRICING["claude-sonnet-5"].copy()
        return MODEL_PRICING["claude-sonnet-4.6"].copy()
    if "haiku" in model_lower and "claude" in model_lower:
        if "5-5" in model_lower or "5.5" in model_lower:
            return MODEL_PRICING["claude-haiku-5-5"].copy()
        return MODEL_PRICING["claude-haiku-4.5"].copy()
    if model_lower.startswith("grok-4.20"):
        return MODEL_PRICING["grok-4.3"].copy()
    if model_lower.startswith("grok-code-fast-1"):
        return MODEL_PRICING["grok-code-fast-1"].copy()
    if model_lower.startswith("grok-build-0.1"):
        return MODEL_PRICING["grok-build-0.1"].copy()
    if model_lower.startswith("grok-4-1-fast"):
        return MODEL_PRICING["grok-4.3"].copy()
    if "grok-4.7" in model_lower and "fast" in model_lower:
        return MODEL_PRICING["grok-4.7-fast"].copy()
    if "grok-4.7" in model_lower:
        return MODEL_PRICING["grok-4.7"].copy()
    if "grok-4.6" in model_lower and "fast" in model_lower:
        return MODEL_PRICING["grok-4.6-fast"].copy()
    if "grok-4.6" in model_lower:
        return MODEL_PRICING["grok-4.6"].copy()
    if "grok-4.5" in model_lower and "fast" in model_lower:
        return MODEL_PRICING["grok-4.5-fast"].copy()
    if model_lower.startswith("grok-4.5") or model_lower == "grok-4.5":
        return MODEL_PRICING["grok-4.5"].copy()
    if model_lower.startswith("grok-4.3"):
        return MODEL_PRICING["grok-4.3"].copy()
    if model_lower.startswith("grok-4"):
        return MODEL_PRICING["grok-4.3"].copy()
    if model_lower.startswith("glm-5.3-flash"):
        return MODEL_PRICING["glm-5.3-flash"].copy()
    if model_lower.startswith("glm-5.2") or model_lower == "glm-5.2":
        return MODEL_PRICING["glm-5.2"].copy()
    if "gemini-4-argon" in model_lower:
        return MODEL_PRICING["gemini-4-argon"].copy()
    if "gemini-4-carbon" in model_lower:
        return MODEL_PRICING["gemini-4-carbon"].copy()
    if "gemini-4-hydrogen" in model_lower:
        return MODEL_PRICING["gemini-4-hydrogen"].copy()
    if "gemini-4-neon" in model_lower:
        return MODEL_PRICING["gemini-4-neon"].copy()
    if "gemini-3.8-flash" in model_lower:
        return MODEL_PRICING["gemini-3.8-flash"].copy()
    if "gemini-3.7-flash" in model_lower:
        return MODEL_PRICING["gemini-3.7-flash"].copy()
    if "gemini-3.5-flash" in model_lower:
        return MODEL_PRICING["gemini-3.5-flash"].copy()
    if "gemini-3.6-flash" in model_lower:
        return MODEL_PRICING["gemini-3.6-flash"].copy()
    # Local inference runtimes (LM Studio, llama.cpp, MTPLX packs) bill $0.
    # NVFP4 local quantized builds (e.g. RadixArk/Qwen3.8-27B-NVFP4) are local too.
    if (
        model_lower.startswith("lmstudio/")
        or model_lower.startswith("llamacpp/")
        or model_lower.startswith("mtplx/")
        or model_lower.startswith("qwen38/")
        or "-mlx" in model_lower
        or "-nvfp4" in model_lower
    ):
        return MODEL_PRICING["local-free"].copy()
    if model_lower.startswith("deepseek-v4-flash"):
        return MODEL_PRICING["deepseek-v4-flash"].copy()
    if model_lower.startswith("deepseek-v4-pro"):
        return MODEL_PRICING["deepseek-v4-pro"].copy()
    if model_lower.startswith("deepseek-chat"):
        return MODEL_PRICING["deepseek-v4-flash"].copy()
    if model_lower.startswith("deepseek-reasoner"):
        return MODEL_PRICING["deepseek-v4-flash"].copy()
    if model_lower.startswith("deepseek-"):
        return MODEL_PRICING["deepseek-v4-flash"].copy()
    # Kimi Code evaluation-preview ids carry a coding- prefix on the same models.
    if model_lower.startswith("coding-kimi-"):
        model_lower = model_lower[len("coding-"):]
    # Highspeed must match before the base id it prefixes.
    if model_lower.startswith("kimi-k3.1-pro-highspeed"):
        return MODEL_PRICING["kimi-k3.1-pro-highspeed"].copy()
    if model_lower.startswith("kimi-k3.1-pro"):
        return MODEL_PRICING["kimi-k3.1-pro"].copy()
    if model_lower.startswith("kimi-k3"):
        return MODEL_PRICING["kimi-k3"].copy()
    if model_lower.startswith("kimi-k2.7-code-highspeed"):
        return MODEL_PRICING["kimi-k2.7-code-highspeed"].copy()
    if model_lower.startswith("kimi-k2.7-code"):
        return MODEL_PRICING["kimi-k2.7-code"].copy()
    if model_lower.startswith("kimi-k2.6"):
        return MODEL_PRICING["kimi-k2.6"].copy()
    if model_lower.startswith("minimax-m3"):
        return MODEL_PRICING["minimax-m3"].copy()
    if model_lower.startswith("qwen3.5:397b") or model_lower.startswith("qwen3.5-397b"):
        return MODEL_PRICING["qwen3.5-397b-a17b"].copy()
    if model_lower.startswith("qwen3.8-27b") or model_lower.startswith("qwen-3.8-27b"):
        return MODEL_PRICING["qwen3.8-27b"].copy()
    # Cursor Composer 2.5 variants (hosted-only; no public cache discount).
    if "composer-2.5" in model_lower:
        if "fast" in model_lower:
            return MODEL_PRICING["cursor-composer-2.5-fast"].copy()
        return MODEL_PRICING["cursor-composer-2.5"].copy()
    return None


def calc_cost_from_parts(
    pricing: Pricing | None,
    *,
    input_non_cached: int = 0,
    input_cached: int = 0,
    output: int = 0,
    cache_write: int = 0,
    cache_write_1h: int = 0,
) -> float:
    """Calculate cost from the canonical three-part token split.

    The three parts every usage record must carry are non-cached input, cached
    input, and output; Anthropic models add cache-write. Taking them explicitly
    (rather than a single "total input" that the caller has to pre-add cache
    into) removes the convention that callers could get wrong: a caller passing
    a non-cached count as a total would silently zero out its input cost.

    This is the preferred entry point; ``calc_cost`` remains as a
    backward-compatible wrapper for callers that still hold a cache-inclusive
    input total.
    """
    if not pricing:
        return 0.0
    inp = pricing.get("input", 0) or 0
    out = pricing.get("output", 0) or 0
    cached_rate = pricing.get("cache_read")
    if cached_rate is None:
        cached_rate = pricing.get("cached")
    if cached_rate is None:
        cached_rate = inp * 0.1
    cache_write_rate = pricing.get("cache_write")
    if cache_write_rate is None:
        cache_write_rate = inp * 1.25
    cache_write_1h_rate = pricing.get("cache_write_1h")
    if cache_write_1h_rate is None:
        cache_write_1h_rate = inp * 2.0
    return (
        input_non_cached * inp / 1_000_000
        + input_cached * cached_rate / 1_000_000
        + cache_write * cache_write_rate / 1_000_000
        + cache_write_1h * cache_write_1h_rate / 1_000_000
        + output * out / 1_000_000
    )


def calc_cost(
    pricing: Pricing | None,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cached_tokens: int = 0,
    cache_write_tokens: int = 0,
    cache_write_1h_tokens: int = 0,
) -> float:
    """Calculate cost in USD from a cache-inclusive input total.

    ``input_tokens`` is the TOTAL input (cached + non-cached); the cached part
    is subtracted out and billed at the cache rate. New code should prefer
    ``calc_cost_from_parts`` and pass the split explicitly.
    """
    non_cached = max(0, input_tokens - cached_tokens)
    return calc_cost_from_parts(
        pricing,
        input_non_cached=non_cached,
        input_cached=cached_tokens,
        output=output_tokens,
        cache_write=cache_write_tokens,
        cache_write_1h=cache_write_1h_tokens,
    )
