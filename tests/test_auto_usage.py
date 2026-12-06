import sys
import json
import sqlite3
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from auto_usage import (
    CodexTurnEvent,
    OpencodeTurnMessage,
    build_eink_dashboard_payload,
    build_codex_turn_intervals,
    build_opencode_turn_intervals,
    calc_claude_code_cost,
    calc_codex_cost,
    classify_dsh_bucket,
    classify_model_bucket,
    classify_opencode_bucket,
    compute_daily_ai_active_seconds,
    date_to_epoch_ms,
    export_claude_code_quota,
    export_codex_quota,
    export_cursor,
    export_cursor_quota,
    export_ollama_quota,
    format_glm_quota_block,
    format_quotas_block,
    generate_dashboard,
    glm_quota_to_unified,
    is_ollama_signin_page,
    load_claude_code,
    load_claude_code_detailed,
    load_codex,
    load_codex_quota,
    load_cursor,
    load_cursor_quota,
    load_glm_quota,
    load_ollama_quota,
    load_opencode,
    load_opencode_detailed,
    load_opencode_from_db,
    load_opencode_turn_intervals,
    merge_daily_tokens,
    merge_intervals,
    normalize_codex_rate_limits,
    normalize_cursor_quota,
    normalize_glm_quota,
    normalize_ollama_quota,
    parse_ccusage_daily_date,
    split_interval_by_day,
)

from pricing_config import get_pricing


def test_classify_opencode_bucket_anthropic_provider():
    assert classify_opencode_bucket('anthropic', 'claude-opus-4-6') == 'anthropic'


def test_classify_opencode_bucket_poe_anthropic_model_maps_to_anthropic():
    assert classify_opencode_bucket('poe', 'anthropic/claude-sonnet-4.6') == 'anthropic'


def test_classify_opencode_bucket_google_provider_maps_to_gemini():
    assert classify_opencode_bucket('google', 'antigravity-gemini-3-flash') == 'gemini'


def test_classify_opencode_bucket_gemini_provider_maps_to_gemini():
    assert classify_opencode_bucket('google', 'gemini-3.1-pro-preview') == 'gemini'


def test_classify_opencode_bucket_gemini_model_maps_to_gemini():
    assert classify_opencode_bucket('custom-provider', 'gemini-3-flash-preview') == 'gemini'


def test_classify_opencode_bucket_deepseek_provider_maps_to_deepseek():
    assert classify_opencode_bucket('deepseek', 'deepseek-chat') == 'deepseek'


def test_classify_opencode_bucket_deepseek_model_maps_to_deepseek():
    assert classify_opencode_bucket('custom-provider', 'deepseek-v4-flash') == 'deepseek'


def test_classify_opencode_bucket_deepseek_v4_pro_model_maps_to_deepseek():
    assert classify_opencode_bucket('ollama-cloud', 'deepseek-v4-pro') == 'deepseek'


def test_classify_opencode_bucket_poe_deepseek_model_maps_to_deepseek():
    assert classify_opencode_bucket('poe', 'deepseek/deepseek-chat') == 'deepseek'


def test_classify_opencode_bucket_openai_provider_maps_to_gpt_opencode():
    assert classify_opencode_bucket('openai', 'gpt-5.4') == 'gpt_opencode'


def test_classify_opencode_bucket_gpt_model_maps_to_gpt_opencode():
    assert classify_opencode_bucket('custom-provider', 'gpt-5.3-codex') == 'gpt_opencode'


def test_classify_opencode_bucket_xai_provider_maps_to_grok():
    assert classify_opencode_bucket('xai', 'custom-model') == 'grok'


def test_classify_opencode_bucket_poe_google_model_maps_to_gemini():
    assert classify_opencode_bucket('poe', 'google/gemini-3.1-pro-preview') == 'gemini'


def test_classify_opencode_bucket_poe_xai_model_maps_to_grok():
    assert classify_opencode_bucket('poe', 'xai/grok-4.20-experimental-beta-0304-non-reasoning') == 'grok'


def test_classify_opencode_bucket_grok_model_maps_to_grok():
    assert classify_opencode_bucket('custom-provider', 'grok-4.20-experimental-beta-0304-non-reasoning') == 'grok'


def test_classify_opencode_bucket_grok_45_maps_to_grok():
    assert classify_opencode_bucket('xai', 'grok-4.5') == 'grok'


def test_classify_opencode_bucket_qwen_provider_maps_to_qwen():
    assert classify_opencode_bucket('qwen38', 'qwen3.8-27b') == 'qwen'


def test_classify_opencode_bucket_moonshot_provider_maps_to_kimi():
    assert classify_opencode_bucket('moonshotai-cn', 'kimi-k3.1-pro') == 'kimi'
    assert classify_opencode_bucket('moonshotai', 'kimi-k3.1-pro-highspeed') == 'kimi'


def test_classify_opencode_bucket_kimi_coding_plan_maps_to_kimi():
    # Kimi For Coding uses bare model ids (k3.1-pro, kimi-for-coding).
    assert classify_opencode_bucket('kimi-code-plan-cn', 'k3.1-pro') == 'kimi'
    assert classify_opencode_bucket('kimi-code-plan-global', 'kimi-for-coding') == 'kimi'


def test_classify_model_bucket_kimi_by_model_identity():
    assert classify_model_bucket('other', 'kimi-k3') == 'kimi'


def test_classify_dsh_bucket_kimi_maps_to_kimi():
    assert classify_dsh_bucket('moonshotai-cn/kimi-k3.1-pro') == 'kimi'


def test_classify_opencode_bucket_qwen_model_maps_to_qwen():
    assert classify_opencode_bucket('local', 'qwen-122b') == 'qwen'


def test_classify_opencode_bucket_ollama_cloud_qwen_model_maps_to_qwen():
    assert classify_opencode_bucket('ollama-cloud', 'qwen3.5:397b') == 'qwen'


def test_classify_opencode_bucket_zai_glm_maps_to_glm_opencode():
    # zai-coding-plan GLM is local usage now (cloud usage API retired).
    assert classify_opencode_bucket('zai-coding-plan', 'glm-5') == 'glm_opencode'
    assert classify_opencode_bucket('zai-coding-plan', 'glm-5.3') == 'glm_opencode'


def test_classify_opencode_bucket_ollama_cloud_glm_model_maps_to_glm_opencode():
    assert classify_opencode_bucket('ollama-cloud', 'glm-5.2') == 'glm_opencode'


def test_classify_opencode_bucket_custom_provider_glm_model_maps_to_glm_opencode():
    assert classify_opencode_bucket('custom-provider', 'glm-4.7') == 'glm_opencode'


def test_classify_opencode_bucket_unknown_provider_stays_other():
    assert classify_opencode_bucket('mistral', 'mistral-large-2411') == 'opencode_other'


def test_classify_model_bucket_qwen_provider():
    assert classify_model_bucket('qwen38', 'RadixArk/Qwen3.8-27B-NVFP4') == 'qwen'


def test_classify_model_bucket_grok_provider():
    assert classify_model_bucket('xai', 'grok-4.7') == 'grok'
    assert classify_model_bucket('xai', 'grok-4.6') == 'grok'


def test_classify_model_bucket_glm_by_model_name():
    assert classify_model_bucket('ollama-cloud', 'glm-5.2') == 'glm_opencode'


def test_classify_model_bucket_glm_excluded_when_flag_off():
    assert classify_model_bucket('zai', 'glm-5.3', include_glm=False) == 'opencode_other'


def test_classify_dsh_bucket_zai_glm_maps_to_glm():
    assert classify_dsh_bucket('zai/glm-5.3') == 'glm_opencode'


def test_classify_dsh_bucket_qwen_maps_to_qwen():
    assert classify_dsh_bucket('qwen38/RadixArk/Qwen3.8-27B-NVFP4') == 'qwen'


def test_classify_dsh_bucket_local_qwen_maps_to_qwen():
    assert classify_dsh_bucket('lmstudio/qwen3.8-27b-mlx') == 'qwen'
    assert classify_dsh_bucket('ollama/qwen3.8:27b') == 'qwen'


def test_classify_dsh_bucket_grok_maps_to_grok():
    assert classify_dsh_bucket('xai/grok-4.7') == 'grok'
    assert classify_dsh_bucket('xai/grok-4.6') == 'grok'


def test_classify_dsh_bucket_deepseek_maps_to_deepseek():
    assert classify_dsh_bucket('deepseek/chat') == 'deepseek'


def test_classify_dsh_bucket_local_glm_stays_other():
    # Local GLM is free compute, not Z.ai plan usage; it stays in Other.
    assert classify_dsh_bucket('lmstudio/glm-5.3') == 'opencode_other'


def test_classify_dsh_bucket_unknown_stays_other():
    assert classify_dsh_bucket('unknown') == 'opencode_other'


def test_classify_dsh_bucket_real_world_models():
    # Models actually observed in local DSH session logs. Pin the bucket each
    # one lands in so a rename or rule change cannot silently move usage.
    assert classify_dsh_bucket('zai/glm-5.3-flash') == 'glm_opencode'
    assert classify_dsh_bucket('deepseek-official/deepseek-flash') == 'deepseek'
    assert classify_dsh_bucket('deepseek-official/deepseek-v4.1-flash-expires-on-0910') == 'deepseek'
    assert classify_dsh_bucket('ollama-cloud/deepseek-v4.1-flash') == 'deepseek'
    assert classify_dsh_bucket('xai/grok-4.5') == 'grok'
    assert classify_dsh_bucket('ollama/qwen3.8:27b') == 'qwen'
    assert classify_dsh_bucket('lmstudio/qwen3.8-27b-mlx@4bit') == 'qwen'
    assert classify_dsh_bucket('llamacpp/qwen3.8-flash-next') == 'qwen'
    # Non-Z.ai GLM stays in Other: the GLM column tracks Z.ai plan usage.
    assert classify_dsh_bucket('ollama-cloud/glm-5.3-flash') == 'opencode_other'
    # Local MTPLX pack: name carries no model keyword, so it lands in Other
    # (free local compute, $0).
    assert classify_dsh_bucket('mtplx/flash-next-mplx-pack') == 'opencode_other'


