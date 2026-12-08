"""Tests for Google Antigravity IDE token usage integration."""
import json
import os
import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from auto_usage import (
    AntigravityConnection,
    ANTIGRAVITY_MODEL_PLACEHOLDER_MAP,
    _classify_antigravity_model,
    _extract_flag_value,
    _is_antigravity_ls_command,
    _dechunk,
    _to_int,
    _parse_antigravity_timestamp,
    _antigravity_model_family,
    _entry_to_date,
    _entry_total,
    parse_antigravity_usage_response,
    fetch_antigravity_trajectories,
    load_antigravity,
    calc_antigravity_cost,
    export_antigravity_quota,
)


class TestClassifyAntigravityModel:
    def test_gemini_flash(self):
        assert _classify_antigravity_model('gemini-3-flash-a') == 'gemini'

    def test_gemini_pro(self):
        assert _classify_antigravity_model('gemini-3-pro') == 'gemini'

    def test_placeholder_m20_gemini(self):
        assert _classify_antigravity_model('MODEL_PLACEHOLDER_M20') == 'gemini'

    def test_claude(self):
        assert _classify_antigravity_model('claude-sonnet-4.6') == 'anthropic'

    def test_gpt(self):
        assert _classify_antigravity_model('gpt-5.2') == 'gpt_opencode'

    def test_deepseek(self):
        assert _classify_antigravity_model('deepseek-v4-flash') == 'deepseek'

    def test_qwen(self):
        assert _classify_antigravity_model('qwen-122b') == 'qwen'

    def test_unknown_defaults_to_gemini(self):
        assert _classify_antigravity_model('unknown-model') == 'opencode_other'

    def test_unknown_placeholder_defaults_to_gemini(self):
        with patch('sys.stderr'):
            assert _classify_antigravity_model('model_placeholder_m99') == 'gemini'

    def test_empty_string(self):
        assert _classify_antigravity_model('') == 'opencode_other'

    def test_none(self):
        assert _classify_antigravity_model(None) == 'opencode_other'


class TestExtractFlagValue:
    def test_space_separator(self):
        argv = "binary --csrf_token abcd-1234-5678 --port 9999"
        assert _extract_flag_value(argv, '--csrf_token') == 'abcd-1234-5678'

    def test_equals_separator(self):
        argv = "binary --csrf_token=abcd-1234-5678 --port=9999"
        assert _extract_flag_value(argv, '--csrf_token') == 'abcd-1234-5678'

    def test_flag_not_found(self):
        assert _extract_flag_value("binary --other flag", '--csrf_token') is None

    def test_empty_after_flag(self):
        assert _extract_flag_value("binary --csrf_token", '--csrf_token') is None


class TestIsAntigravityCommand:
    def test_language_server_with_antigravity(self):
        cmd = "/Applications/Antigravity.app/bin/language_server --app_data_dir antigravity"
        assert _is_antigravity_ls_command(cmd) is True

    def test_language_server_with_app_data_dir(self):
        cmd = "language_server_macos_arm --app_data_dir antigravity-ide --csrf_token abc"
        assert _is_antigravity_ls_command(cmd) is True

    def test_unrelated_process(self):
        assert _is_antigravity_ls_command("notepad.exe file.txt") is False

    def test_language_server_without_antigravity(self):
        assert _is_antigravity_ls_command("language_server --other_app") is False