def test_merge_intervals_collapses_overlap():
    intervals = [
        (datetime(2026, 3, 12, 10, 0), datetime(2026, 3, 12, 11, 0)),
        (datetime(2026, 3, 12, 10, 30), datetime(2026, 3, 12, 12, 0)),
        (datetime(2026, 3, 12, 13, 0), datetime(2026, 3, 12, 14, 0)),
    ]
    assert merge_intervals(intervals) == [
        (datetime(2026, 3, 12, 10, 0), datetime(2026, 3, 12, 12, 0)),
        (datetime(2026, 3, 12, 13, 0), datetime(2026, 3, 12, 14, 0)),
    ]


def test_split_interval_by_day_splits_cross_day_interval():
    pieces = split_interval_by_day(
        datetime(2026, 3, 12, 23, 30),
        datetime(2026, 3, 13, 1, 15),
    )
    assert pieces == [
        (date(2026, 3, 12), (datetime(2026, 3, 12, 23, 30), datetime(2026, 3, 13, 0, 0))),
        (date(2026, 3, 13), (datetime(2026, 3, 13, 0, 0), datetime(2026, 3, 13, 1, 15))),
    ]


def test_build_opencode_turn_intervals_uses_user_to_last_assistant():
    messages: list[OpencodeTurnMessage] = [
        {'session_id': 'ses_1', 'time': datetime(2026, 3, 12, 10, 0), 'role': 'user', 'provider_id': '', 'model_id': ''},
        {'session_id': 'ses_1', 'time': datetime(2026, 3, 12, 10, 5), 'role': 'assistant', 'provider_id': 'anthropic', 'model_id': 'claude-sonnet-4.6'},
        {'session_id': 'ses_1', 'time': datetime(2026, 3, 12, 10, 7), 'role': 'assistant', 'provider_id': 'anthropic', 'model_id': 'claude-sonnet-4.6'},
        {'session_id': 'ses_1', 'time': datetime(2026, 3, 12, 10, 10), 'role': 'user', 'provider_id': '', 'model_id': ''},
        {'session_id': 'ses_1', 'time': datetime(2026, 3, 12, 10, 12), 'role': 'assistant', 'provider_id': 'openai', 'model_id': 'gpt-5.4'},
    ]
    assert build_opencode_turn_intervals(messages) == [
        (datetime(2026, 3, 12, 10, 0), datetime(2026, 3, 12, 10, 7)),
        (datetime(2026, 3, 12, 10, 10), datetime(2026, 3, 12, 10, 12)),
    ]


def test_build_opencode_turn_intervals_includes_zai_glm_assistant():
    # zai GLM is local usage now, so its turns are counted like any other.
    messages: list[OpencodeTurnMessage] = [
        {'session_id': 'ses_1', 'time': datetime(2026, 3, 12, 10, 0), 'role': 'user', 'provider_id': '', 'model_id': ''},
        {'session_id': 'ses_1', 'time': datetime(2026, 3, 12, 10, 5), 'role': 'assistant', 'provider_id': 'zai-coding-plan', 'model_id': 'glm-5'},
        {'session_id': 'ses_1', 'time': datetime(2026, 3, 12, 10, 10), 'role': 'user', 'provider_id': '', 'model_id': ''},
        {'session_id': 'ses_1', 'time': datetime(2026, 3, 12, 10, 12), 'role': 'assistant', 'provider_id': 'anthropic', 'model_id': 'claude-sonnet-4.6'},
    ]
    assert build_opencode_turn_intervals(messages) == [
        (datetime(2026, 3, 12, 10, 0), datetime(2026, 3, 12, 10, 5)),
        (datetime(2026, 3, 12, 10, 10), datetime(2026, 3, 12, 10, 12)),
    ]


def test_build_codex_turn_intervals_uses_user_message_to_task_complete():
    events: list[CodexTurnEvent] = [
        {'type': 'event_msg', 'payload_type': 'user_message', 'time': datetime(2026, 3, 12, 9, 0)},
        {'type': 'response_item', 'payload_type': None, 'time': datetime(2026, 3, 12, 9, 1)},
        {'type': 'event_msg', 'payload_type': 'task_complete', 'time': datetime(2026, 3, 12, 9, 4)},
        {'type': 'event_msg', 'payload_type': 'user_message', 'time': datetime(2026, 3, 12, 9, 10)},
        {'type': 'event_msg', 'payload_type': 'task_complete', 'time': datetime(2026, 3, 12, 9, 25)},
    ]
    assert build_codex_turn_intervals(events) == [
        (datetime(2026, 3, 12, 9, 0), datetime(2026, 3, 12, 9, 4)),
        (datetime(2026, 3, 12, 9, 10), datetime(2026, 3, 12, 9, 25)),
    ]


def test_build_codex_turn_intervals_closes_previous_turn_on_next_user_message():
    events: list[CodexTurnEvent] = [
        {'type': 'event_msg', 'payload_type': 'user_message', 'time': datetime(2026, 3, 12, 9, 0)},
        {'type': 'event_msg', 'payload_type': 'user_message', 'time': datetime(2026, 3, 12, 9, 3)},
        {'type': 'event_msg', 'payload_type': 'task_complete', 'time': datetime(2026, 3, 12, 9, 10)},
    ]
    assert build_codex_turn_intervals(events) == [
        (datetime(2026, 3, 12, 9, 0), datetime(2026, 3, 12, 9, 3)),
        (datetime(2026, 3, 12, 9, 3), datetime(2026, 3, 12, 9, 10)),
    ]


def test_build_codex_turn_intervals_falls_back_to_last_event_for_incomplete_turn():
    events: list[CodexTurnEvent] = [
        {'type': 'event_msg', 'payload_type': 'user_message', 'time': datetime(2026, 3, 12, 9, 0)},
        {'type': 'response_item', 'payload_type': None, 'time': datetime(2026, 3, 12, 9, 6)},
    ]
    assert build_codex_turn_intervals(events) == [
        (datetime(2026, 3, 12, 9, 0), datetime(2026, 3, 12, 9, 6)),
    ]


def test_compute_daily_ai_active_seconds_sums_sources_and_splits_days():
    opencode_intervals = [
        (datetime(2026, 3, 12, 10, 0), datetime(2026, 3, 12, 11, 0)),
        (datetime(2026, 3, 12, 23, 30), datetime(2026, 3, 13, 0, 30)),
    ]
    codex_intervals = [
        (datetime(2026, 3, 12, 10, 30), datetime(2026, 3, 12, 12, 0)),
    ]
    result = compute_daily_ai_active_seconds(opencode_intervals, codex_intervals, '2026-03-12', '2026-03-13')
    assert result == {
        date(2026, 3, 12): 10800,
        date(2026, 3, 13): 1800,
    }


def test_generate_dashboard_keeps_est_cost_column_when_daily_costs_is_empty_dict(capsys):
    generate_dashboard(
        cursor={},
        glm={},
        gemini={},
        claude={},
        gpt_opencode={date(2026, 3, 12): 100},
        deepseek={},
        grok={},
        qwen={},
        kimi={},
        other={},
        start_date='2026-03-12',
        end_date='2026-03-12',
        daily_costs={},
        daily_active_seconds={date(2026, 3, 12): 3600},
    )
    output = capsys.readouterr().out
    assert 'Est. $' in output
    assert 'AI Hours' in output
    assert 'Codex' not in output
    assert '0.00' in output


def test_merge_daily_tokens_combines_codex_into_gpt_display_bucket():
    result = merge_daily_tokens(
        {date(2026, 3, 12): 100, date(2026, 3, 13): 25},
        {date(2026, 3, 12): 50},
    )
    assert result == {
        date(2026, 3, 12): 150,
        date(2026, 3, 13): 25,
    }


def test_build_eink_dashboard_payload_emits_minimal_device_friendly_shape():
    payload = build_eink_dashboard_payload(
        cursor={date(2026, 3, 12): 10},
        glm={},
        gemini={date(2026, 3, 12): 5},
        claude={date(2026, 3, 12): 20},
        gpt_opencode={date(2026, 3, 12): 100},
        deepseek={},
        grok={},
        qwen={},
        kimi={},
        other={},
        start_date='2026-03-12',
        end_date='2026-03-13',
        daily_costs={date(2026, 3, 12): 1.23, date(2026, 3, 13): 0.0},
        daily_active_seconds={date(2026, 3, 12): 5400, date(2026, 3, 13): 1800},
    )

    meta = cast(dict[str, object], payload['meta'])
    summary = cast(dict[str, object], payload['summary'])
    daily = cast(list[dict[str, object]], payload['daily'])

    assert meta['start_date'] == '2026-03-12'
    assert meta['end_date'] == '2026-03-13'
    assert meta['days'] == 2
    assert summary['total_tokens'] == 135
    assert summary['total_ai_hours'] == 2.0
    assert summary['total_cost_usd'] == 1.23
    assert summary['categories'] == {
        'cursor': 10,
        'glm': 0,
        'gemini': 5,
        'claude': 20,
        'gpt_opencode': 100,
        'deepseek': 0,
        'grok': 0,
        'qwen': 0,
        'kimi': 0,
        'other': 0,
    }
    assert len(daily) == 2
    assert daily[0] == {
        'date': '2026-03-12',
        'categories': {
            'cursor': 10,
            'glm': 0,
            'gemini': 5,
            'claude': 20,
            'gpt_opencode': 100,
            'deepseek': 0,
            'grok': 0,
            'qwen': 0,
            'kimi': 0,
            'other': 0,
        },
        'total_tokens': 135,
        'ai_hours': 1.5,
        'cost_usd': 1.23,
    }


def test_generate_dashboard_prints_kimi_column_and_total(capsys):
    generate_dashboard(
        cursor={}, glm={}, gemini={}, claude={}, gpt_opencode={}, deepseek={},
        grok={}, qwen={}, kimi={date(2026, 10, 23): 42}, other={},
        start_date='2026-10-23', end_date='2026-10-23',
        daily_costs=None, daily_active_seconds=None, skip_desktop_chart=True,
    )
    out = capsys.readouterr().out
    assert 'Kimi' in out
    total_line = next(line for line in out.splitlines() if line.strip().startswith('TOTAL'))
    # Columns: Date Cursor GLM Gemini Claude GPT DeepSeek Grok Qwen Kimi Other Total AI Hours.
    assert total_line.split()[9] == '42'
    assert total_line.split()[11] == '42'


def test_build_eink_dashboard_payload_includes_kimi_bucket():
    payload = build_eink_dashboard_payload(
        cursor={}, glm={}, gemini={}, claude={}, gpt_opencode={}, deepseek={},
        grok={}, qwen={}, kimi={date(2026, 10, 23): 42}, other={},
        start_date='2026-10-23', end_date='2026-10-23',
    )

    summary = cast(dict[str, object], payload['summary'])
    categories = cast(dict[str, int], summary['categories'])
    assert categories['kimi'] == 42
    assert summary['total_tokens'] == 42
    daily = cast(list[dict[str, object]], payload['daily'])
    assert cast(dict[str, int], daily[0]['categories'])['kimi'] == 42


def test_load_codex_returns_empty_when_export_missing(tmp_path):
    assert load_codex(tmp_path / 'missing-usage.json') == {}


def test_load_codex_accepts_old_and_new_ccusage_date_formats(tmp_path):
    usage_path = tmp_path / 'usage.json'
    usage_path.write_text(json.dumps({
        'daily': [
            {'date': 'Mar 20, 2026', 'totalTokens': 10},
            {'date': '2026-03-21', 'totalTokens': 20},
        ],
    }))

    assert load_codex(usage_path) == {
        date(2026, 3, 20): 10,
        date(2026, 3, 21): 20,
    }


def test_parse_ccusage_daily_date_accepts_old_and_new_formats():
    assert parse_ccusage_daily_date('Mar 20, 2026') == date(2026, 3, 20)
    assert parse_ccusage_daily_date('2026-03-20') == date(2026, 3, 20)


def test_calc_codex_cost_bills_cache_read(tmp_path):
    # Regression: ccusage names cached input `cacheReadTokens`. Reading a
    # nonexistent `cachedInputTokens` silently billed all cache at $0. Driving
    # calc_codex_cost end to end (synthetic numbers) fails if the field name
    # regresses.
    usage_path = tmp_path / 'usage.json'
    usage_path.write_text(json.dumps({
        'daily': [
            {
                'date': '2026-03-20',
                'models': {
                    'gpt-5.3-codex': {
                        'inputTokens': 1_000_000,       # non-cached
                        'cacheReadTokens': 1_000_000,    # cached
                        'outputTokens': 100_000,
                        'reasoningOutputTokens': 0,
                    },
                },
            },
        ],
    }))
    cost = calc_codex_cost(usage_path)[date(2026, 3, 20)]
    p = get_pricing('gpt-5.3-codex')
    expected = (
        1_000_000 * p['input'] / 1_000_000
        + 1_000_000 * p['cached'] / 1_000_000
        + 100_000 * p['output'] / 1_000_000
    )
    assert abs(cost - expected) < 1e-9
    # Sanity: without the cache term the cost would be visibly lower.
    assert cost > 1_000_000 * p['input'] / 1_000_000 + 100_000 * p['output'] / 1_000_000


def test_load_cursor_returns_empty_when_export_missing(tmp_path):
    assert load_cursor(tmp_path / 'missing-cursor.csv') == {}


def test_export_cursor_writes_csv_from_filtered_usage_events(monkeypatch, tmp_path):
    start_ts = date_to_epoch_ms(date(2026, 3, 20))
    first_event_ts = start_ts + 12 * 60 * 60 * 1000
    second_event_ts = first_event_ts + 60 * 1000

    class FakeResponse:
        def __init__(self, body):
            self._body = body

        def raise_for_status(self):
            return None

        def json(self):
            return self._body

    calls = []

    def fake_post(url, headers=None, json=None):
        calls.append((url, headers, json))
        page = json['page']
        if page == 1:
            return FakeResponse({
                'totalUsageEventsCount': 2,
                'usageEventsDisplay': [
                    {
                        'timestamp': str(first_event_ts),
                        'model': 'composer-2.5-fast',
                        'chargedCents': 8,
                        'requestsCosts': 2,
                        'kind': 'USAGE_EVENT_KIND_INCLUDED_IN_PRO',
                        'tokenUsage': {
                            'inputTokens': 10,
                            'outputTokens': 5,
                            'cacheReadTokens': 100,
                        },
                    },
                    {
                        'timestamp': str(second_event_ts),
                        'model': 'composer-2.5-fast',
                        'tokenUsage': {
                            'inputTokens': 1,
                            'outputTokens': 2,
                            'cacheReadTokens': 3,
                            'cacheWriteTokens': 4,
                            'totalTokens': 20,
                        },
                    },
                ],
            })
        return FakeResponse({'totalUsageEventsCount': 2, 'usageEventsDisplay': []})

    monkeypatch.setattr('auto_usage.SCRIPT_DIR', str(tmp_path))
    monkeypatch.setattr('auto_usage.requests.post', fake_post)

    csv_path = export_cursor('fake-cookie', start_ts, start_ts + 100000)

    assert Path(csv_path).exists()
    assert calls[0][0] == 'https://cursor.com/api/dashboard/get-filtered-usage-events'
    assert calls[0][1]['Cookie'] == 'fake-cookie'
    assert calls[0][2] == {
        'teamId': 0,
        'startDate': str(start_ts),
        'endDate': str(start_ts + 100000),
        'page': 1,
        'pageSize': 100,
    }
    assert load_cursor(csv_path) == {date(2026, 3, 20): 135}


def test_load_claude_code_counts_main_and_subagent_usage_once(tmp_path):
    projects_dir = tmp_path / 'projects'
    session_dir = projects_dir / 'demo-project'
    subagent_dir = session_dir / 'subagents'
    subagent_dir.mkdir(parents=True)

    main_file = session_dir / 'session.jsonl'
    main_file.write_text(
        '\n'.join([
            '{"type":"assistant","timestamp":"2026-03-20T12:00:00Z","requestId":"req-main","message":{"id":"msg-main","model":"claude-opus-4-6","usage":{"input_tokens":10,"cache_creation_input_tokens":20,"cache_read_input_tokens":30,"output_tokens":40}}}',
            '{"type":"assistant","timestamp":"2026-03-20T12:00:01Z","requestId":"req-main","message":{"id":"msg-main","model":"claude-opus-4-6","usage":{"input_tokens":10,"cache_creation_input_tokens":20,"cache_read_input_tokens":30,"output_tokens":40}}}',
        ])
    )
    subagent_file = subagent_dir / 'agent-1.jsonl'
    subagent_file.write_text(
        '{"type":"assistant","timestamp":"2026-03-20T13:00:00Z","requestId":"req-sub","message":{"id":"msg-sub","model":"claude-sonnet-4-6","usage":{"input_tokens":1,"cache_creation_input_tokens":2,"cache_read_input_tokens":3,"output_tokens":4}}}'
    )

    daily = load_claude_code(project_dirs=[projects_dir])
    assert daily == {date(2026, 3, 20): 110}


def test_load_claude_code_detailed_splits_cache_write_1h(tmp_path):
    projects_dir = tmp_path / 'projects'
    projects_dir.mkdir(parents=True)
    session_file = projects_dir / 'session.jsonl'
    session_file.write_text(
        '{"type":"assistant","timestamp":"2026-03-20T12:00:00Z","requestId":"req-1","message":{"id":"msg-1","model":"claude-opus-4-6","usage":{"input_tokens":100,"cache_creation_input_tokens":70,"cache_read_input_tokens":50,"output_tokens":10,"cache_creation":{"ephemeral_5m_input_tokens":30,"ephemeral_1h_input_tokens":40}}}}'
    )

    detailed = load_claude_code_detailed(project_dirs=[projects_dir])
    assert detailed[date(2026, 3, 20)]["claude-opus-4-6"] == {
        'input': 100,
        'output': 10,
        'cache_read': 50,
        'cache_write': 30,
        'cache_write_1h': 40,
    }


def test_load_claude_code_uses_nested_cache_when_flat_field_missing(tmp_path):
    projects_dir = tmp_path / 'projects'
    projects_dir.mkdir(parents=True)
    session_file = projects_dir / 'session.jsonl'
    session_file.write_text(
        '{"type":"assistant","timestamp":"2026-03-20T12:00:00Z","requestId":"req-1","message":{"id":"msg-1","model":"claude-opus-4-6","usage":{"input_tokens":100,"cache_read_input_tokens":50,"output_tokens":10,"cache_creation":{"ephemeral_5m_input_tokens":30,"ephemeral_1h_input_tokens":40}}}}'
    )

    daily = load_claude_code(project_dirs=[projects_dir])
    assert daily == {date(2026, 3, 20): 230}