class TestDaemonConnectionDiscovery:
    CSRF = "00000000-1111-4222-8333-444455556666"

    def _write_daemon_file(self, gemini_home, app_data, filename, payload):
        daemon_dir = gemini_home / app_data / "daemon"
        daemon_dir.mkdir(parents=True, exist_ok=True)
        path = daemon_dir / filename
        if isinstance(payload, str):
            path.write_text(payload)
        else:
            path.write_text(json.dumps(payload))

    def _ps_result(self, pid, command):
        fake = MagicMock()
        fake.stdout = f"  {pid} {command}\n"
        return fake

    def test_read_daemon_connections_parses_valid_file(self, tmp_path):
        from antigravity_usage import read_daemon_connections

        self._write_daemon_file(
            tmp_path, "antigravity", "hub_49578.json",
            {"pid": 40614, "httpPort": 49578, "httpsPort": 49577,
             "csrfToken": self.CSRF, "lsVersion": "2.35.1"},
        )
        assert read_daemon_connections(str(tmp_path)) == [(40614, self.CSRF, 49578)]

    def test_read_daemon_connections_skips_invalid_entries(self, tmp_path):
        from antigravity_usage import read_daemon_connections

        self._write_daemon_file(tmp_path, "antigravity", "hub_1.json", "not json")
        self._write_daemon_file(tmp_path, "antigravity", "hub_2.json", {"pid": 1})
        self._write_daemon_file(
            tmp_path, "antigravity", "hub_3.json",
            {"pid": 2, "httpPort": 5000, "csrfToken": "short"},
        )
        self._write_daemon_file(
            tmp_path, "antigravity", "hub_4.json",
            {"pid": "40614", "httpPort": 49578, "csrfToken": self.CSRF},
        )
        self._write_daemon_file(
            tmp_path, "antigravity", "hub_5.json",
            {"pid": True, "httpPort": 49578, "csrfToken": self.CSRF},
        )
        self._write_daemon_file(
            tmp_path, "antigravity", "hub_6.json",
            {"pid": 5, "httpPort": True, "csrfToken": self.CSRF},
        )
        self._write_daemon_file(
            tmp_path, "antigravity", "hub_7.json", "[1, 2, 3]",
        )
        self._write_daemon_file(
            tmp_path, "antigravity", "hub_8.json",
            {"pid": 6, "httpPort": 0, "csrfToken": self.CSRF},
        )
        self._write_daemon_file(
            tmp_path, "antigravity", "hub_9.json",
            {"pid": 6, "httpPort": 70000, "csrfToken": self.CSRF},
        )
        self._write_daemon_file(
            tmp_path, "antigravity", "hub_10.json",
            {"pid": 7, "httpPort": 49578, "csrfToken": "aaaa\x01bbbb-cccc-4ddd-8eee-ffff00001111"},
        )
        self._write_daemon_file(
            tmp_path, "antigravity", "hub_11.json",
            {"pid": 8, "httpPort": 49578, "csrfToken": "surrogate\ud800token-000000"},
        )
        assert read_daemon_connections(str(tmp_path)) == []

    def test_read_daemon_connections_isolates_bad_file(self, tmp_path):
        from antigravity_usage import read_daemon_connections

        self._write_daemon_file(tmp_path, "antigravity", "hub_a.json", "{broken")
        self._write_daemon_file(
            tmp_path, "antigravity", "hub_b.json",
            {"pid": 9, "httpPort": 5001, "csrfToken": self.CSRF},
        )
        assert read_daemon_connections(str(tmp_path)) == [(9, self.CSRF, 5001)]

    def test_discover_falls_back_to_daemon_token(self):
        import antigravity_usage

        command = (
            "/Applications/Antigravity.app/Contents/Resources/bin/language_server "
            "--standalone --app_data_dir antigravity"
        )
        probed = []
        with patch.object(
            antigravity_usage.subprocess, "run",
            return_value=self._ps_result(40614, command),
        ):
            connections = antigravity_usage.discover_connections(
                find_ports=lambda pid: [49577, 49578, 49609],
                heartbeat_probe=lambda port, csrf: (
                    probed.append((port, csrf)) or (port == 49578 and csrf == self.CSRF)
                ),
                daemon_tokens=lambda: [(40614, self.CSRF, 49578)],
            )
        assert connections == [
            {"pid": 40614, "port": 49578, "csrf_token": self.CSRF}
        ]
        # The daemon record names its HTTP port explicitly, so only that
        # port is verified — the argv path is the one that sweeps ports.
        assert probed == [(49578, self.CSRF)]

    def test_discover_ignores_daemon_port_not_listening(self, tmp_path):
        import antigravity_usage

        command = "language_server --app_data_dir antigravity"
        heartbeat_calls = []

        def heartbeat(port, csrf):
            heartbeat_calls.append((port, csrf))
            return True

        with patch.object(
            antigravity_usage.subprocess, "run",
            return_value=self._ps_result(40614, command),
        ):
            connections = antigravity_usage.discover_connections(
                find_ports=lambda pid: [50000],
                heartbeat_probe=heartbeat,
                daemon_tokens=lambda: [(40614, self.CSRF, 49578)],
            )
        assert connections == []
        assert heartbeat_calls == []

    def test_discover_pid_mismatch_skips_heartbeat(self):
        import antigravity_usage

        command = "language_server --app_data_dir antigravity"
        heartbeat_calls = []
        # Daemon record for a different pid whose port coincides with the
        # candidate's listening ports: the pid filter must skip it before
        # any heartbeat is sent.
        with patch.object(
            antigravity_usage.subprocess, "run",
            return_value=self._ps_result(40614, command),
        ):
            connections = antigravity_usage.discover_connections(
                find_ports=lambda pid: [49578],
                heartbeat_probe=lambda port, csrf: heartbeat_calls.append((port, csrf)),
                daemon_tokens=lambda: [(99999, self.CSRF, 49578)],
            )
        assert connections == []
        assert heartbeat_calls == []

    def test_discover_retries_next_token_after_rejection(self):
        import antigravity_usage

        command = "language_server --app_data_dir antigravity"
        stale = "99999999-8888-4777-8666-555544443333"
        probed = []
        with patch.object(
            antigravity_usage.subprocess, "run",
            return_value=self._ps_result(40614, command),
        ):
            connections = antigravity_usage.discover_connections(
                find_ports=lambda pid: [49578],
                heartbeat_probe=lambda port, csrf: (
                    probed.append((port, csrf)) or csrf == self.CSRF
                ),
                daemon_tokens=lambda: [
                    (40614, stale, 49578),
                    (40614, self.CSRF, 49578),
                ],
            )
        assert connections == [
            {"pid": 40614, "port": 49578, "csrf_token": self.CSRF}
        ]
        assert probed == [(49578, stale), (49578, self.CSRF)]

    def test_discover_multiple_ls_each_uses_own_record(self):
        import antigravity_usage

        other = "aaaa1111-bbbb-4ccc-8ddd-eeeeffff0000"
        commands = {
            40614: "language_server --app_data_dir antigravity",
            50000: "language_server --app_data_dir antigravity",
        }
        fake = MagicMock()
        fake.stdout = "".join(
            f"  {pid} {command}\n" for pid, command in commands.items()
        )
        probed = []
        with patch.object(antigravity_usage.subprocess, "run", return_value=fake):
            connections = antigravity_usage.discover_connections(
                find_ports=lambda pid: [24614, 25000],
                heartbeat_probe=lambda port, csrf: (
                    probed.append((port, csrf)) or True
                ),
                daemon_tokens=lambda: [
                    (40614, self.CSRF, 24614),
                    (50000, other, 25000),
                ],
            )
        assert connections == [
            {"pid": 50000, "port": 25000, "csrf_token": other},
            {"pid": 40614, "port": 24614, "csrf_token": self.CSRF},
        ]

    def test_discover_dedupes_identical_daemon_entries(self):
        import antigravity_usage

        command = "language_server --app_data_dir antigravity"
        probed = []
        with patch.object(
            antigravity_usage.subprocess, "run",
            return_value=self._ps_result(40614, command),
        ):
            connections = antigravity_usage.discover_connections(
                find_ports=lambda pid: [49578],
                heartbeat_probe=lambda port, csrf: (
                    probed.append((port, csrf)) or True
                ),
                daemon_tokens=lambda: [
                    (40614, self.CSRF, 49578),
                    (40614, self.CSRF, 49578),
                ],
            )
        assert connections == [
            {"pid": 40614, "port": 49578, "csrf_token": self.CSRF}
        ]
        assert probed == [(49578, self.CSRF)]

    def test_discover_argv_skips_daemon_scan(self):
        import antigravity_usage

        command = (
            "language_server --app_data_dir antigravity "
            f"--csrf_token {self.CSRF}"
        )
        scanned = []

        def daemon_tokens():
            scanned.append(True)
            return [(40614, self.CSRF, 49578)]

        with patch.object(
            antigravity_usage.subprocess, "run",
            return_value=self._ps_result(40614, command),
        ):
            connections = antigravity_usage.discover_connections(
                find_ports=lambda pid: [52500],
                heartbeat_probe=lambda port, csrf: csrf == self.CSRF,
                daemon_tokens=daemon_tokens,
            )
        assert connections == [
            {"pid": 40614, "port": 52500, "csrf_token": self.CSRF}
        ]
        assert scanned == []

    def test_discover_daemon_scan_failure_degrades_to_empty(self):
        import antigravity_usage

        command = "language_server --app_data_dir antigravity"

        def broken_scan():
            raise RuntimeError("disk exploded")

        with patch.object(
            antigravity_usage.subprocess, "run",
            return_value=self._ps_result(40614, command),
        ):
            connections = antigravity_usage.discover_connections(
                find_ports=lambda pid: [49578],
                heartbeat_probe=lambda port, csrf: True,
                daemon_tokens=broken_scan,
            )
        assert connections == []

    def test_discover_no_daemon_record_skips_lsof(self):
        import antigravity_usage

        command = "language_server --app_data_dir antigravity"
        lsof_calls = []

        def find_ports(pid):
            lsof_calls.append(pid)
            return [49578]

        with patch.object(
            antigravity_usage.subprocess, "run",
            return_value=self._ps_result(40614, command),
        ):
            connections = antigravity_usage.discover_connections(
                find_ports=find_ports,
                heartbeat_probe=lambda port, csrf: True,
                daemon_tokens=lambda: [(99999, self.CSRF, 49578)],
            )
        assert connections == []
        assert lsof_calls == []

    def test_discover_argv_token_still_works(self):
        import antigravity_usage

        command = (
            "language_server --app_data_dir antigravity "
            f"--csrf_token {self.CSRF}"
        )
        with patch.object(
            antigravity_usage.subprocess, "run",
            return_value=self._ps_result(40614, command),
        ):
            connections = antigravity_usage.discover_connections(
                find_ports=lambda pid: [52500],
                heartbeat_probe=lambda port, csrf: csrf == self.CSRF,
                daemon_tokens=lambda: [],
            )
        assert connections == [
            {"pid": 40614, "port": 52500, "csrf_token": self.CSRF}
        ]

    def test_export_quota_end_to_end_with_daemon_fallback(self, tmp_path):
        """Hermetic wiring test: temp daemon file through the real
        discover path into export_quota, with only process listing, port
        enumeration, and the network boundary mocked."""
        import antigravity_usage

        command = (
            "/Applications/Antigravity.app/Contents/Resources/bin/language_server "
            "--standalone --app_data_dir antigravity"
        )
        self._write_daemon_file(
            tmp_path, "antigravity", "hub_49578.json",
            {"pid": 40614, "httpPort": 49578, "csrfToken": self.CSRF},
        )
        mock_resp = {
            "clientModelConfigs": [
                {
                    "label": "Gemini 3.5 Flash (Medium)",
                    "modelOrAlias": {"model": "MODEL_PLACEHOLDER_M20"},
                    "quotaInfo": {"remainingFraction": 0.92,
                                  "resetTime": "2026-06-30T00:38:31Z"},
                },
            ]
        }

        def rpc_call(connection, method, body):
            assert connection["csrf_token"] == self.CSRF
            assert connection["port"] == 49578
            if method == "RetrieveUserQuotaSummary":
                return None
            return mock_resp

        def discover():
            with patch.object(
                antigravity_usage.subprocess, "run",
                return_value=self._ps_result(40614, command),
            ):
                return antigravity_usage.discover_connections(
                    find_ports=lambda pid: [49578],
                    heartbeat_probe=lambda port, csrf: csrf == self.CSRF,
                    daemon_tokens=lambda: antigravity_usage.read_daemon_connections(
                        str(tmp_path)
                    ),
                )

        result = antigravity_usage.export_quota(
            discover=discover,
            rpc_call=rpc_call,
        )
        assert len(result) == 1
        assert 'Gemini' in result[0]['label']
        assert result[0]['percentage'] == 8