def test_load_claude_code_dedups_cross_file_when_request_id_missing_on_one_copy(tmp_path):
    projects_dir = tmp_path / 'projects'
    session_dir = projects_dir / 'demo-project'
    subagent_dir = session_dir / 'subagents'
    subagent_dir.mkdir(parents=True)

    main_file = session_dir / 'session.jsonl'
    main_file.write_text(
        '{"type":"assistant","timestamp":"2026-03-20T12:00:00Z","requestId":"req-main","message":{"id":"msg-shared","model":"claude-opus-4-6","usage":{"input_tokens":10,"cache_creation_input_tokens":20,"cache_read_input_tokens":30,"output_tokens":40}}}'
    )
    subagent_file = subagent_dir / 'agent-1.jsonl'
    subagent_file.write_text(
        '{"type":"assistant","timestamp":"2026-03-20T12:00:00Z","message":{"id":"msg-shared","model":"claude-opus-4-6","usage":{"input_tokens":10,"cache_creation_input_tokens":20,"cache_read_input_tokens":30,"output_tokens":40}}}'
    )

    daily = load_claude_code(project_dirs=[projects_dir])
    assert daily == {date(2026, 3, 20): 100}


def test_load_claude_code_ignores_invalid_timestamp_before_dedup(tmp_path):
    projects_dir = tmp_path / 'projects'
    projects_dir.mkdir(parents=True)
    session_file = projects_dir / 'session.jsonl'
    session_file.write_text(
        '\n'.join([
            '{"type":"assistant","timestamp":"not-a-time","requestId":"req-1","message":{"id":"msg-1","model":"claude-opus-4-6","usage":{"input_tokens":10,"cache_creation_input_tokens":20,"cache_read_input_tokens":30,"output_tokens":40}}}',
            '{"type":"assistant","timestamp":"2026-03-20T12:00:00Z","requestId":"req-1","message":{"id":"msg-1","model":"claude-opus-4-6","usage":{"input_tokens":10,"cache_creation_input_tokens":20,"cache_read_input_tokens":30,"output_tokens":40}}}',
        ])
    )

    daily = load_claude_code(project_dirs=[projects_dir])
    assert daily == {date(2026, 3, 20): 100}


def test_load_claude_code_filters_by_date_range(tmp_path):
    projects_dir = tmp_path / 'projects'
    projects_dir.mkdir(parents=True)
    session_file = projects_dir / 'session.jsonl'
    session_file.write_text(
        '\n'.join([
            '{"type":"assistant","timestamp":"2026-03-19T12:00:00Z","requestId":"req-older","message":{"id":"msg-older","model":"claude-opus-4-6","usage":{"input_tokens":10,"cache_creation_input_tokens":20,"cache_read_input_tokens":30,"output_tokens":40}}}',
            '{"type":"assistant","timestamp":"2026-03-20T12:00:00Z","requestId":"req-in-range","message":{"id":"msg-in-range","model":"claude-opus-4-6","usage":{"input_tokens":1,"cache_creation_input_tokens":2,"cache_read_input_tokens":3,"output_tokens":4}}}',
        ])
    )

    daily = load_claude_code(
        project_dirs=[projects_dir],
        start_date=date(2026, 3, 20),
        end_date=date(2026, 3, 20),
    )
    assert daily == {date(2026, 3, 20): 10}


def test_load_opencode_filters_by_time_range(monkeypatch, tmp_path):
    """auto_usage now reads via opencode_skill.query; stub iter_assistant_messages."""
    in_range_ts = date_to_epoch_ms(date(2026, 3, 20)) + 12 * 60 * 60 * 1000
    older_ts = date_to_epoch_ms(date(2026, 3, 19)) + 12 * 60 * 60 * 1000

    fake_messages = [
        SimpleNamespace(
            id='m1', session_id='ses-old', time_created=older_ts,
            provider='anthropic', model='claude-opus-4-6',
            tokens_input=10, tokens_output=5, tokens_reasoning=0,
            tokens_cache_read=0, tokens_cache_write=0, source_db='main',
        ),
        SimpleNamespace(
            id='m2', session_id='ses-new', time_created=in_range_ts,
            provider='anthropic', model='claude-opus-4-6',
            tokens_input=1, tokens_output=2, tokens_reasoning=0,
            tokens_cache_read=3, tokens_cache_write=4, source_db='main',
        ),
    ]

    def fake_iter(since_ms=None, until_ms=None, **kw):
        for m in fake_messages:
            if since_ms is not None and m.time_created < since_ms:
                continue
            if until_ms is not None and m.time_created >= until_ms:
                continue
            yield m

    fake_query_module = SimpleNamespace(iter_assistant_messages=fake_iter)
    fake_package = SimpleNamespace(query=fake_query_module)
    monkeypatch.setitem(sys.modules, 'opencode_skill', fake_package)
    monkeypatch.setitem(sys.modules, 'opencode_skill.query', fake_query_module)

    daily = load_opencode(
        start_ts=date_to_epoch_ms(date(2026, 3, 20)),
        end_ts=date_to_epoch_ms(date(2026, 3, 21)),
    )

    assert daily['anthropic'] == {date(2026, 3, 20): 10}


def test_load_opencode_honors_env_opencode_skill_path(monkeypatch, tmp_path):
    in_range_ts = date_to_epoch_ms(date(2026, 3, 20)) + 12 * 60 * 60 * 1000
    skill_root = tmp_path / 'opencode_skill_src'
    package_dir = skill_root / 'opencode_skill'
    package_dir.mkdir(parents=True)
    (package_dir / '__init__.py').write_text('')
    (package_dir / 'query.py').write_text(
        "from types import SimpleNamespace\n"
        "def iter_assistant_messages(since_ms=None, until_ms=None, **kw):\n"
        f"    m = SimpleNamespace(id='m1', session_id='ses', time_created={in_range_ts}, provider='openai', model='gpt-5.4', tokens_input=1, tokens_output=2, tokens_reasoning=3, tokens_cache_read=4, tokens_cache_write=5, source_db='main')\n"
        "    yield m\n"
    )

    monkeypatch.setenv('AI_USAGE_OPENCODE_SKILL_PATH', str(skill_root))
    monkeypatch.delitem(sys.modules, 'opencode_skill', raising=False)
    monkeypatch.delitem(sys.modules, 'opencode_skill.query', raising=False)

    daily = load_opencode(
        start_ts=date_to_epoch_ms(date(2026, 3, 20)),
        end_ts=date_to_epoch_ms(date(2026, 3, 21)),
    )

    assert daily['gpt_opencode'] == {date(2026, 3, 20): 15}


@pytest.mark.parametrize('provider, model, pricing_key', [
    ('openai', 'gpt-5.4', 'gpt-5.4'),
    ('qwen38', 'qwen3.8-27b', 'qwen38/qwen3.8-27b'),
    ('lab-mlx', 'glm_5.3_flash', 'lab-mlx/glm_5.3_flash'),
])
def test_load_opencode_detailed_uses_skill_and_counts_reasoning_as_output(monkeypatch, provider, model, pricing_key):
    monkeypatch.setenv('AI_USAGE_LOCAL_PROVIDERS', 'lab-mlx')
    ts = date_to_epoch_ms(date(2026, 3, 20)) + 12 * 60 * 60 * 1000

    def fake_iter(since_ms=None, until_ms=None, **kw):
        yield SimpleNamespace(
            id='m1', session_id='ses', time_created=ts,
            provider=provider, model=model,
            tokens_input=1, tokens_output=2, tokens_reasoning=3,
            tokens_cache_read=4, tokens_cache_write=5, source_db='opencode_archive.db',
        )

    fake_query_module = SimpleNamespace(iter_assistant_messages=fake_iter)
    fake_package = SimpleNamespace(query=fake_query_module)
    monkeypatch.setitem(sys.modules, 'opencode_skill', fake_package)
    monkeypatch.setitem(sys.modules, 'opencode_skill.query', fake_query_module)

    detailed = load_opencode_detailed(
        start_ts=date_to_epoch_ms(date(2026, 3, 20)),
        end_ts=date_to_epoch_ms(date(2026, 3, 21)),
    )

    assert detailed == {
        date(2026, 3, 20): {
            pricing_key: {'input': 1, 'output': 5, 'cache_read': 4, 'cache_write': 5},
        },
    }