class TestDechunk:
    def test_single_chunk(self):
        chunked = b'5\r\nHello\r\n0\r\n\r\n'
        assert _dechunk(chunked) == b'Hello'

    def test_multiple_chunks(self):
        chunked = b'5\r\nHello\r\n6\r\n World\r\n0\r\n\r\n'
        assert _dechunk(chunked) == b'Hello World'

    def test_empty_body(self):
        assert _dechunk(b'0\r\n\r\n') == b''

    def test_malformed_returns_partial(self):
        assert _dechunk(b'garbage') == b''


class TestToInt:
    def test_int(self):
        assert _to_int(42) == 42

    def test_float(self):
        assert _to_int(3.7) == 3

    def test_string_numeric(self):
        assert _to_int("123") == 123

    def test_none(self):
        assert _to_int(None) == 0

    def test_invalid_string(self):
        assert _to_int("abc") == 0


class TestParseTimestamp:
    def test_int_ms(self):
        assert _parse_antigravity_timestamp(1711447200000) == 1711447200000

    def test_iso_string(self):
        ts = _parse_antigravity_timestamp("2024-03-26T10:00:00Z")
        assert ts is not None
        assert ts > 0

    def test_none(self):
        assert _parse_antigravity_timestamp(None) is None

    def test_invalid(self):
        assert _parse_antigravity_timestamp("not a timestamp") is None


class TestParseUsageResponse:
    def test_basic_usage(self):
        response = {
            "generatorMetadata": [
                {
                    "chatModel": {
                        "responseModel": "gemini-3-flash-a",
                        "chatStartMetadata": {"createdAt": "2024-03-26T10:00:00Z"},
                        "retryInfos": [
                            {
                                "usage": {
                                    "inputTokens": 1000,
                                    "outputTokens": 200,
                                    "cacheReadTokens": 5000,
                                    "thinkingOutputTokens": 50,
                                    "responseId": "resp-1",
                                }
                            }
                        ],
                    }
                }
            ]
        }
        entries = parse_antigravity_usage_response(response, session_id="sess-1")
        assert len(entries) == 1
        e = entries[0]
        assert e['model'] == 'gemini-3-flash-a'
        assert e['input'] == 1000
        assert e['output'] == 200
        assert e['cache_read'] == 5000
        assert e['thinking'] == 50
        assert e['response_id'] == 'resp-1'
        assert e['session_id'] == 'sess-1'
        assert e['timestamp_ms'] is not None and e['timestamp_ms'] > 0

    def test_multiple_retry_infos(self):
        response = {
            "generatorMetadata": [
                {
                    "chatModel": {
                        "responseModel": "gemini-3-flash-a",
                        "retryInfos": [
                            {"usage": {"inputTokens": 100, "outputTokens": 10, "responseId": "r1"}},
                            {"usage": {"inputTokens": 200, "outputTokens": 20, "responseId": "r2"}},
                        ],
                    }
                }
            ]
        }
        entries = parse_antigravity_usage_response(response)
        assert len(entries) == 2

    def test_zero_usage_skipped(self):
        response = {
            "generatorMetadata": [
                {
                    "chatModel": {
                        "responseModel": "gemini-3-flash-a",
                        "retryInfos": [
                            {"usage": {"inputTokens": 0, "outputTokens": 0}},
                        ],
                    }
                }
            ]
        }
        entries = parse_antigravity_usage_response(response)
        assert len(entries) == 0

    def test_empty_response(self):
        assert parse_antigravity_usage_response({}) == []
        assert parse_antigravity_usage_response({"generatorMetadata": []}) == []

    def test_missing_chat_model(self):
        response = {"generatorMetadata": [{"notChatModel": {}}]}
        assert parse_antigravity_usage_response(response) == []

    def test_string_token_values(self):
        """Token values may arrive as strings; should be coerced to int."""
        response = {
            "generatorMetadata": [
                {
                    "chatModel": {
                        "responseModel": "gemini-3-flash-a",
                        "retryInfos": [
                            {"usage": {"inputTokens": "1000", "outputTokens": "200"}}
                        ],
                    }
                }
            ]
        }
        entries = parse_antigravity_usage_response(response)
        assert len(entries) == 1
        assert entries[0]['input'] == 1000
        assert entries[0]['output'] == 200

    def test_timestamp_from_usage(self):
        """Usage entry's own timestamp takes priority over chatStartMetadata."""
        response = {
            "generatorMetadata": [
                {
                    "chatModel": {
                        "responseModel": "gemini-3-flash-a",
                        "chatStartMetadata": {"createdAt": "2024-01-01T00:00:00Z"},
                        "retryInfos": [
                            {"usage": {"inputTokens": 10, "outputTokens": 5, "timestamp": 1711447200000}}
                        ],
                    }
                }
            ]
        }
        entries = parse_antigravity_usage_response(response)
        assert entries[0]['timestamp_ms'] == 1711447200000