def test_load_opencode_falls_back_to_local_db_when_skill_missing(monkeypatch, tmp_path):
    db_path = tmp_path / 'opencode.db'
    conn = sqlite3.connect(db_path)
    conn.execute('CREATE TABLE message (session_id TEXT, time_created INTEGER, data TEXT)')
    in_range_ts = date_to_epoch_ms(date(2026, 3, 20)) + 12 * 60 * 60 * 1000
    conn.execute(
        'INSERT INTO message (session_id, time_created, data) VALUES (?, ?, ?)',
        (
            'ses-1',
            in_range_ts,
            json.dumps({
                'role': 'assistant',
                'providerID': 'openai',
                'modelID': 'gpt-5.4',
                'tokens': {'input': 1, 'output': 2, 'reasoning': 3, 'cache': {'read': 4, 'write': 5}},
                'time': {'created': in_range_ts},
            }),
        ),
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr('auto_usage.OPENCODE_DB', db_path)
    monkeypatch.delitem(sys.modules, 'opencode_skill', raising=False)
    monkeypatch.delitem(sys.modules, 'opencode_skill.query', raising=False)
    monkeypatch.setenv('AI_USAGE_OPENCODE_SKILL_PATH', str(tmp_path / 'missing-skill'))

    daily = load_opencode(
        start_ts=date_to_epoch_ms(date(2026, 3, 20)),
        end_ts=date_to_epoch_ms(date(2026, 3, 21)),
    )

    assert daily['gpt_opencode'] == {date(2026, 3, 20): 15}


def test_load_opencode_from_db_returns_empty_when_db_missing(monkeypatch, tmp_path):
    monkeypatch.setattr('auto_usage.OPENCODE_DB', tmp_path / 'missing.db')
    monkeypatch.setattr('auto_usage._opencode_extra_dbs', lambda: [])
    monkeypatch.delenv('OPENCODE_MAIN_DB', raising=False)
    assert load_opencode_from_db() == {
        'anthropic': {},
        'gpt_opencode': {},
        'gemini': {},
        'glm_opencode': {},
        'deepseek': {},
        'grok': {},
        'qwen': {},
        'kimi': {},
        'opencode_other': {},
    }


def test_opencode_batch_dotenv_usage_dedup_and_active_time(monkeypatch, tmp_path):
    import auto_usage as a
    from window_usage import iter_opencode_records

    start = datetime(2026, 3, 20, 10)
    ts = int(start.timestamp() * 1000)
    main = tmp_path / 'main.db'
    batch = tmp_path / 'batch.db'
    msg = json.dumps({'role': 'assistant', 'providerID': 'openai', 'modelID': 'gpt-5.4',
                      'tokens': {'input': 2, 'output': 3, 'reasoning': 4, 'cache': {'read': 5}}})
    copy = ('same', 'main', ts + 60_000, msg)
    for path, rows in [(main, [('u1', 'main', ts, '{"role":"user"}'), copy]),
                       (batch, [copy, ('u2', 'batch', ts + 30_000, '{"role":"user"}'),
                                ('batch-only', 'batch', ts + 120_000, msg)])]:
        with sqlite3.connect(path) as conn:
            conn.execute('CREATE TABLE message (id TEXT PRIMARY KEY, session_id TEXT, time_created INTEGER, data TEXT)')
            conn.executemany('INSERT INTO message VALUES (?, ?, ?, ?)', rows)
    monkeypatch.setattr(a, 'SCRIPT_DIR', str(tmp_path))
    monkeypatch.setattr(a, 'OPENCODE_DB', main)
    monkeypatch.delenv('OPENCODE_MAIN_DB', raising=False)
    monkeypatch.delenv('OPENCODE_BATCH_DB', raising=False)
    (tmp_path / '.env').write_text(f'OPENCODE_BATCH_DB={batch}\n')
    monkeypatch.setitem(sys.modules, 'opencode_skill.query', None)
    bounds = ts, ts + 180_000
    assert a.load_opencode(*bounds)['gpt_opencode'] == {start.date(): 28}
    assert a.load_opencode_detailed(*bounds)[start.date()]['gpt-5.4'] == {
        'input': 4, 'output': 14, 'cache_read': 10, 'cache_write': 0,
    }
    assert {r.record_id for r in iter_opencode_records(start, datetime(2026, 3, 20, 10, 3))} == {'same', 'batch-only'}
    intervals = a.load_opencode_turn_intervals(*bounds)
    # AI Hours measures summed session activity, including parallel sessions.
    assert a.compute_daily_ai_active_seconds(intervals, [], '2026-03-20', '2026-03-20')[start.date()] == 150


def test_load_opencode_turn_intervals_filters_by_time_range(monkeypatch, tmp_path):
    db_path = tmp_path / 'opencode.db'
    conn = sqlite3.connect(db_path)
    conn.execute('CREATE TABLE message (session_id TEXT, time_created INTEGER, data TEXT)')

    old_user_ts = date_to_epoch_ms(date(2026, 3, 19)) + 10 * 60 * 60 * 1000
    old_assistant_ts = old_user_ts + 5 * 60 * 1000
    new_user_ts = date_to_epoch_ms(date(2026, 3, 20)) + 10 * 60 * 60 * 1000
    new_assistant_ts = new_user_ts + 5 * 60 * 1000

    conn.executemany(
        'INSERT INTO message (session_id, time_created, data) VALUES (?, ?, ?)',
        [
            ('ses-old', old_user_ts, '{"role":"user"}'),
            ('ses-old', old_assistant_ts, '{"role":"assistant","providerID":"anthropic","modelID":"claude-sonnet-4-6"}'),
            ('ses-new', new_user_ts, '{"role":"user"}'),
            ('ses-new', new_assistant_ts, '{"role":"assistant","providerID":"anthropic","modelID":"claude-sonnet-4-6"}'),
        ],
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr('auto_usage.OPENCODE_DB', db_path)

    intervals = load_opencode_turn_intervals(
        start_ts=date_to_epoch_ms(date(2026, 3, 20)),
        end_ts=date_to_epoch_ms(date(2026, 3, 21)),
    )

    assert intervals == [
        (datetime(2026, 3, 20, 10, 0), datetime(2026, 3, 20, 10, 5)),
    ]


def test_calc_claude_code_cost_uses_fast_variant_pricing():
    detailed = {
        date(2026, 3, 20): {
            'claude-opus-4-6-fast': {
                'input': 100_000,
                'output': 10_000,
                'cache_read': 50_000,
                'cache_write': 20_000,
                'cache_write_1h': 0,
            }
        }
    }

    result = calc_claude_code_cost(detailed)
    expected = (0.1 * 10.0) + (0.05 * 1.0) + (0.02 * 12.5) + (0.01 * 50.0)
    assert abs(result[date(2026, 3, 20)] - expected) < 0.01


def test_load_claude_code_detailed_normalizes_fast_opus_variant_with_dotted_model_id(tmp_path):
    projects_dir = tmp_path / 'projects'
    projects_dir.mkdir(parents=True)
    session_file = projects_dir / 'session.jsonl'
    session_file.write_text(
        '{"type":"assistant","timestamp":"2026-03-20T12:00:00Z","requestId":"req-fast","message":{"id":"msg-fast","model":"claude-opus-4.6","usage":{"input_tokens":100,"cache_creation_input_tokens":20,"cache_read_input_tokens":10,"output_tokens":5,"speed":"fast"}}}'
    )

    detailed = load_claude_code_detailed(project_dirs=[projects_dir])
    assert detailed[date(2026, 3, 20)]["claude-opus-fast"] == {
        'input': 100,
        'output': 5,
        'cache_read': 10,
        'cache_write': 20,
        'cache_write_1h': 0,
    }


@pytest.mark.parametrize('model', ['claude-fable-5-2', 'claude-fable-5.2'])
def test_claude_fable_52_speed_reaches_fast_cost_from_raw_usage(tmp_path, model):
    projects_dir = tmp_path / 'projects'
    projects_dir.mkdir()
    records = []
    for speed in ('standard', 'fast'):
        records.append({
            'type': 'assistant',
            'timestamp': '2026-11-10T12:00:00Z',
            'message': {
                'id': f'msg-{speed}',
                'model': model,
                'usage': {
                    'input_tokens': 100_000,
                    'cache_read_input_tokens': 50_000,
                    'cache_creation_input_tokens': 30_000,
                    'cache_creation': {
                        'ephemeral_5m_input_tokens': 20_000,
                        'ephemeral_1h_input_tokens': 10_000,
                    },
                    'output_tokens': 10_000,
                    'speed': speed,
                },
            },
        })
    (projects_dir / 'session.jsonl').write_text('\n'.join(json.dumps(r) for r in records))
    detailed = load_claude_code_detailed(project_dirs=[projects_dir])
    models = detailed[date(2026, 11, 10)]
    assert models['claude-fable-5-2-fast'] == models[model]
    # Standard: .1*8 + .05*.2 + .02*10 + .01*16 + .01*40 = $1.57.
    # Fast doubles every category; both requests together cost $4.71.
    assert calc_claude_code_cost(detailed)[date(2026, 11, 10)] == pytest.approx(4.71)


# --- GLM / Z.ai quota ---

_GLM_QUOTA_SAMPLE = {
    'code': 200,
    'msg': 'Operation successful',
    'success': True,
    'data': {
        'limits': [
            {
                'type': 'TIME_LIMIT',
                'unit': 5,
                'number': 1,
                'usage': 4000,
                'currentValue': 0,
                'remaining': 4000,
                'percentage': 0,
                'nextResetTime': 1784225431994,
                'usageDetails': [
                    {'modelCode': 'search-prime', 'usage': 0},
                    {'modelCode': 'web-reader', 'usage': 0},
                ],
            },
            {
                'type': 'TOKENS_LIMIT',
                'unit': 3,
                'number': 5,
                'percentage': 13,
                'nextResetTime': 1782684009923,
            },
            {
                'type': 'TOKENS_LIMIT',
                'unit': 6,
                'number': 1,
                'percentage': 43,
                'nextResetTime': 1782843031997,
            },
        ],
        'level': 'max',
    },
}


def test_normalize_glm_quota_maps_known_windows_to_labels():
    snapshots = normalize_glm_quota(_GLM_QUOTA_SAMPLE)

    labels = [s['label'] for s in snapshots]
    assert labels == [
        'Monthly Web Search / Reader / Zread Quota',
        '5h',
        '7d',
    ]


def test_normalize_glm_quota_converts_reset_timestamps_to_iso():
    snapshots = normalize_glm_quota(_GLM_QUOTA_SAMPLE)

    monthly = snapshots[0]
    assert monthly['next_reset_time_ms'] == 1784225431994
    assert monthly['next_reset_iso'] is not None
    # ISO form ends with seconds precision; epoch ms maps to a deterministic local second.
    assert monthly['next_reset_iso'].endswith(':31')


def test_normalize_glm_quota_reports_absolute_counts_for_monthly_tool_limit():
    snapshots = normalize_glm_quota(_GLM_QUOTA_SAMPLE)

    monthly = snapshots[0]
    assert monthly['type'] == 'TIME_LIMIT'
    assert monthly['unit'] == 5
    assert monthly['usage'] == 4000
    assert monthly['remaining'] == 4000
    assert monthly['current_value'] == 0
    assert monthly['usage_details'] == [
        {'modelCode': 'search-prime', 'usage': 0},
        {'modelCode': 'web-reader', 'usage': 0},
    ]


def test_normalize_glm_quota_leaves_absolute_counts_none_for_token_limits():
    snapshots = normalize_glm_quota(_GLM_QUOTA_SAMPLE)

    five_hour = snapshots[1]
    assert five_hour['type'] == 'TOKENS_LIMIT'
    assert five_hour['unit'] == 3
    assert five_hour['percentage'] == 13
    assert five_hour['usage'] is None
    assert five_hour['remaining'] is None
    assert five_hour['usage_details'] is None


def test_normalize_glm_quota_falls_back_to_generic_label_for_unknown_window():
    body = {
        'success': True,
        'data': {
            'limits': [
                {'type': 'NEW_LIMIT', 'unit': 9, 'percentage': 7, 'nextResetTime': 1782843031997},
            ],
        },
    }

    snapshots = normalize_glm_quota(body)

    assert snapshots[0]['label'] == 'NEW_LIMIT unit=9'
    assert snapshots[0]['percentage'] == 7


def test_normalize_glm_quota_returns_empty_when_response_missing_limits():
    assert normalize_glm_quota({'success': True, 'data': {}}) == []
    assert normalize_glm_quota({'success': False}) == []
    assert normalize_glm_quota({}) == []


def test_normalize_glm_quota_handles_missing_reset_time():
    body = {
        'success': True,
        'data': {'limits': [{'type': 'TOKENS_LIMIT', 'unit': 3, 'percentage': 0}]},
    }

    snapshots = normalize_glm_quota(body)

    assert snapshots[0]['next_reset_time_ms'] is None
    assert snapshots[0]['next_reset_iso'] is None


def test_load_glm_quota_reads_cached_file(tmp_path):
    quota_path = tmp_path / 'glm_quota.json'
    quota_path.write_text(json.dumps(_GLM_QUOTA_SAMPLE))

    snapshots = load_glm_quota(str(quota_path))

    assert len(snapshots) == 3
    assert snapshots[1]['label'] == '5h'


def test_load_glm_quota_returns_empty_when_file_missing(tmp_path):
    assert load_glm_quota(str(tmp_path / 'missing.json')) == []


def test_load_glm_quota_returns_empty_when_file_malformed(tmp_path):
    quota_path = tmp_path / 'glm_quota.json'
    quota_path.write_text(json.dumps({'success': True, 'data': {'limits': 'not-a-list'}}))

    assert load_glm_quota(str(quota_path)) == []


def test_format_glm_quota_block_renders_percentage_and_reset_for_each_window():
    snapshots = normalize_glm_quota(_GLM_QUOTA_SAMPLE)

    block = format_glm_quota_block(snapshots)

    assert 'GLM / Z.ai Coding Plan Quota:' in block
    assert '5h: 13% used' in block
    assert '7d: 43% used' in block
    assert 'Monthly Web Search / Reader / Zread Quota: 0% used' in block
    assert 'used 4000/8000' in block
    assert 'resets ' in block


def test_format_glm_quota_block_returns_empty_string_for_no_snapshots():
    assert format_glm_quota_block([]) == ''


def test_build_eink_dashboard_payload_includes_glm_quota_when_provided():
    snapshots = normalize_glm_quota(_GLM_QUOTA_SAMPLE)

    payload = build_eink_dashboard_payload(
        cursor={},
        glm={},
        gemini={},
        claude={},
        gpt_opencode={},
        deepseek={},
        grok={},
        qwen={},
        kimi={},
        other={},
        start_date='2026-06-22',
        end_date='2026-06-28',
        glm_quota=snapshots,
    )

    assert 'glm_quota' in payload
    quota = cast(list[dict[str, object]], payload['glm_quota'])
    assert len(quota) == 3
    assert quota[1]['label'] == '5h'


def test_build_eink_dashboard_payload_omits_glm_quota_when_empty():
    payload = build_eink_dashboard_payload(
        cursor={},
        glm={},
        gemini={},
        claude={},
        gpt_opencode={},
        deepseek={},
        grok={},
        qwen={},
        kimi={},
        other={},
        start_date='2026-06-22',
        end_date='2026-06-28',
        glm_quota=[],
    )

    assert 'glm_quota' not in payload


def test_generate_dashboard_prints_quota_block(capsys):
    snapshots = normalize_glm_quota(_GLM_QUOTA_SAMPLE)

    generate_dashboard(
        cursor={date(2026, 6, 22): 0},
        glm={},
        gemini={},
        claude={},
        gpt_opencode={},
        deepseek={},
        grok={},
        qwen={},
        kimi={},
        other={},
        start_date='2026-06-22',
        end_date='2026-06-22',
        daily_costs=None,
        daily_active_seconds=None,
        skip_desktop_chart=True,
        glm_quota=snapshots,
    )

    out = capsys.readouterr().out
    assert 'GLM / Z.ai Coding Plan Quota:' in out
    assert '5h: 13% used' in out


# --- Codex quota ---

_CODEX_RATE_LIMITS = {
    'limit_id': 'codex',
    'primary': {'used_percent': 12.0, 'window_minutes': 300, 'resets_at': 1781811012},
    'secondary': {'used_percent': 4.0, 'window_minutes': 10080, 'resets_at': 1782338757},
    'credits': None,
    'plan_type': 'pro',
}


def test_normalize_codex_rate_limits_maps_primary_and_secondary():
    snapshots = normalize_codex_rate_limits(_CODEX_RATE_LIMITS)

    assert len(snapshots) == 2
    assert snapshots[0]['provider'] == 'codex'
    assert snapshots[0]['label'] == '5h'
    assert snapshots[0]['percentage'] == 12
    assert snapshots[0]['next_reset_time_ms'] == 1781811012000
    assert snapshots[1]['provider'] == 'codex'
    assert snapshots[1]['label'] == '7d'
    assert snapshots[1]['percentage'] == 4


def test_normalize_codex_rate_limits_skips_missing_slots():
    body = {'primary': {'used_percent': 50.0, 'window_minutes': 300, 'resets_at': 1781811012}}

    snapshots = normalize_codex_rate_limits(body)

    assert len(snapshots) == 1
    assert snapshots[0]['label'] == '5h'


def test_normalize_codex_rate_limits_uses_fallback_label_for_unknown_window():
    body = {'primary': {'used_percent': 10.0, 'window_minutes': 720, 'resets_at': 1781811012}}

    snapshots = normalize_codex_rate_limits(body)

    assert snapshots[0]['label'] == '720m'


def test_normalize_codex_rate_limits_returns_empty_when_no_usable_slots():
    assert normalize_codex_rate_limits({'credits': None}) == []
    assert normalize_codex_rate_limits({'primary': {'window_minutes': 300}}) == []


def test_normalize_codex_rate_limits_handles_missing_reset_time():
    body = {'primary': {'used_percent': 5.0, 'window_minutes': 300}}

    snapshots = normalize_codex_rate_limits(body)

    assert snapshots[0]['next_reset_time_ms'] is None
    assert snapshots[0]['next_reset_iso'] is None


def test_glm_quota_to_unified_tags_provider_and_skips_monthly_tool_quota():
    glm_snapshots = normalize_glm_quota(_GLM_QUOTA_SAMPLE)

    unified = glm_quota_to_unified(glm_snapshots)

    assert all(s['provider'] == 'glm' for s in unified)
    assert len(unified) == 2
    assert unified[0]['label'] == '5h'
    assert unified[0]['percentage'] == 13
    assert unified[1]['label'] == '7d'


def test_format_quotas_block_groups_by_provider():
    quotas = glm_quota_to_unified(normalize_glm_quota(_GLM_QUOTA_SAMPLE)) + normalize_codex_rate_limits(_CODEX_RATE_LIMITS)

    block = format_quotas_block(quotas)

    assert 'AI Usage Quotas:' in block
    assert 'GLM 5h: 13% used' in block
    assert 'Codex 5h: 12% used' in block
    assert 'Codex 7d: 4% used' in block


def test_format_quotas_block_returns_empty_for_no_snapshots():
    assert format_quotas_block([]) == ''


def test_build_eink_dashboard_payload_includes_unified_quotas_when_provided():
    quotas = normalize_codex_rate_limits(_CODEX_RATE_LIMITS)

    payload = build_eink_dashboard_payload(
        cursor={}, glm={}, gemini={}, claude={}, gpt_opencode={}, deepseek={}, grok={}, qwen={}, kimi={}, other={},
        start_date='2026-06-22', end_date='2026-06-28',
        quotas=quotas,
    )

    assert 'quotas' in payload
    quota = cast(list[dict[str, object]], payload['quotas'])
    assert len(quota) == 2
    assert quota[0]['provider'] == 'codex'


def test_build_eink_dashboard_payload_omits_quotas_when_empty():
    payload = build_eink_dashboard_payload(
        cursor={}, glm={}, gemini={}, claude={}, gpt_opencode={}, deepseek={}, grok={}, qwen={}, kimi={}, other={},
        start_date='2026-06-22', end_date='2026-06-28',
        quotas=[],
    )

    assert 'quotas' not in payload


def test_load_codex_quota_reads_latest_rate_limits_from_jsonl(tmp_path, monkeypatch):
    codex_root = tmp_path / '.codex'
    sessions = codex_root / 'sessions' / '2026' / '06' / '18'
    sessions.mkdir(parents=True)
    older = sessions / 'rollout-a.jsonl'
    newer = sessions / 'rollout-b.jsonl'
    older.write_text(
        '{"timestamp":"2026-06-18T10:00:00Z","type":"event_msg","payload":{"type":"token_count","rate_limits":{"primary":{"used_percent":1.0,"window_minutes":300,"resets_at":1781800000}}}}\n'
    )
    newer.write_text(
        '{"timestamp":"2026-06-18T12:30:12Z","type":"event_msg","payload":{"type":"token_count","rate_limits":{"primary":{"used_percent":12.0,"window_minutes":300,"resets_at":1781811012},"secondary":{"used_percent":4.0,"window_minutes":10080,"resets_at":1782338757}}}}\n'
    )
    archived = codex_root / 'archived_sessions'
    archived.mkdir()
    archived.joinpath('rollout-old.jsonl').write_text(
        '{"timestamp":"2026-03-19T13:00:00Z","type":"event_msg","payload":{"type":"token_count","rate_limits":{"primary":{"used_percent":99.0,"window_minutes":300,"resets_at":1780000000}}}}\n'
    )
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)

    snapshots = load_codex_quota()

    assert len(snapshots) == 2
    assert snapshots[0]['percentage'] == 12
    assert snapshots[1]['percentage'] == 4


def test_load_codex_quota_returns_empty_when_no_sessions(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)

    assert load_codex_quota() == []


# --- Codex wham/usage API ---

_WHAM_USAGE_RESPONSE = {
    'plan_type': 'pro',
    'rate_limit': {
        'allowed': True,
        'primary_window': {
            'used_percent': 1.0,
            'limit_window_seconds': 18000,
            'reset_after_seconds': 2179,
            'reset_at': 1782676813,
        },
        'secondary_window': {
            'used_percent': 18.0,
            'limit_window_seconds': 604800,
            'reset_after_seconds': 270729,
            'reset_at': 1782945362,
        },
    },
}


def test_export_codex_quota_parses_wham_usage_response(monkeypatch, tmp_path):
    auth_path = tmp_path / '.codex' / 'auth.json'
    auth_path.parent.mkdir(parents=True)
    auth_path.write_text(json.dumps({'tokens': {'access_token': 'fake-token'}}))
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)

    class FakeResp:
        def raise_for_status(self): pass
        def json(self): return _WHAM_USAGE_RESPONSE
    monkeypatch.setattr('auto_usage.requests.get', lambda *a, **kw: FakeResp())

    snapshots = export_codex_quota()

    assert len(snapshots) == 2
    assert snapshots[0]['provider'] == 'codex'
    assert snapshots[0]['label'] == '5h'
    assert snapshots[0]['percentage'] == 1
    assert snapshots[0]['next_reset_time_ms'] == 1782676813000
    assert snapshots[1]['label'] == '7d'
    assert snapshots[1]['percentage'] == 18