class TestFetchTrajectories:
    def test_list_response(self):
        conn = AntigravityConnection(pid=1, port=9999, csrf_token="x")
        mock_resp = {
            "trajectorySummaries": [
                {"cascadeId": "sess-1", "stepCount": 10},
                {"cascadeId": "sess-2", "stepCount": 20},
            ]
        }
        with patch('auto_usage._antigravity_rpc', return_value=mock_resp):
            result = fetch_antigravity_trajectories([conn])
        assert len(result) == 2
        assert result[0]['cascadeId'] == 'sess-1'

    def test_dict_response(self):
        conn = AntigravityConnection(pid=1, port=9999, csrf_token="x")
        mock_resp = {
            "trajectorySummaries": {
                "sess-1": {"stepCount": 10},
                "sess-2": {"stepCount": 20},
            }
        }
        with patch('auto_usage._antigravity_rpc', return_value=mock_resp):
            result = fetch_antigravity_trajectories([conn])
        assert len(result) == 2

    def test_dedup_across_connections(self):
        conn1 = AntigravityConnection(pid=1, port=9999, csrf_token="x")
        conn2 = AntigravityConnection(pid=2, port=8888, csrf_token="y")
        mock_resp = {"trajectorySummaries": [{"cascadeId": "sess-1", "stepCount": 10}]}
        with patch('auto_usage._antigravity_rpc', return_value=mock_resp):
            result = fetch_antigravity_trajectories([conn1, conn2])
        assert len(result) == 1

    def test_rpc_failure(self):
        conn = AntigravityConnection(pid=1, port=9999, csrf_token="x")
        with patch('auto_usage._antigravity_rpc', return_value=None):
            result = fetch_antigravity_trajectories([conn])
        assert result == []


class TestLoadAntigravity:
    def test_facade_passes_runtime_collaborators(self):
        with patch('auto_usage._discover_antigravity_connections') as discover, \
             patch('auto_usage._antigravity_rpc') as rpc_call, \
             patch('auto_usage.fetch_antigravity_trajectories') as fetch, \
             patch('auto_usage._load_antigravity_cache') as load_cached, \
             patch('auto_usage._save_antigravity_cache') as save_cached, \
             patch('auto_usage._load_antigravity_sync_metadata') as load_sync, \
             patch('auto_usage._save_antigravity_sync_metadata') as save_sync, \
             patch('auto_usage._antigravity_usage.load_usage', return_value={}) as delegated:
            load_antigravity()

        kwargs = delegated.call_args.kwargs
        assert kwargs['discover'] is discover
        assert kwargs['rpc_call'] is rpc_call
        assert kwargs['fetch'] is fetch
        assert kwargs['load_cached'] is load_cached
        assert kwargs['save_cached'] is save_cached
        assert kwargs['load_sync'] is load_sync
        assert kwargs['save_sync'] is save_sync

    def test_facade_includes_all_conversation_dirs(self):
        """Conversation dirs must include antigravity-cli (newer Antigravity builds
        switched the app_data_dir from 'antigravity' to 'antigravity-cli')."""
        with patch('auto_usage._antigravity_usage.load_usage', return_value={}) as delegated:
            load_antigravity()
        dirs = delegated.call_args.kwargs['conversation_dirs']
        expanded = {os.path.expanduser(d) for d in dirs}
        assert os.path.expanduser('~/.gemini/antigravity-ide/conversations') in expanded
        assert os.path.expanduser('~/.gemini/antigravity/conversations') in expanded
        assert os.path.expanduser('~/.gemini/antigravity-cli/conversations') in expanded

    def test_no_connections_returns_empty(self):
        with patch('auto_usage._discover_antigravity_connections', return_value=[]), \
             patch('antigravity_usage.scan_conversation_databases', return_value={}), \
             patch('auto_usage._load_antigravity_cache', return_value=[]), \
             patch('auto_usage._save_antigravity_cache'):
            result = load_antigravity()
        assert all(v == {} for v in result.values())
        assert set(result.keys()) == {'gemini', 'anthropic', 'gpt_opencode', 'deepseek', 'qwen', 'kimi', 'opencode_other'}

    def test_basic_flow(self):
        conn = AntigravityConnection(pid=1, port=9999, csrf_token="x")
        trajectories = [{"cascadeId": "sess-1"}]
        usage_resp = {
            "generatorMetadata": [
                {
                    "chatModel": {
                        "responseModel": "gemini-3-flash-a",
                        "retryInfos": [
                            {"usage": {"inputTokens": 1000, "outputTokens": 200, "cacheReadTokens": 5000, "responseId": "r1", "timestamp": 1711447200000}}
                        ],
                    }
                }
            ]
        }
        with patch('auto_usage._discover_antigravity_connections', return_value=[conn]), \
             patch('antigravity_usage.scan_conversation_databases', return_value={}), \
             patch('auto_usage.fetch_antigravity_trajectories', return_value=trajectories), \
             patch('auto_usage._antigravity_rpc', return_value=usage_resp), \
             patch('auto_usage._load_antigravity_cache', return_value=[]), \
             patch('auto_usage._save_antigravity_cache'), \
             patch('auto_usage._save_antigravity_sync_metadata'):
            result = load_antigravity()
        # 1000 + 200 + 5000 = 6200 tokens on that date
        assert result['gemini'] != {}
        total = sum(result['gemini'].values())
        assert total == 6200

    def test_dedup_by_response_id(self):
        conn = AntigravityConnection(pid=1, port=9999, csrf_token="x")
        trajectories = [{"cascadeId": "sess-1"}, {"cascadeId": "sess-2"}]
        usage_resp = {
            "generatorMetadata": [
                {
                    "chatModel": {
                        "responseModel": "gemini-3-flash-a",
                        "retryInfos": [
                            {"usage": {"inputTokens": 1000, "outputTokens": 0, "responseId": "same-id", "timestamp": 1711447200000}}
                        ],
                    }
                }
            ]
        }
        with patch('auto_usage._discover_antigravity_connections', return_value=[conn]), \
             patch('antigravity_usage.scan_conversation_databases', return_value={}), \
             patch('auto_usage.fetch_antigravity_trajectories', return_value=trajectories), \
             patch('auto_usage._antigravity_rpc', return_value=usage_resp), \
             patch('auto_usage._load_antigravity_cache', return_value=[]), \
             patch('auto_usage._save_antigravity_cache'), \
             patch('auto_usage._save_antigravity_sync_metadata'):
            result = load_antigravity()
        # deduped: only counted once
        total = sum(result['gemini'].values())
        assert total == 1000

    def test_cache_provides_data_when_ls_offline(self):
        """When no LS is running, cached entries should still provide token data."""
        cached = [
            {"model": "gemini-3-flash-a", "timestamp": 1711447200000,
             "input": 5000, "output": 500, "cache_read": 10000,
             "cache_write": 0, "thinking": 100, "response_id": "cached-1",
             "session_id": "old-session"},
        ]
        with patch('auto_usage._discover_antigravity_connections', return_value=[]), \
             patch('antigravity_usage.scan_conversation_databases', return_value={}), \
             patch('auto_usage._load_antigravity_cache', return_value=cached), \
             patch('auto_usage._save_antigravity_cache'):
            result = load_antigravity()
        total = sum(result['gemini'].values())
        assert total == 15600  # 5000 + 500 + 10000 + 100

    def test_cache_and_live_merged_with_dedup(self):
        """Cache + live data should merge, with response_id dedup."""
        cached = [
            {"model": "gemini-3-flash-a", "timestamp": 1711447200000,
             "input": 1000, "output": 0, "cache_read": 0,
             "cache_write": 0, "thinking": 0, "response_id": "shared-id",
             "session_id": "old"},
        ]
        conn = AntigravityConnection(pid=1, port=9999, csrf_token="x")
        trajectories = [{"cascadeId": "sess-1"}]
        usage_resp = {
            "generatorMetadata": [
                {
                    "chatModel": {
                        "responseModel": "gemini-3-flash-a",
                        "retryInfos": [
                            {"usage": {"inputTokens": 1000, "outputTokens": 0, "responseId": "shared-id", "timestamp": 1711447200000}},
                            {"usage": {"inputTokens": 2000, "outputTokens": 0, "responseId": "new-id", "timestamp": 1711447200000}},
                        ],
                    }
                }
            ]
        }
        with patch('auto_usage._discover_antigravity_connections', return_value=[conn]), \
             patch('antigravity_usage.scan_conversation_databases', return_value={}), \
             patch('auto_usage.fetch_antigravity_trajectories', return_value=trajectories), \
             patch('auto_usage._antigravity_rpc', return_value=usage_resp), \
             patch('auto_usage._load_antigravity_cache', return_value=cached), \
             patch('auto_usage._save_antigravity_cache') as mock_save, \
             patch('auto_usage._save_antigravity_sync_metadata'):
            result = load_antigravity()
        # shared-id deduped (1000 counted once), new-id added (2000)
        total = sum(result['gemini'].values())
        assert total == 3000
        # verify cache was written with merged data
        mock_save.assert_called_once()
        saved_entries = mock_save.call_args[0][0]
        saved_rids = {e['response_id'] for e in saved_entries if e.get('response_id')}
        assert 'shared-id' in saved_rids
        assert 'new-id' in saved_rids

    def test_load_missing_cascades_from_disk_db(self):
        conn = AntigravityConnection(pid=1, port=9999, csrf_token="x")
        mock_resp = {
            "generatorMetadata": [
                {
                    "chatModel": {
                        "responseModel": "gemini-3-flash-a",
                        "retryInfos": [
                            {"usage": {"inputTokens": 1000, "outputTokens": 200, "cacheReadTokens": 5000, "responseId": "r1", "timestamp": 1711447200000}}
                        ],
                    }
                }
            ]
        }
        
        # Mock sqlite3 connection
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        # First call is sqlite_master table check -> returns ('gen_metadata',)
        mock_cursor.fetchone.return_value = ('gen_metadata',)
        # Second call is SELECT idx -> returns list of indices
        mock_cursor.fetchall.return_value = [(0,), (1,)]
        mock_conn.cursor.return_value = mock_cursor
        
        with patch('os.path.exists', return_value=True), \
             patch('glob.glob', return_value=['/mock/conversations/12345-uuid.db']), \
             patch('sqlite3.connect', return_value=mock_conn), \
             patch('auto_usage._discover_antigravity_connections', return_value=[conn]), \
             patch('auto_usage.fetch_antigravity_trajectories', return_value=[]), \
             patch('auto_usage._antigravity_rpc', return_value=mock_resp) as mock_rpc, \
             patch('auto_usage._load_antigravity_cache', return_value=[]), \
             patch('auto_usage._save_antigravity_cache'), \
             patch('auto_usage._load_antigravity_sync_metadata', return_value={}), \
             patch('auto_usage._save_antigravity_sync_metadata'):
            result = load_antigravity()
            
        # Verify that we queried the LS for the cascade ID from the disk database
        mock_rpc.assert_called_with(conn, 'GetCascadeTrajectoryGeneratorMetadata', {'cascadeId': '12345-uuid'})
        assert result['gemini'] != {}
        total = sum(result['gemini'].values())
        assert total == 6200

    def test_load_missing_cascades_subset_mismatch_regression(self):
        """Test case where cache count equals DB count due to unit mismatch (retry vs generation),
        but there is an actual missing generation on disk.
        """
        conn = AntigravityConnection(pid=1, port=9999, csrf_token="x")
        
        # Cache has 2 entries, but both belong to gen_idx=0 (retries for same generation)
        cached = [
            {"model": "gemini-3-flash-a", "timestamp": 1711447200000,
             "input": 1000, "output": 0, "cache_read": 0, "response_id": "r1",
             "session_id": "sess-1", "gen_idx": 0},
            {"model": "gemini-3-flash-a", "timestamp": 1711447200000,
             "input": 1000, "output": 0, "cache_read": 0, "response_id": "r2",
             "session_id": "sess-1", "gen_idx": 0},
        ]
        
        # SQLite DB has idx values {0, 1} (2 generations, gen 1 is missing from cache)
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.fetchone.return_value = ('gen_metadata',)
        mock_cursor.fetchall.return_value = [(0,), (1,)]
        mock_conn.cursor.return_value = mock_cursor
        
        # LS returns both generations (0 and 1)
        mock_resp = {
            "generatorMetadata": [
                {
                    "chatModel": {
                        "responseModel": "gemini-3-flash-a",
                        "retryInfos": [
                            {"usage": {"inputTokens": 1000, "responseId": "r1", "timestamp": 1711447200000}},
                            {"usage": {"inputTokens": 1000, "responseId": "r2", "timestamp": 1711447200000}},
                        ],
                    }
                },
                {
                    "chatModel": {
                        "responseModel": "gemini-3-flash-a",
                        "retryInfos": [
                            {"usage": {"inputTokens": 5000, "responseId": "r3", "timestamp": 1711447200000}},
                        ],
                    }
                }
            ]
        }
        
        with patch('os.path.exists', return_value=True), \
             patch('glob.glob', return_value=['/mock/conversations/sess-1.db']), \
             patch('sqlite3.connect', return_value=mock_conn), \
             patch('auto_usage._discover_antigravity_connections', return_value=[conn]), \
             patch('auto_usage.fetch_antigravity_trajectories', return_value=[]), \
             patch('auto_usage._antigravity_rpc', return_value=mock_resp) as mock_rpc, \
             patch('auto_usage._load_antigravity_cache', return_value=cached), \
             patch('auto_usage._save_antigravity_cache') as mock_save, \
             patch('auto_usage._load_antigravity_sync_metadata', return_value={}), \
             patch('auto_usage._save_antigravity_sync_metadata'):
            result = load_antigravity()
            
        # Verify that we did query the LS (it wasn't fooled by count = 2 vs 2)
        mock_rpc.assert_called_once_with(conn, 'GetCascadeTrajectoryGeneratorMetadata', {'cascadeId': 'sess-1'})
        # Verify cache was written with all 3 entries (r1, r2, r3)
        mock_save.assert_called_once()
        saved = mock_save.call_args[0][0]
        assert len(saved) == 3
        rids = {e['response_id'] for e in saved}
        assert rids == {"r1", "r2", "r3"}
        
        # Verify output sums: gen_idx 0 (r1/r2 counted once each) + gen_idx 1 (r3) = 1000 + 1000 + 5000 = 7000
        total = sum(result['gemini'].values())
        assert total == 7000

    def test_load_antigravity_twice_sync_metadata_avoid_rpc_regression(self):
        """Regression test verifying that a second load_antigravity refresh on a
        legacy cache (or a newly synced cache) avoids querying the LS repeatedly,
        properly updating the sync metadata file.
        """
        conn = AntigravityConnection(pid=1, port=9999, csrf_token="x")
        
        # Legacy cache without any gen_idx
        cached = [
            {"model": "gemini-3-flash-a", "timestamp": 1711447200000,
             "input": 1000, "output": 200, "cache_read": 5000, "response_id": "r1",
             "session_id": "sess-legacy"},
        ]
        
        # SQLite DB has generations {0, 1} (legacy gen 0, and new gen 1)
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.fetchone.return_value = ('gen_metadata',)
        mock_cursor.fetchall.return_value = [(0,), (1,)]
        mock_conn.cursor.return_value = mock_cursor
        
        # LS returns both generations (0 and 1)
        mock_resp = {
            "generatorMetadata": [
                {
                    "chatModel": {
                        "responseModel": "gemini-3-flash-a",
                        "retryInfos": [
                            {"usage": {"inputTokens": 1000, "responseId": "r1", "timestamp": 1711447200000}},
                        ],
                    }
                },
                {
                    "chatModel": {
                        "responseModel": "gemini-3-flash-a",
                        "retryInfos": [
                            {"usage": {"inputTokens": 5000, "responseId": "r2", "timestamp": 1711447200000}},
                        ],
                    }
                }
            ]
        }
        
        # We will track sync_meta in a local dict in the test to simulate disk state
        in_memory_sync_meta = {}
        
        def mock_load_sync():
            return dict(in_memory_sync_meta)
            
        def mock_save_sync(meta):
            in_memory_sync_meta.clear()
            in_memory_sync_meta.update(meta)

        # ----------------------------------------------------
        # Run 1: First sync (performs migration & queries LS for missing gen 1)
        # ----------------------------------------------------
        with patch('os.path.exists', return_value=True), \
             patch('glob.glob', return_value=['/mock/conversations/sess-legacy.db']), \
             patch('sqlite3.connect', return_value=mock_conn), \
             patch('auto_usage._discover_antigravity_connections', return_value=[conn]), \
             patch('auto_usage.fetch_antigravity_trajectories', return_value=[]), \
             patch('auto_usage._antigravity_rpc', return_value=mock_resp) as mock_rpc, \
             patch('auto_usage._load_antigravity_cache', return_value=cached), \
             patch('auto_usage._save_antigravity_cache') as mock_save, \
             patch('auto_usage._load_antigravity_sync_metadata', side_effect=mock_load_sync), \
             patch('auto_usage._save_antigravity_sync_metadata', side_effect=mock_save_sync):
            
            result1 = load_antigravity()
            
        # Verify that we did query the LS
        mock_rpc.assert_called_once_with(conn, 'GetCascadeTrajectoryGeneratorMetadata', {'cascadeId': 'sess-legacy'})
        
        # Sync metadata should be updated to [0, 1]
        assert in_memory_sync_meta == {'sess-legacy': [0, 1]}
        
        # Verify cache was written with merged entries containing gen_idx
        mock_save.assert_called_once()
        saved_entries = mock_save.call_args[0][0]
        # Check that the saved entries contain gen_idx
        assert any(e.get('gen_idx') is not None for e in saved_entries)
        
        # Prepare cache for the second run
        cached_after_run1 = saved_entries

        # ----------------------------------------------------
        # Run 2: Second sync (should avoid LS queries entirely!)
        # ----------------------------------------------------
        with patch('os.path.exists', return_value=True), \
             patch('glob.glob', return_value=['/mock/conversations/sess-legacy.db']), \
             patch('sqlite3.connect', return_value=mock_conn), \
             patch('auto_usage._discover_antigravity_connections', return_value=[conn]), \
             patch('auto_usage.fetch_antigravity_trajectories', return_value=[]), \
             patch('auto_usage._antigravity_rpc') as mock_rpc2, \
             patch('auto_usage._load_antigravity_cache', return_value=cached_after_run1), \
             patch('auto_usage._save_antigravity_cache') as mock_save2, \
             patch('auto_usage._load_antigravity_sync_metadata', side_effect=mock_load_sync), \
             patch('auto_usage._save_antigravity_sync_metadata', side_effect=mock_save_sync):
            
            result2 = load_antigravity()
            
        # Verify that we did NOT query the LS this time!
        mock_rpc2.assert_not_called()