def test_export_codex_quota_returns_empty_when_no_auth_json(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    assert export_codex_quota() == []


def test_load_codex_quota_prefers_api_over_jsonl(monkeypatch, tmp_path):
    # Set up auth.json for API path
    auth_path = tmp_path / '.codex' / 'auth.json'
    auth_path.parent.mkdir(parents=True)
    auth_path.write_text(json.dumps({'tokens': {'access_token': 'fake-token'}}))
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)

    class FakeResp:
        def raise_for_status(self): pass
        def json(self): return _WHAM_USAGE_RESPONSE
    monkeypatch.setattr('auto_usage.requests.get', lambda *a, **kw: FakeResp())

    snapshots = load_codex_quota()

    # API returns 1% / 18%, JSONL would return 12% / 4% — API wins.
    assert snapshots[0]['percentage'] == 1
    assert snapshots[1]['percentage'] == 18


def test_load_codex_quota_falls_back_to_jsonl_when_api_fails(monkeypatch, tmp_path):
    codex_root = tmp_path / '.codex'
    auth_path = codex_root / 'auth.json'
    auth_path.parent.mkdir(parents=True)
    auth_path.write_text(json.dumps({'tokens': {'access_token': 'fake-token'}}))
    sessions = codex_root / 'sessions' / '2026' / '06' / '18'
    sessions.mkdir(parents=True)
    sessions.joinpath('rollout-a.jsonl').write_text(
        '{"timestamp":"2026-06-18T12:30:12Z","type":"event_msg","payload":{"type":"token_count","rate_limits":{"primary":{"used_percent":12.0,"window_minutes":300,"resets_at":1781811012},"secondary":{"used_percent":4.0,"window_minutes":10080,"resets_at":1782338757}}}}\n'
    )
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)

    def fake_get(*a, **kw):
        raise Exception('network error')
    monkeypatch.setattr('auto_usage.requests.get', fake_get)

    snapshots = load_codex_quota()

    # Falls back to JSONL: 12% / 4%.
    assert snapshots[0]['percentage'] == 12
    assert snapshots[1]['percentage'] == 4