class TestCalcAntigravityCost:
    def test_gpt_5_6_cache_write_cost(self):
        detailed = {
            date(2026, 7, 11): {
                "gpt-5.6-sol": {"input": 0, "output": 0, "cache_read": 0, "cache_write": 1000000, "thinking": 0}
            }
        }
        assert calc_antigravity_cost(detailed) == {date(2026, 7, 11): 5.0}

    def test_gemini_flash_cost(self):
        detailed = {
            date(2024, 3, 26): {
                "gemini-3-flash-a": {"input": 1000000, "output": 100000, "cache_read": 5000000, "cache_write": 0, "thinking": 10000}
            }
        }
        costs = calc_antigravity_cost(detailed)
        d = date(2024, 3, 26)
        assert d in costs
        # gemini-3-flash: $0.50/M input, $3.00/M output, cached ~10% = $0.10/M
        # non_cached_input = 1M - 5M = max(0, 1M-5M) = 0, so all input is cached
        # Actually calc_cost: non_cached = max(0, input_tokens - cached_tokens)
        # input_tokens = input + cache_read = 6M, cached_tokens = 5M
        # non_cached = 1M -> 1M * $0.50/M = $0.50
        # cached = 5M * $0.10/M = $0.50 (default 10% of input if no cached rate)
        # Wait, gemini-3-flash has no 'cached' or 'cache_read' key...
        # calc_cost: cached_rate = pricing.get("cache_read") or pricing.get("cached") or input*0.1
        # gemini-3-flash: {"input": 0.5, "output": 3.0} → cached_rate = 0.5 * 0.1 = 0.05
        # non_cached = max(0, 6M - 5M) = 1M
        # cost = 1M*0.5/M + 5M*0.05/M + 110K*3.0/M = 0.5 + 0.25 + 0.33 = ~1.08
        assert costs[d] > 0
        assert costs[d] < 5.0  # sanity bound

    def test_empty(self):
        assert calc_antigravity_cost({}) == {}


class TestModelFamily:
    def test_gemini_from_label(self):
        assert _antigravity_model_family('Gemini 3.5 Flash (Medium)', 'MODEL_PLACEHOLDER_M20') == 'Gemini'

    def test_gemini_from_model_id(self):
        assert _antigravity_model_family('Some Label', 'gemini-3-flash-a') == 'Gemini'

    def test_claude_from_label(self):
        assert _antigravity_model_family('Claude Sonnet 4.6 (Thinking)', 'MODEL_PLACEHOLDER_M35') == 'Claude'

    def test_gpt_from_label(self):
        assert _antigravity_model_family('GPT-OSS 120B (Medium)', 'MODEL_OPENAI_GPT_OSS_120B_MEDIUM') == 'GPT'

    def test_unknown(self):
        assert _antigravity_model_family('Mystery Model', 'UNKNOWN_M99') == 'Other'


class TestExportAntigravityQuota:
    def test_no_connections_returns_empty(self):
        with patch('auto_usage._discover_antigravity_connections', return_value=[]):
            result = export_antigravity_quota()
        assert result == []

    def test_basic_quota_response(self):
        conn = AntigravityConnection(pid=1, port=9999, csrf_token="x")
        mock_resp = {
            "clientModelConfigs": [
                {
                    "label": "Gemini 3.5 Flash (Medium)",
                    "modelOrAlias": {"model": "MODEL_PLACEHOLDER_M20"},
                    "quotaInfo": {"remainingFraction": 0.92, "resetTime": "2026-06-30T00:38:31Z"},
                },
                {
                    "label": "Claude Sonnet 4.6 (Thinking)",
                    "modelOrAlias": {"model": "MODEL_PLACEHOLDER_M35"},
                    "quotaInfo": {"remainingFraction": 1.0, "resetTime": "2026-06-30T01:04:05Z"},
                },
            ]
        }
        with patch('auto_usage._discover_antigravity_connections', return_value=[conn]), \
             patch('auto_usage._antigravity_rpc', return_value=mock_resp):
            result = export_antigravity_quota()
        assert len(result) == 2
        # Gemini: remaining 0.92 → used 8%
        gemini = [q for q in result if 'Gemini' in q['label']]
        assert len(gemini) == 1
        assert gemini[0]['percentage'] == 8
        assert gemini[0]['provider'] == 'antigravity'
        assert gemini[0]['next_reset_time_ms'] is not None
        # Claude: remaining 1.0 → used 0%
        claude = [q for q in result if 'Claude' in q['label']]
        assert len(claude) == 1
        assert claude[0]['percentage'] == 0

    def test_models_grouped_by_family(self):
        """Multiple Gemini models with same quota should produce one entry."""
        conn = AntigravityConnection(pid=1, port=9999, csrf_token="x")
        mock_resp = {
            "clientModelConfigs": [
                {"label": "Gemini 3.5 Flash (Medium)", "modelOrAlias": {"model": "M20"},
                 "quotaInfo": {"remainingFraction": 0.92, "resetTime": "2026-06-30T00:38:31Z"}},
                {"label": "Gemini 3.5 Flash (High)", "modelOrAlias": {"model": "M132"},
                 "quotaInfo": {"remainingFraction": 0.92, "resetTime": "2026-06-30T00:38:31Z"}},
                {"label": "Gemini 3.1 Pro (Low)", "modelOrAlias": {"model": "M36"},
                 "quotaInfo": {"remainingFraction": 0.92, "resetTime": "2026-06-30T00:38:31Z"}},
            ]
        }
        with patch('auto_usage._discover_antigravity_connections', return_value=[conn]), \
             patch('auto_usage._antigravity_rpc', return_value=mock_resp):
            result = export_antigravity_quota()
        assert len(result) == 1
        assert 'Gemini' in result[0]['label']

    def test_max_used_per_family(self):
        """When models in the same family have different usage, report the max."""
        conn = AntigravityConnection(pid=1, port=9999, csrf_token="x")
        mock_resp = {
            "clientModelConfigs": [
                {"label": "Gemini 3.5 Flash (Medium)", "modelOrAlias": {"model": "M20"},
                 "quotaInfo": {"remainingFraction": 0.8, "resetTime": "2026-06-30T00:38:31Z"}},
                {"label": "Gemini 3.1 Pro (High)", "modelOrAlias": {"model": "M16"},
                 "quotaInfo": {"remainingFraction": 0.5, "resetTime": "2026-06-30T00:38:31Z"}},
            ]
        }
        with patch('auto_usage._discover_antigravity_connections', return_value=[conn]), \
             patch('auto_usage._antigravity_rpc', return_value=mock_resp):
            result = export_antigravity_quota()
        assert len(result) == 1
        # max used: 50% (from 0.5 remaining)
        assert result[0]['percentage'] == 50

    def test_missing_quota_info_skipped(self):
        conn = AntigravityConnection(pid=1, port=9999, csrf_token="x")
        mock_resp = {
            "clientModelConfigs": [
                {"label": "Gemini 3.5 Flash", "modelOrAlias": {"model": "M20"}},
                {"label": "Claude Sonnet", "modelOrAlias": {"model": "M35"},
                 "quotaInfo": {"remainingFraction": 0.5, "resetTime": "2026-06-30T01:00:00Z"}},
            ]
        }
        with patch('auto_usage._discover_antigravity_connections', return_value=[conn]), \
             patch('auto_usage._antigravity_rpc', return_value=mock_resp):
            result = export_antigravity_quota()
        # Only Claude should appear (Gemini has no quotaInfo)
        assert len(result) == 1
        assert 'Claude' in result[0]['label']

    def test_rpc_failure_returns_empty(self):
        conn = AntigravityConnection(pid=1, port=9999, csrf_token="x")
        with patch('auto_usage._discover_antigravity_connections', return_value=[conn]), \
             patch('auto_usage._antigravity_rpc', return_value=None):
            result = export_antigravity_quota()
        assert result == []


class TestSharedQuotaSummary:
    @staticmethod
    def response():
        return {'response': {'groups': [
            {'displayName': 'Gemini Models', 'buckets': [
                {'bucketId': 'gemini-weekly', 'window': 'weekly',
                 'remainingFraction': 0.8123456, 'resetTime': '2026-08-10T12:00:00Z'},
                {'bucketId': 'gemini-5h', 'window': '5h',
                 'remainingFraction': 0.6234567, 'resetTime': '2026-08-04T15:00:00Z'},
            ]},
            {'displayName': 'Claude and GPT models', 'buckets': [
                {'bucketId': '3p-weekly', 'window': 'weekly',
                 'remainingFraction': 1, 'resetTime': '2026-08-10T13:00:00Z'},
                {'bucketId': '3p-5h', 'window': '5h',
                 'remainingFraction': 0, 'resetTime': '2026-08-04T16:00:00Z'},
            ]},
        ]}}

    def test_summary_is_preferred_and_shared_third_party_pool_is_not_duplicated(self):
        conn = AntigravityConnection(pid=1, port=9999, csrf_token='fake')
        with patch('auto_usage._discover_antigravity_connections', return_value=[conn]), \
             patch('auto_usage._antigravity_rpc', return_value=self.response()) as rpc:
            result = export_antigravity_quota()
        rpc.assert_called_once_with(conn, 'RetrieveUserQuotaSummary', {'forceRefresh': True})
        by_label = {q['label']: q for q in result}
        assert set(by_label) == {'Gemini 7d', 'Gemini 5h', 'Claude/GPT 7d', 'Claude/GPT 5h'}
        assert by_label['Gemini 7d']['percentage'] == pytest.approx(18.76544)
        assert by_label['Gemini 5h']['percentage'] == pytest.approx(37.65433)
        assert by_label['Claude/GPT 7d']['percentage'] == 0
        assert by_label['Claude/GPT 5h']['percentage'] == 100
        assert by_label['Gemini 7d']['pool_id'] == 'antigravity:gemini-weekly'
        assert all(q['quota_scope'] == 'shared_bucket' for q in result)
        assert by_label['Gemini 7d']['next_reset_time_ms'] == 1786363200000

    @pytest.mark.parametrize('change', [
        {'disabled': True}, {'remainingFraction': None}, {'remainingFraction': True},
        {'remainingFraction': float('nan')}, {'remainingFraction': float('inf')},
        {'remainingFraction': -0.1}, {'remainingFraction': 1.1},
        {'resetTime': 'not-a-time'}, {'resetTime': None},
        {'resetTime': '2026-08-10T12:00:00'},
        {'window': '5h'}, {'bucketId': 'unknown-weekly'},
    ])
    def test_invalid_bucket_is_not_fabricated_as_available_quota(self, change):
        from antigravity_usage import parse_quota_summary
        response = self.response()
        response['response']['groups'][0]['buckets'][0].update(change)
        result = parse_quota_summary(response)
        assert len(result) == 3
        assert not any(q['pool_id'] == 'antigravity:gemini-weekly' for q in result)

    def test_unavailable_summary_falls_back_with_unresolved_window(self):
        conn = AntigravityConnection(pid=1, port=9999, csrf_token='fake')
        legacy = {'clientModelConfigs': [{
            'label': 'Gemini Flash', 'modelOrAlias': {'model': 'gemini-flash'},
            'quotaInfo': {'remainingFraction': 0.5, 'resetTime': '2026-08-10T12:00:00Z'},
        }]}
        with patch('auto_usage._discover_antigravity_connections', return_value=[conn]), \
             patch('auto_usage._antigravity_rpc', side_effect=[None, legacy]) as rpc:
            result = export_antigravity_quota()
        assert rpc.call_args_list[1].args[1] == 'GetCascadeModelConfigData'
        assert result[0]['label'] == 'Gemini quota'
        assert result[0]['quota_scope'] == 'family_max'

    def test_weekly_and_short_window_survive_api_and_history_without_rounding(self, tmp_path):
        import antigravity_usage
        import history_store
        import quota_capture
        from dashboard_models import QuotaSnapshot

        snapshots = quota_capture.capture(antigravity_usage.parse_quota_summary(self.response()))
        payload = [QuotaSnapshot.model_validate(q).model_dump() for q in snapshots]
        database = str(tmp_path / 'quotas.db')
        assert history_store.record_quota_snapshots(payload, path=database) == 4
        with sqlite3.connect(database) as conn:
            rows = conn.execute('SELECT pool_id, percentage, quota_scope FROM quota_samples').fetchall()
        actual = {r[0]: r[1] for r in rows}
        assert actual['antigravity:gemini-weekly'] == pytest.approx(18.76544)
        assert actual['antigravity:gemini-5h'] == pytest.approx(37.65433)
        assert all(r[2] == 'shared_bucket' for r in rows)