# --- Ollama quota ---

_OLLAMA_HTML_SAMPLE = """
<div>
  <div class="flex justify-between mb-2">
    <span class="text-sm ">Session usage</span>
    <span class="text-sm ">
        47.1% used
      </span>
  </div>
  <div class="relative h-3 overflow-hidden rounded-full bg-neutral-200"
    data-usage-track
    aria-label="Session usage 47.1% used">
  </div>
  <div class="text-xs text-neutral-500 mt-1 local-time" data-time="2026-06-28T22:00:00Z">Resets in 3 hours.</div>
</div>
<div>
  <div class="flex justify-between mb-2">
    <span class="text-sm">Weekly usage</span>
    <span class="text-sm ">51.1% used</span>
  </div>
  <div class="relative h-3 overflow-hidden rounded-full bg-neutral-200"
    data-usage-track
    aria-label="Weekly usage 51.1% used">
  </div>
  <div class="text-xs text-neutral-500 mt-1 local-time" data-time="2026-06-29T00:00:00Z">Resets in 5 hours.</div>
</div>
"""


def test_normalize_ollama_quota_parses_session_and_weekly():
    snapshots = normalize_ollama_quota(_OLLAMA_HTML_SAMPLE)

    assert len(snapshots) == 2
    assert snapshots[0]['provider'] == 'ollama'
    assert snapshots[0]['label'] == '5h'
    assert snapshots[0]['percentage'] == 47.1
    # Reset time converted from UTC to local timezone (no trailing Z).
    iso = snapshots[0]['next_reset_iso']
    assert iso is not None
    assert 'Z' not in iso
    assert snapshots[1]['label'] == '7d'
    assert snapshots[1]['percentage'] == 51.1
    assert 'Z' not in (snapshots[1]['next_reset_iso'] or '')


def test_normalize_ollama_quota_does_not_double_count_aria_label():
    """The percentage appears in both a span and an aria-label; only the span counts."""
    snapshots = normalize_ollama_quota(_OLLAMA_HTML_SAMPLE)

    # 2 windows, not 4 (would be 4 if aria-label duplicates were counted).
    assert len(snapshots) == 2
    assert snapshots[0]['percentage'] == 47.1
    assert snapshots[1]['percentage'] == 51.1


def test_normalize_ollama_quota_returns_empty_for_empty_html():
    assert normalize_ollama_quota('') == []
    assert normalize_ollama_quota('<html>no quota here</html>') == []


def test_normalize_ollama_quota_handles_missing_reset_time():
    html = '<span>30% used</span><span>40% used</span>'

    snapshots = normalize_ollama_quota(html)

    assert snapshots[0]['next_reset_iso'] is None
    assert snapshots[0]['next_reset_time_ms'] is None


def test_load_ollama_quota_reads_cached_file(tmp_path):
    html_path = tmp_path / 'ollama_settings.html'
    html_path.write_text(_OLLAMA_HTML_SAMPLE)

    snapshots = load_ollama_quota(str(html_path))

    assert len(snapshots) == 2
    assert snapshots[0]['label'] == '5h'


def test_load_ollama_quota_returns_empty_when_file_missing(tmp_path):
    assert load_ollama_quota(str(tmp_path / 'missing.html')) == []


def test_is_ollama_signin_page_detects_authkit_redirect():
    signin_html = (
        '<!DOCTYPE html><html data-dpl-id="hosted-authkit-123"><head>'
        '<title>Sign in</title></head><body></body></html>'
    )
    assert is_ollama_signin_page(signin_html) is True
    assert is_ollama_signin_page(_OLLAMA_HTML_SAMPLE) is False
    assert is_ollama_signin_page('') is False


def test_export_ollama_quota_rejects_signin_page_without_caching(monkeypatch, tmp_path):
    signin_html = '<html><head><title>Sign in</title></head><body></body></html>'

    class FakeResp:
        text = signin_html

        def raise_for_status(self):
            pass

    captured = {}

    def fake_get(url, headers=None):
        captured['url'] = url
        return FakeResp()

    monkeypatch.setattr('auto_usage.requests.get', fake_get)
    monkeypatch.setattr('auto_usage.SCRIPT_DIR', str(tmp_path))

    with pytest.raises(RuntimeError, match='OLLAMA_COOKIE'):
        export_ollama_quota('expired-cookie')

    assert not (tmp_path / 'ollama_settings.html').exists()


def test_export_ollama_quota_caches_settings_page(monkeypatch, tmp_path):
    settings_html = (
        '<html><head><title>Settings</title></head><body>'
        '<span>47.1% used</span><div data-time="2026-06-28T22:00:00Z"></div>'
        '</body></html>'
    )

    class FakeResp:
        text = settings_html

        def raise_for_status(self):
            pass

    monkeypatch.setattr('auto_usage.requests.get', lambda url, headers=None: FakeResp())
    monkeypatch.setattr('auto_usage.SCRIPT_DIR', str(tmp_path))

    result = export_ollama_quota('good-cookie')

    assert result == settings_html
    assert (tmp_path / 'ollama_settings.html').read_text() == settings_html


# --- Cursor quota ---