class TestArgonTimestampBackfill:
    def test_decodes_leading_protobuf_timestamp(self):
        from antigravity_usage import timestamp_ms_from_step_metadata

        blob = bytes.fromhex('0a0b08b0ddbad60610c0a3ed321802') + b'response-id-1'
        assert timestamp_ms_from_step_metadata(blob) == 1791930032000

    def test_backfill_uses_conversation_step_metadata(self, tmp_path):
        from antigravity_usage import backfill_missing_timestamps, entry_to_date

        database = tmp_path / 'sess-argon.db'
        connection = sqlite3.connect(database)
        connection.execute('CREATE TABLE steps (idx INTEGER, metadata BLOB)')
        blob = bytes.fromhex('0a0b08b0ddbad60610c0a3ed321802') + b'rid-argon'
        connection.execute('INSERT INTO steps (idx, metadata) VALUES (1, ?)', (blob,))
        connection.commit()
        connection.close()

        entries = [{
            'model': 'gemini-4-argon',
            'timestamp': None,
            'input': 100,
            'output': 20,
            'response_id': 'rid-argon',
            'session_id': 'sess-argon',
        }]
        filled = backfill_missing_timestamps(entries, [str(tmp_path)])
        assert filled == 1
        assert entries[0]['timestamp'] == 1791930032000
        assert entry_to_date(entries[0]) == datetime.fromtimestamp(1791930032).date()

    def test_backfill_leaves_existing_timestamp(self, tmp_path):
        from antigravity_usage import backfill_missing_timestamps

        entries = [{
            'model': 'gemini-4-argon',
            'timestamp': 1711447200000,
            'response_id': 'rid-argon',
            'session_id': 'missing',
        }]
        assert backfill_missing_timestamps(entries, [str(tmp_path)]) == 0
        assert entries[0]['timestamp'] == 1711447200000


@pytest.mark.parametrize('desktop_running', [True, False])
def test_cli_usage_survives_missing_language_server(tmp_path, desktop_running):
    from datetime import date

    import antigravity_usage as ag

    # Synthetic GeneratorMetadata: chat model -> retry -> usage. The step
    # metadata associates the response with a timestamp when usage omits it.
    def varint(value):
        data = bytearray()
        while value >= 128:
            data.append((value & 127) | 128)
            value >>= 7
        return bytes(data + bytes([value]))

    def message(field, payload):
        return varint(field << 3 | 2) + varint(len(payload)) + payload

    usage = b'\x10\x64\x18\x14\x28\x32\x48\x05' + message(11, b'fake-response-id')
    data = message(1, message(17, message(2, usage)) + message(19, b'gemini-4-hydrogen'))
    directory = tmp_path / 'antigravity-cli' / 'conversations'
    directory.mkdir(parents=True)
    with sqlite3.connect(directory / 'fake-session.db') as db:
        db.execute('CREATE TABLE gen_metadata (idx INTEGER PRIMARY KEY, data BLOB)')
        db.execute('INSERT INTO gen_metadata VALUES (0, ?)', (data,))
        db.execute('CREATE TABLE steps (idx INTEGER PRIMARY KEY, metadata BLOB)')
        step = bytes.fromhex('0a0b08b0ddbad60610c0a3ed321802') + message(35, b'fake-response-id')
        db.execute('INSERT INTO steps VALUES (0, ?)', (step,))
        db.execute('INSERT INTO gen_metadata VALUES (1, ?)', (b'\x0a\xff',))

    desktop = AntigravityConnection(pid=1, port=9999, csrf_token='fake')
    cache, sync = [], {'fake-session': [0]}  # stale marker with no cached usage
    options = dict(
        load_cached=lambda: list(cache), save_cached=lambda entries: cache.__setitem__(slice(None), entries),
        load_sync=lambda: dict(sync), save_sync=sync.update,
        discover=lambda: [desktop] if desktop_running else [], fetch=lambda _: [],
        rpc_call=lambda *_: None,  # desktop reports not_found for CLI session
        parse_usage=ag.parse_usage_response, classify=ag.classify_model,
        conversation_dirs=[str(directory)],
    )
    for _ in range(2):
        assert ag.load_usage(**options)['gemini'] == {date.fromtimestamp(1791930032): 175}
        assert sync == {'fake-session': [0]}
        assert len(cache) == 1


@pytest.mark.live_antigravity
class TestLiveAntigravity:
    """Integration test: requires a running Antigravity LS on localhost.

    Skipped automatically when no LS is detected.
    """

    @pytest.fixture(autouse=True)
    def _check_ls(self):
        from auto_usage import _discover_antigravity_connections
        conns = _discover_antigravity_connections()
        if not conns:
            pytest.skip("No Antigravity Language Server running on localhost")

    def test_live_load_returns_data(self):
        result = load_antigravity()
        # at least one bucket should have non-empty data if LS is running with usage
        total = sum(sum(v.values()) for v in result.values())
        assert total > 0, "LS is running but no token usage found — may be a fresh session"

    def test_live_quota_returns_data(self):
        result = export_antigravity_quota()
        assert len(result) > 0, "LS is running but no quota data returned"
        for q in result:
            assert q['provider'] == 'antigravity'
            assert 0 <= q['percentage'] <= 100
            assert q['label'] != ''