# Synthetic fixture mirroring the cursor.com/api/usage-summary shape.
# Values are fabricated; never put real usage data in public test files.
_CURSOR_USAGE_SUMMARY = {
    'billingCycleStart': '2026-07-01T08:00:00.000Z',
    'billingCycleEnd': '2026-08-01T08:00:00.000Z',
    'membershipType': 'pro',
    'limitType': 'user',
    'isUnlimited': False,
    'autoModelSelectedDisplayMessage': "You've used 40% of your included total usage",
    'namedModelSelectedDisplayMessage': "You've used 100% of your included API usage",
    'individualUsage': {
        'plan': {
            'enabled': True,
            'used': 4200,
            'limit': 50000,
            'remaining': 45800,
            'breakdown': {'included': 4200, 'bonus': 0, 'total': 4200},
            'autoPercentUsed': 12.6,
            'apiPercentUsed': 100,
            'totalPercentUsed': 40.2,
        },
        'onDemand': {'enabled': False, 'used': 0, 'limit': None, 'remaining': None},
    },
    'teamUsage': {},
}


def test_normalize_cursor_quota_maps_cursor_models_and_other_models():
    snapshots = normalize_cursor_quota(_CURSOR_USAGE_SUMMARY)

    assert len(snapshots) == 2
    assert snapshots[0]['provider'] == 'cursor'
    assert snapshots[0]['label'] == 'Models'
    # "Cursor models" bar reads autoPercentUsed, not totalPercentUsed.
    assert snapshots[0]['percentage'] == 12.6
    assert snapshots[1]['provider'] == 'cursor'
    assert snapshots[1]['label'] == 'Other'
    # "Other models" bar reads apiPercentUsed (verified against the live page: 100%).
    assert snapshots[1]['percentage'] == 100
    # Both windows reset at the billing cycle end, converted to local time.
    for snap in snapshots:
        assert snap['next_reset_time_ms'] is not None
        iso = snap['next_reset_iso']
        assert iso is not None
        assert 'Z' not in iso


def test_normalize_cursor_quota_resets_to_billing_cycle_end():
    snapshots = normalize_cursor_quota(_CURSOR_USAGE_SUMMARY)
    expected_ms = int(
        datetime.fromisoformat('2026-08-01T08:00:00+00:00').timestamp() * 1000
    )
    assert snapshots[0]['next_reset_time_ms'] == expected_ms
    assert snapshots[1]['next_reset_time_ms'] == expected_ms


def test_normalize_cursor_quota_clamps_percentage_to_range():
    body = json.loads(json.dumps(_CURSOR_USAGE_SUMMARY))
    body['individualUsage']['plan']['autoPercentUsed'] = 130.0
    body['individualUsage']['plan']['apiPercentUsed'] = -5.0

    snapshots = normalize_cursor_quota(body)

    assert snapshots[0]['percentage'] == 100
    assert snapshots[1]['percentage'] == 0


def test_normalize_cursor_quota_returns_empty_when_unlimited():
    body = json.loads(json.dumps(_CURSOR_USAGE_SUMMARY))
    body['isUnlimited'] = True

    assert normalize_cursor_quota(body) == []


def test_normalize_cursor_quota_returns_empty_when_plan_disabled():
    body = json.loads(json.dumps(_CURSOR_USAGE_SUMMARY))
    body['individualUsage']['plan']['enabled'] = False

    assert normalize_cursor_quota(body) == []


def test_normalize_cursor_quota_returns_empty_for_missing_or_malformed_body():
    assert normalize_cursor_quota(None) == []
    assert normalize_cursor_quota({}) == []
    # Non-dict truthy bodies must not raise (e.g. a cached JSON array).
    assert normalize_cursor_quota([1, 2]) == []
    assert normalize_cursor_quota('str') == []
    assert normalize_cursor_quota({'individualUsage': None}) == []
    body = json.loads(json.dumps(_CURSOR_USAGE_SUMMARY))
    body['individualUsage']['plan']['autoPercentUsed'] = 'not-a-number'
    assert normalize_cursor_quota(body) == []


def test_normalize_cursor_quota_handles_missing_billing_cycle():
    body = json.loads(json.dumps(_CURSOR_USAGE_SUMMARY))
    del body['billingCycleEnd']

    snapshots = normalize_cursor_quota(body)

    assert len(snapshots) == 2
    assert snapshots[0]['next_reset_time_ms'] is None
    assert snapshots[0]['next_reset_iso'] is None


def test_load_cursor_quota_reads_cached_file(tmp_path):
    summary_path = tmp_path / 'cursor_usage_summary.json'
    summary_path.write_text(json.dumps(_CURSOR_USAGE_SUMMARY))

    snapshots = load_cursor_quota(str(summary_path))

    assert len(snapshots) == 2
    assert snapshots[0]['label'] == 'Models'
    assert snapshots[1]['label'] == 'Other'


def test_load_cursor_quota_returns_empty_when_file_missing_or_malformed(tmp_path):
    assert load_cursor_quota(str(tmp_path / 'missing.json')) == []
    bad = tmp_path / 'bad.json'
    bad.write_text('{not-json')
    assert load_cursor_quota(str(bad)) == []


def test_export_cursor_quota_rejects_login_page_without_caching(monkeypatch, tmp_path):
    class FakeResp:
        def raise_for_status(self):
            pass

        def json(self):
            raise ValueError('Expecting value')

    monkeypatch.setattr('auto_usage.requests.get', lambda url, headers=None: FakeResp())
    monkeypatch.setattr('auto_usage.SCRIPT_DIR', str(tmp_path))

    with pytest.raises(RuntimeError, match='CURSOR_COOKIE'):
        export_cursor_quota('expired-cookie')

    assert not (tmp_path / 'cursor_usage_summary.json').exists()


def test_export_cursor_quota_rejects_response_missing_billing_cycle(monkeypatch, tmp_path):
    class FakeResp:
        def raise_for_status(self):
            pass

        def json(self):
            return {'unexpected': 'shape'}

    monkeypatch.setattr('auto_usage.requests.get', lambda url, headers=None: FakeResp())
    monkeypatch.setattr('auto_usage.SCRIPT_DIR', str(tmp_path))

    with pytest.raises(RuntimeError, match='CURSOR_COOKIE'):
        export_cursor_quota('stale-cookie')

    assert not (tmp_path / 'cursor_usage_summary.json').exists()


def test_export_cursor_quota_caches_summary(monkeypatch, tmp_path):
    class FakeResp:
        def raise_for_status(self):
            pass

        def json(self):
            return _CURSOR_USAGE_SUMMARY

    monkeypatch.setattr('auto_usage.requests.get', lambda url, headers=None: FakeResp())
    monkeypatch.setattr('auto_usage.SCRIPT_DIR', str(tmp_path))

    result = export_cursor_quota('good-cookie')

    assert result == _CURSOR_USAGE_SUMMARY
    assert json.loads((tmp_path / 'cursor_usage_summary.json').read_text()) == _CURSOR_USAGE_SUMMARY


# --- Claude Code quota ---

_CLAUDE_USAGE_RESPONSE = {
    'five_hour': {
        'utilization': 7.0,
        'resets_at': '2026-06-28T22:50:00.285042+00:00',
    },
    'seven_day': {
        'utilization': 53.0,
        'resets_at': '2026-07-05T10:00:00.285070+00:00',
    },
}


def test_export_claude_code_quota_parses_usage_response(monkeypatch):
    monkeypatch.setattr('auto_usage._read_claude_code_oauth_token', lambda: 'fake-token')

    class FakeResp:
        def raise_for_status(self): pass
        def json(self): return _CLAUDE_USAGE_RESPONSE
    monkeypatch.setattr('auto_usage.requests.get', lambda *a, **kw: FakeResp())

    snapshots = export_claude_code_quota()

    assert len(snapshots) == 2
    assert snapshots[0]['provider'] == 'claude'
    assert snapshots[0]['label'] == '5h'
    assert snapshots[0]['percentage'] == 7
    assert snapshots[1]['label'] == '7d'
    assert snapshots[1]['percentage'] == 53
    # Reset times converted to local (no +00:00 suffix).
    assert '+00:00' not in (snapshots[0]['next_reset_iso'] or '')
    assert '+00:00' not in (snapshots[1]['next_reset_iso'] or '')


def test_export_claude_code_quota_accepts_percent_utilization(monkeypatch):
    monkeypatch.setattr('auto_usage._read_claude_code_oauth_token', lambda: 'fake-token')

    class FakeResp:
        def raise_for_status(self): pass
        def json(self):
            return {
                'five_hour': {'utilization': 63, 'resets_at': '2026-06-28T22:50:00.285042+00:00'},
                'seven_day': {'utilization': 10, 'resets_at': '2026-07-05T10:00:00.285070+00:00'},
            }
    monkeypatch.setattr('auto_usage.requests.get', lambda *a, **kw: FakeResp())

    snapshots = export_claude_code_quota()

    assert snapshots[0]['percentage'] == 63
    assert snapshots[1]['percentage'] == 10


def test_export_claude_code_quota_clamps_out_of_range_percent(monkeypatch):
    monkeypatch.setattr('auto_usage._read_claude_code_oauth_token', lambda: 'fake-token')

    class FakeResp:
        def raise_for_status(self): pass
        def json(self): return {'five_hour': {'utilization': 101}}
    monkeypatch.setattr('auto_usage.requests.get', lambda *a, **kw: FakeResp())

    snapshots = export_claude_code_quota()

    assert snapshots[0]['percentage'] == 100


def test_export_claude_code_quota_returns_empty_when_no_token(monkeypatch):
    monkeypatch.setattr('auto_usage._read_claude_code_oauth_token', lambda: '')
    assert export_claude_code_quota() == []


def test_export_claude_code_quota_handles_missing_windows(monkeypatch):
    monkeypatch.setattr('auto_usage._read_claude_code_oauth_token', lambda: 'fake-token')

    class FakeResp:
        def raise_for_status(self): pass
        def json(self): return {'five_hour': {'utilization': 0.1}}
    monkeypatch.setattr('auto_usage.requests.get', lambda *a, **kw: FakeResp())

    snapshots = export_claude_code_quota()

    assert len(snapshots) == 1
    assert snapshots[0]['label'] == '5h'
    assert snapshots[0]['percentage'] == 0.1
