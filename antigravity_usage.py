"""Google Antigravity IDE usage, cache, and quota integration.

This module contains the provider-specific implementation. ``auto_usage``
remains the compatibility facade and injects its patchable collaborators into
the orchestration functions below.
"""

import glob
import json
import math
import quota_capture
import os
import socket
import sqlite3
import subprocess
import sys
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime
from typing import Callable, TypedDict

from pricing_config import calc_cost_from_parts, get_pricing


DailyTokens = dict[date, int]
DailyCosts = dict[date, float]


class AntigravityConnection(TypedDict):
    pid: int
    port: int
    csrf_token: str


class IngestResult(TypedDict):
    received: int
    new: int
    duplicate: int
    total_cache: int


ANTIGRAVITY_MODEL_PLACEHOLDER_MAP: dict[str, str] = {
    'model_placeholder_m20': 'gemini-3-flash-a',
}


def classify_model(
    model_id: str,
    *,
    placeholder_map: dict[str, str] | None = None,
) -> str:
    """Map an Antigravity LS model ID to a dashboard bucket name."""
    model = (model_id or '').lower().strip()
    if not model:
        return 'opencode_other'
    if model.startswith('model_placeholder_'):
        resolved = (placeholder_map or ANTIGRAVITY_MODEL_PLACEHOLDER_MAP).get(model)
        if resolved:
            model = resolved
        else:
            print(
                f"Antigravity: unknown model placeholder {model_id!r}, "
                "defaulting to gemini bucket",
                file=sys.stderr,
            )
            return 'gemini'
    if 'gemini' in model:
        return 'gemini'
    if 'claude' in model:
        return 'anthropic'
    if 'gpt' in model:
        return 'gpt_opencode'
    if 'deepseek' in model:
        return 'deepseek'
    if 'kimi' in model or 'moonshot' in model:
        return 'kimi'
    if 'qwen' in model:
        return 'qwen'
    return 'opencode_other'


def extract_flag_value(argv: str, flag: str) -> str | None:
    """Extract a --flag value from a command-line string."""
    compact = f'{flag}='
    idx = argv.find(compact)
    if idx >= 0:
        rest = argv[idx + len(compact):]
        return rest.split()[0] if rest else None
    idx = argv.find(flag)
    if idx < 0:
        return None
    rest = argv[idx + len(flag):]
    tokens = rest.split()
    return tokens[0] if tokens else None


def is_ls_command(command: str) -> bool:
    lower = command.lower()
    return (
        'language_server' in lower
        and ('antigravity' in lower or '--app_data_dir antigravity' in lower)
    )


def find_listening_ports(pid: int) -> list[int]:
    """Use lsof to find TCP listening ports for a PID."""
    try:
        result = subprocess.run(
            ['lsof', '-Pan', '-p', str(pid), '-iTCP', '-sTCP:LISTEN'],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    ports: list[int] = []
    for line in result.stdout.splitlines():
        for token in line.split():
            for prefix in ('127.0.0.1:', 'localhost:', '*:', '::1:'):
                if token.startswith(prefix):
                    cleaned = token[len(prefix):].rstrip('(LISTEN),')
                    try:
                        port = int(cleaned)
                        if port not in ports:
                            ports.append(port)
                    except ValueError:
                        pass
    return ports


def probe_heartbeat(port: int, csrf_token: str) -> bool:
    """Send a Heartbeat gRPC call to verify the port is an Antigravity LS."""
    body = '{"uuid":"00000000-0000-0000-0000-000000000000"}'
    request = (
        f'POST /exa.language_server_pb.LanguageServerService/Heartbeat HTTP/1.1\r\n'
        f'Host: 127.0.0.1:{port}\r\n'
        f'Content-Type: application/json\r\n'
        f'Content-Length: {len(body)}\r\n'
        f'Connect-Protocol-Version: 1\r\n'
        f'X-Codeium-Csrf-Token: {csrf_token}\r\n'
        f'Connection: close\r\n\r\n{body}'
    )
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=3) as connection:
            connection.sendall(request.encode())
            response = connection.recv(4096)
        return response.startswith(b'HTTP/1.1 200')
    except (OSError, socket.timeout):
        return False


def _is_safe_header_token(csrf: str) -> bool:
    """Reject tokens that cannot ride in an HTTP header verbatim.

    Daemon files are parsed best-effort from disk. A token holding control
    characters or an unencodable lone surrogate would raise when the RPC
    request is built and abort discovery, so such entries are skipped here.
    """
    try:
        csrf.encode('utf-8')
    except UnicodeEncodeError:
        return False
    return all(0x20 <= ord(char) < 0x7F for char in csrf)


def read_daemon_connections(
    gemini_home: str | None = None,
) -> list[tuple[int, str, int]]:
    """Read ``(pid, csrf_token, http_port)`` entries from Antigravity daemon files.

    Antigravity 2.35.1 no longer passes ``--csrf_token`` on the Language
    Server command line. The LS receives its token over stdin and persists
    connection metadata to ``~/.gemini/<app_data_dir>/daemon/hub_<port>.json``
    with fields ``pid``, ``httpPort``, and ``csrfToken``. Parsing is
    best-effort: any unreadable, unparseable, or incomplete file is skipped
    so one bad record cannot hide the others.
    """
    base = gemini_home or os.path.join(os.path.expanduser('~'), '.gemini')
    entries: list[tuple[int, str, int]] = []
    seen: set[tuple[int, str, int]] = set()
    for path in sorted(glob.glob(os.path.join(base, '*', 'daemon', 'hub_*.json'))):
        try:
            with open(path, encoding='utf-8') as handle:
                data = json.load(handle)
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        csrf = data.get('csrfToken')
        pid = data.get('pid')
        port = data.get('httpPort')
        if (
            not isinstance(csrf, str)
            or len(csrf) < 32
            or not _is_safe_header_token(csrf)
            or not isinstance(pid, int)
            or isinstance(pid, bool)
            or pid <= 0
            or not isinstance(port, int)
            or isinstance(port, bool)
            or not 1 <= port <= 65535
        ):
            continue
        entry = (pid, csrf, port)
        if entry not in seen:
            seen.add(entry)
            entries.append(entry)
    return entries


def discover_connections(
    *,
    extract_flag: Callable[[str, str], str | None] = extract_flag_value,
    command_matches: Callable[[str], bool] = is_ls_command,
    find_ports: Callable[[int], list[int]] = find_listening_ports,
    heartbeat_probe: Callable[[int, str], bool] = probe_heartbeat,
    daemon_tokens: Callable[[], list[tuple[int, str, int]]] = read_daemon_connections,
) -> list[AntigravityConnection]:
    """Find and verify running Antigravity Language Server processes.

    Two token sources are supported. Launches that carry ``--csrf_token``
    in argv (older versions) use it directly. Newer launches (2.35.1+)
    omit the flag and persist the token to a daemon metadata file; those
    entries are matched by pid and filtered against the process's actual
    listening ports plus a heartbeat probe, which filters out the common
    stale-file cases (restarted LS, reused pid) although it cannot rule
    out every race. Daemon files are scanned lazily — only when a
    candidate process has no qualified argv token — and a scan failure
    degrades to an empty result instead of breaking argv discovery.
    """
    try:
        result = subprocess.run(
            ['ps', '-ww', '-eo', 'pid,args'],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return []

    candidates: list[tuple[int, str]] = []
    for line in result.stdout.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) < 2:
            continue
        try:
            pid = int(parts[0])
        except ValueError:
            continue
        if command_matches(parts[1]):
            candidates.append((pid, parts[1]))

    connections: list[AntigravityConnection] = []
    daemon_by_pid: dict[int, list[tuple[str, int]]] | None = None
    for pid, command in candidates:
        csrf = extract_flag(command, '--csrf_token')
        if csrf and len(csrf) >= 32:
            for port in find_ports(pid):
                if heartbeat_probe(port, csrf):
                    connections.append(
                        AntigravityConnection(pid=pid, port=port, csrf_token=csrf)
                    )
                    break
            continue
        if daemon_by_pid is None:
            try:
                daemon_entries = daemon_tokens()
            except Exception:
                print(
                    'Antigravity: daemon token scan failed, '
                    'falling back to argv-only discovery',
                    file=sys.stderr,
                )
                daemon_entries = []
            index: dict[int, list[tuple[str, int]]] = defaultdict(list)
            for daemon_pid, token, port in daemon_entries:
                index[daemon_pid].append((token, port))
            daemon_by_pid = index
        entries_for_pid = daemon_by_pid.get(pid, [])
        if not entries_for_pid:
            continue
        listening = find_ports(pid)
        for token, port in entries_for_pid:
            if port not in listening:
                continue
            if heartbeat_probe(port, token):
                connections.append(
                    AntigravityConnection(pid=pid, port=port, csrf_token=token)
                )
                break
    connections.sort(key=lambda connection: connection['pid'], reverse=True)
    return connections


def rpc(
    connection: AntigravityConnection,
    method: str,
    body: dict,
    *,
    decode_chunks: Callable[[bytes], bytes] | None = None,
) -> dict | None:
    """Call an Antigravity LS gRPC method over HTTP/JSON."""
    payload = json.dumps(body)
    request = (
        f'POST /exa.language_server_pb.LanguageServerService/{method} HTTP/1.1\r\n'
        f'Host: 127.0.0.1:{connection["port"]}\r\n'
        f'Content-Type: application/json\r\n'
        f'Content-Length: {len(payload)}\r\n'
        f'Connect-Protocol-Version: 1\r\n'
        f'X-Codeium-Csrf-Token: {connection["csrf_token"]}\r\n'
        f'Connection: close\r\n\r\n{payload}'
    )
    try:
        with socket.create_connection(
            ('127.0.0.1', connection['port']), timeout=10
        ) as stream:
            stream.sendall(request.encode())
            buffer = b''
            while True:
                chunk = stream.recv(262144)
                if not chunk:
                    break
                buffer += chunk
    except (OSError, socket.timeout):
        return None

    header_end = buffer.find(b'\r\n\r\n')
    if header_end < 0:
        return None
    header = buffer[:header_end].decode(errors='replace')
    body_raw = buffer[header_end + 4:]
    status_parts = header.split()
    if len(status_parts) < 2 or status_parts[1] != '200':
        return None
    if 'transfer-encoding: chunked' in header.lower():
        body_raw = (decode_chunks or dechunk)(body_raw)
    try:
        return json.loads(body_raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None


def dechunk(data: bytes) -> bytes:
    """Decode HTTP chunked transfer-encoding body."""
    output = bytearray()
    index = 0
    while index < len(data):
        newline = data.find(b'\r\n', index)
        if newline < 0:
            break
        try:
            size = int(data[index:newline], 16)
        except ValueError:
            break
        if size == 0:
            break
        output.extend(data[newline + 2:newline + 2 + size])
        index = newline + 2 + size + 2
    return bytes(output)


def parse_timestamp(value) -> int | None:
    """Parse an epoch-ms integer or ISO timestamp into epoch milliseconds."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            pass
        try:
            parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
            return int(parsed.timestamp() * 1000)
        except ValueError:
            pass
    return None


def to_int(value) -> int:
    if value is None:
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    try:
        return int(str(value))
    except (ValueError, TypeError):
        return 0


Rpc = Callable[[AntigravityConnection, str, dict], dict | None]


def fetch_trajectories(
    connections: list[AntigravityConnection],
    *,
    rpc_call: Rpc,
) -> list[dict]:
    """Fetch all cascade trajectory summaries from all LS connections."""
    seen: set[str] = set()
    trajectories: list[dict] = []
    for connection in connections:
        response = rpc_call(connection, 'GetAllCascadeTrajectories', {})
        if not response:
            continue
        summaries = (
            response.get('trajectorySummaries')
            or response.get('cascadeTrajectories')
            or []
        )
        if isinstance(summaries, dict):
            summaries = [
                {'cascadeId': key, **(value if isinstance(value, dict) else {})}
                for key, value in summaries.items()
            ]
        if not isinstance(summaries, list):
            continue
        for summary in summaries:
            if not isinstance(summary, dict):
                continue
            cascade_id = (
                summary.get('cascadeId')
                or summary.get('trajectoryId')
                or summary.get('id')
            )
            if not cascade_id or cascade_id in seen:
                continue
            seen.add(cascade_id)
            trajectories.append(summary)
    return trajectories


def parse_usage_response(
    response: dict,
    session_id: str = '',
    *,
    parse_time: Callable[[object], int | None] = parse_timestamp,
    coerce_int: Callable[[object], int] = to_int,
) -> list[dict]:
    """Parse generator metadata into normalized token usage entries."""
    metadata = response.get('generatorMetadata', [])
    if not isinstance(metadata, list):
        return []

    entries: list[dict] = []
    for generation_index, item in enumerate(metadata):
        if not isinstance(item, dict):
            continue
        chat_model = item.get('chatModel', item)
        if not isinstance(chat_model, dict):
            continue
        model_id = chat_model.get('responseModel') or chat_model.get('model') or 'unknown'
        start_metadata = chat_model.get('chatStartMetadata')
        created_at = (
            start_metadata.get('createdAt')
            if isinstance(start_metadata, dict)
            else None
        )
        fallback_timestamp = parse_time(created_at)
        retry_infos = chat_model.get('retryInfos', [])
        if not isinstance(retry_infos, list):
            continue
        for retry in retry_infos:
            if not isinstance(retry, dict):
                continue
            usage = retry.get('usage', retry)
            if not isinstance(usage, dict):
                usage = {}
            input_tokens = coerce_int(usage.get('inputTokens'))
            output_tokens = coerce_int(usage.get('outputTokens'))
            cache_read = coerce_int(usage.get('cacheReadTokens'))
            cache_write = coerce_int(usage.get('cacheWriteTokens'))
            thinking = coerce_int(usage.get('thinkingOutputTokens'))
            if input_tokens + output_tokens + cache_read + cache_write + thinking == 0:
                continue
            timestamp = parse_time(
                usage.get('createdAt') or usage.get('timestamp')
            ) or fallback_timestamp
            entries.append({
                'model': model_id,
                'timestamp_ms': timestamp,
                'input': input_tokens,
                'output': output_tokens,
                'cache_read': cache_read,
                'cache_write': cache_write,
                'thinking': thinking,
                'response_id': usage.get('responseId'),
                'session_id': session_id,
                'gen_idx': generation_index,
            })
    return entries


def load_sync_metadata(path: str) -> dict[str, list[int]]:
    if not os.path.exists(path):
        return {}
    try:
        with open(path, 'r', encoding='utf-8') as stream:
            data = json.load(stream)
        if isinstance(data, dict):
            return {
                key: list(value)
                for key, value in data.items()
                if isinstance(value, list)
            }
    except Exception:
        pass
    return {}


def save_sync_metadata(path: str, metadata: dict[str, list[int]]) -> None:
    try:
        with open(path, 'w', encoding='utf-8') as stream:
            json.dump(metadata, stream, indent=2)
    except Exception:
        pass


def load_cache(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    try:
        with open(path, encoding='utf-8') as stream:
            data = json.load(stream)
        entries = data.get('entries', [])
        return entries if isinstance(entries, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def save_cache(path: str, entries: list[dict]) -> None:
    """Write usage entries to the cache, deduplicated by response ID."""
    deduped: list[dict] = []
    seen: set[str] = set()
    for entry in entries:
        response_id = entry.get('response_id')
        if response_id:
            if response_id in seen:
                continue
            seen.add(response_id)
        deduped.append(entry)
    with open(path, 'w', encoding='utf-8') as stream:
        json.dump({
            'version': 1,
            'updated_at': datetime.now().isoformat(),
            'entries': deduped,
        }, stream, indent=2)


_EPOCH_SECONDS_MIN = 1_500_000_000
_EPOCH_SECONDS_MAX = 2_200_000_000


def default_conversation_dirs() -> list[str]:
    return [
        os.path.expanduser('~/.gemini/antigravity-ide/conversations'),
        os.path.expanduser('~/.gemini/antigravity/conversations'),
        os.path.expanduser('~/.gemini/antigravity-cli/conversations'),
    ]


def _read_varint(data: bytes, offset: int) -> tuple[int, int] | None:
    value = 0
    shift = 0
    index = offset
    while index < len(data) and shift <= 63:
        byte = data[index]
        index += 1
        value |= (byte & 0x7F) << shift
        if byte < 0x80:
            return value, index
        shift += 7
    return None


def timestamp_ms_from_step_metadata(blob: bytes | None) -> int | None:
    """Read the leading protobuf timestamp from an Antigravity step metadata blob.

    Newer Language Server usage payloads omit createdAt. The conversation DB
    still stores a timestamp message as field 1 of step metadata.
    """
    if not blob or blob[0] != 0x0A:
        return None
    length_parsed = _read_varint(blob, 1)
    if not length_parsed:
        return None
    length, index = length_parsed
    end = index + length
    if end > len(blob) or index >= len(blob) or blob[index] != 0x08:
        return None
    seconds_parsed = _read_varint(blob, index + 1)
    if not seconds_parsed:
        return None
    seconds, _ = seconds_parsed
    if _EPOCH_SECONDS_MIN <= seconds <= _EPOCH_SECONDS_MAX:
        return int(seconds) * 1000
    return None


def _connect_readonly(path: str) -> sqlite3.Connection:
    uri = f'file:{path}?mode=ro'
    try:
        return sqlite3.connect(uri, uri=True)
    except sqlite3.OperationalError:
        return sqlite3.connect(uri + '&immutable=1', uri=True)


def _timestamps_by_response_id(path: str, wanted: set[str]) -> dict[str, int]:
    found: dict[str, int] = {}
    if not wanted or not os.path.exists(path):
        return found
    connection = None
    try:
        connection = _connect_readonly(path)
        for (blob,) in connection.execute(
            'SELECT metadata FROM steps WHERE metadata IS NOT NULL'
        ):
            if not blob:
                continue
            timestamp_ms = timestamp_ms_from_step_metadata(blob)
            if not timestamp_ms:
                continue
            for response_id in wanted:
                if response_id in found:
                    continue
                if response_id.encode() in blob:
                    found[response_id] = timestamp_ms
            if len(found) == len(wanted):
                break
    except sqlite3.Error:
        return found
    finally:
        if connection:
            connection.close()
    return found


def backfill_missing_timestamps(
    entries: list[dict],
    conversation_dirs: list[str],
) -> int:
    """Fill timestamps the Language Server no longer returns, using local DBs.

    Gemini 4 Argon (and some newer Flash variants) omit usage.createdAt.
    Without a timestamp the daily aggregator drops the tokens entirely.
    """
    missing_by_session: dict[str, set[str]] = {}
    for entry in entries:
        if entry.get('timestamp') or entry.get('timestamp_ms'):
            continue
        session_id = entry.get('session_id')
        response_id = entry.get('response_id')
        if not session_id or not response_id:
            continue
        missing_by_session.setdefault(str(session_id), set()).add(str(response_id))
    if not missing_by_session:
        return 0

    resolved: dict[tuple[str, str], int] = {}
    for session_id, response_ids in missing_by_session.items():
        for directory in conversation_dirs:
            path = os.path.join(directory, f'{session_id}.db')
            if not os.path.exists(path):
                continue
            for response_id, timestamp_ms in _timestamps_by_response_id(
                path, response_ids
            ).items():
                resolved[(session_id, response_id)] = timestamp_ms
            break

    filled = 0
    for entry in entries:
        if entry.get('timestamp') or entry.get('timestamp_ms'):
            continue
        timestamp_ms = resolved.get(
            (str(entry.get('session_id') or ''), str(entry.get('response_id') or ''))
        )
        if not timestamp_ms:
            continue
        entry['timestamp'] = timestamp_ms
        filled += 1
    return filled


def entry_to_date(entry: dict) -> date | None:
    timestamp = entry.get('timestamp')
    if timestamp is None:
        timestamp = entry.get('timestamp_ms')
    if isinstance(timestamp, (int, float)) and timestamp > 0:
        return datetime.fromtimestamp(timestamp / 1000).date()
    if isinstance(timestamp, str) and timestamp:
        try:
            return datetime.fromisoformat(timestamp.replace('Z', '+00:00')).date()
        except ValueError:
            pass
    return None


def entry_total(entry: dict) -> int:
    return (
        int(entry.get('input', 0) or 0)
        + int(entry.get('output', 0) or 0)
        + int(entry.get('cache_read', 0) or 0)
        + int(entry.get('cache_write', 0) or 0)
        + int(entry.get('thinking', 0) or 0)
    )


def ingest_entries(
    new_entries: list[dict],
    *,
    load_cached: Callable[[], list[dict]],
    save_cached: Callable[[list[dict]], None],
) -> IngestResult:
    cached = load_cached()
    seen = {
        entry.get('response_id')
        for entry in cached
        if entry.get('response_id')
    }
    merged = list(cached)
    new_count = 0
    duplicate_count = 0
    for entry in new_entries:
        response_id = entry.get('response_id')
        if response_id and response_id in seen:
            duplicate_count += 1
            continue
        if response_id:
            seen.add(response_id)
        merged.append(entry)
        new_count += 1
    save_cached(merged)
    return IngestResult(
        received=len(new_entries),
        new=new_count,
        duplicate=duplicate_count,
        total_cache=len(merged),
    )


def scan_conversation_databases(
    conversation_dirs: list[str],
) -> dict[str, set[int]]:
    discovered: dict[str, set[int]] = {}
    for directory in conversation_dirs:
        if not os.path.exists(directory):
            continue
        for database_path in glob.glob(os.path.join(directory, '*.db')):
            cascade_id = os.path.splitext(os.path.basename(database_path))[0]
            connection = None
            try:
                connection = sqlite3.connect(
                    f'file:{database_path}?mode=ro', uri=True
                )
                cursor = connection.cursor()
                cursor.execute(
                    "SELECT name FROM sqlite_master "
                    "WHERE type='table' AND name='gen_metadata';"
                )
                if cursor.fetchone():
                    cursor.execute('SELECT idx FROM gen_metadata;')
                    discovered[cascade_id] = {
                        int(row[0])
                        for row in cursor.fetchall()
                        if row[0] is not None
                    }
            except Exception as error:
                print(
                    f'Warning: Failed to scan Antigravity DB {database_path}: {error}',
                    file=sys.stderr,
                )
            finally:
                if connection:
                    connection.close()
    return discovered


def _protobuf_fields(data: bytes) -> dict[int, list[int | bytes]]:
    """Read protobuf wire fields without interpreting unrelated payloads."""
    fields: dict[int, list[int | bytes]] = defaultdict(list)
    offset = 0

    def varint() -> int:
        nonlocal offset
        parsed = _read_varint(data, offset)
        if parsed is None:
            raise ValueError('invalid protobuf varint')
        value, offset = parsed
        return value

    while offset < len(data):
        tag = varint()
        field, kind = tag >> 3, tag & 7
        if not field:
            raise ValueError('invalid protobuf field')
        if kind == 0:
            fields[field].append(varint())
        elif kind in (1, 2, 5):
            size = {1: 8, 5: 4}[kind] if kind != 2 else varint()
            end = offset + size
            if end > len(data):
                raise ValueError('truncated protobuf field')
            if kind == 2:
                fields[field].append(data[offset:end])
            offset = end
        else:
            raise ValueError('unsupported protobuf wire type')
    return fields


def _cli_usage_row(data: bytes) -> list[dict]:
    """Decode GeneratorMetadata.chat_model.retry_infos[].usage (not the summary)."""
    chat = _protobuf_fields(_protobuf_fields(data)[1][-1])
    model = chat[19][-1].decode('utf-8')  # response_model
    if not model:
        raise ValueError('missing response model')
    entries = []
    for retry in chat[17]:
        usage = _protobuf_fields(_protobuf_fields(retry)[2][-1])
        counters = {
            name: usage.get(field, [0])[-1]
            for field, name in ((2, 'input'), (3, 'output'), (4, 'cache_write'),
                                (5, 'cache_read'), (9, 'thinking'))
        }
        if not all(isinstance(count, int) and 0 <= count < 2**63 for count in counters.values()):
            raise ValueError('invalid token counter')
        if any(counters.values()):
            response_id = usage[11][-1].decode('utf-8')  # response_id, not message_id
            if not response_id:
                raise ValueError('missing response ID')
            entries.append({'model': model, 'response_id': response_id, **counters})
    return entries


def _read_cli_conversation(path: str, wanted: set[int]) -> tuple[list[dict], set[int]]:
    """Read committed usage with a provable response-to-step timestamp join."""
    entries: list[dict] = []
    resolved: set[int] = set()
    try:
        with closing(_connect_readonly(path)) as connection:
            timestamps: dict[str, int] = {}
            for (blob,) in connection.execute('SELECT metadata FROM steps ORDER BY idx'):
                timestamp = timestamp_ms_from_step_metadata(blob)
                if timestamp is None:
                    continue
                try:
                    # CascadeStepMetadata.generator_response_id
                    response_id = _protobuf_fields(blob)[35][-1].decode('utf-8')
                except (ValueError, TypeError, AttributeError, IndexError):
                    continue
                timestamps.setdefault(response_id, timestamp)

            session_id = os.path.splitext(os.path.basename(path))[0]
            for index, blob in connection.execute('SELECT idx, data FROM gen_metadata'):
                if index not in wanted:
                    continue
                try:
                    row = _cli_usage_row(blob)
                    for entry in row:
                        entry.update(timestamp=timestamps[entry['response_id']],
                                     session_id=session_id, gen_idx=index)
                except (KeyError, ValueError, TypeError, AttributeError, IndexError):
                    continue  # leave this index eligible for RPC or a later refresh
                if row:
                    entries.extend(row)
                    resolved.add(index)
    except sqlite3.Error:
        pass  # a CLI process may be starting or closing this database
    return entries, resolved


def load_usage(
    *,
    load_cached: Callable[[], list[dict]],
    save_cached: Callable[[list[dict]], None],
    load_sync: Callable[[], dict[str, list[int]]],
    save_sync: Callable[[dict[str, list[int]]], None],
    discover: Callable[[], list[AntigravityConnection]],
    fetch: Callable[[list[AntigravityConnection]], list[dict]],
    rpc_call: Rpc,
    parse_usage: Callable[[dict, str], list[dict]],
    classify: Callable[[str], str],
    get_entry_date: Callable[[dict], date | None] = entry_to_date,
    get_entry_total: Callable[[dict], int] = entry_total,
    conversation_dirs: list[str],
) -> dict[str, DailyTokens]:
    """Load usage from cache and the live Language Server."""
    cached = load_cached()
    all_entries = list(cached)
    seen_response_ids = {
        entry.get('response_id')
        for entry in cached
        if entry.get('response_id')
    }
    sync_metadata = load_sync()
    sync_metadata_updated = False
    cached_indices: dict[str, set[int]] = defaultdict(set)
    for entry in cached:
        if entry.get('session_id') and isinstance(entry.get('gen_idx'), int) and get_entry_date(entry):
            cached_indices[entry['session_id']].add(entry['gen_idx'])

    def append_entry(entry: dict) -> None:
        response_id = entry.get('response_id')
        if response_id and response_id in seen_response_ids:
            return
        if response_id:
            seen_response_ids.add(response_id)
        all_entries.append(entry)

    discovered = scan_conversation_databases(conversation_dirs)
    to_query = {
        cascade_id
        for cascade_id, database_indices in discovered.items()
        if not database_indices.issubset(
            set(sync_metadata.get(cascade_id, []))
        )
    }

    connections = discover()
    live_ids = set()
    if connections:
        for summary in fetch(connections):
            cascade_id = (
                summary.get('cascadeId')
                or summary.get('trajectoryId')
                or summary.get('id')
            )
            if cascade_id:
                live_ids.add(cascade_id)

    # The desktop LS typically cannot resolve CLI-only sessions after their
    # process exits. Read those databases directly before trying unrelated LSs.
    for directory in conversation_dirs:
        if os.path.basename(os.path.dirname(os.path.normpath(directory))) != 'antigravity-cli':
            continue
        for cascade_id in sorted(discovered.keys() - live_ids):
            path = os.path.join(directory, f'{cascade_id}.db')
            if not os.path.isfile(path):
                continue
            # A sync marker alone does not prove the tokens were cached (e.g.
            # a cache was cleared, or a previous RPC returned no usable usage).
            synced = set(sync_metadata.get(cascade_id, [])) & cached_indices[cascade_id]
            pending = discovered[cascade_id] - synced
            if not pending:
                continue
            entries, resolved = _read_cli_conversation(path, pending)
            if not resolved:
                continue
            for entry in entries:
                append_entry(entry)
            synced.update(resolved)
            sync_metadata[cascade_id] = sorted(synced)
            sync_metadata_updated = True
            if discovered[cascade_id].issubset(synced):
                to_query.discard(cascade_id)

    if connections:
        for cascade_id in sorted(to_query | live_ids):
            for connection in connections:
                response = rpc_call(
                    connection,
                    'GetCascadeTrajectoryGeneratorMetadata',
                    {'cascadeId': cascade_id},
                )
                if not response:
                    continue
                for entry in parse_usage(response, cascade_id):
                    normalized = dict(entry)
                    normalized['timestamp'] = normalized.pop('timestamp_ms', None)
                    append_entry(normalized)
                metadata = response.get('generatorMetadata', [])
                if isinstance(metadata, list):
                    sync_metadata[cascade_id] = list(range(len(metadata)))
                    sync_metadata_updated = True
                break

    backfill_missing_timestamps(all_entries, conversation_dirs)
    if all_entries:
        save_cached(all_entries)
    if sync_metadata_updated:
        save_sync(sync_metadata)

    totals: dict[str, defaultdict[date, int]] = {
        'gemini': defaultdict(int),
        'anthropic': defaultdict(int),
        'gpt_opencode': defaultdict(int),
        'deepseek': defaultdict(int),
        'qwen': defaultdict(int),
        'kimi': defaultdict(int),
        'opencode_other': defaultdict(int),
    }
    for entry in all_entries:
        entry_date = get_entry_date(entry)
        if not entry_date:
            continue
        total = get_entry_total(entry)
        if total > 0:
            totals[classify(entry.get('model', ''))][entry_date] += total
    return {key: dict(value) for key, value in totals.items()}


def load_detailed(
    *,
    load_cached: Callable[[], list[dict]],
    get_entry_date: Callable[[dict], date | None] = entry_to_date,
    conversation_dirs: list[str] | None = None,
    save_cached: Callable[[list[dict]], None] | None = None,
) -> dict[date, dict[str, dict[str, int]]]:
    daily_models: defaultdict[date, defaultdict[str, dict[str, int]]] = defaultdict(
        lambda: defaultdict(
            lambda: {
                'input': 0,
                'output': 0,
                'cache_read': 0,
                'cache_write': 0,
                'thinking': 0,
            }
        )
    )
    entries = load_cached()
    if conversation_dirs:
        filled = backfill_missing_timestamps(entries, conversation_dirs)
        if filled and save_cached:
            save_cached(entries)
    for entry in entries:
        entry_date = get_entry_date(entry)
        if not entry_date:
            continue
        model_id = entry.get('model', 'unknown')
        daily_models[entry_date][model_id]['input'] += int(entry.get('input', 0) or 0)
        daily_models[entry_date][model_id]['output'] += (
            int(entry.get('output', 0) or 0)
            + int(entry.get('thinking', 0) or 0)
        )
        daily_models[entry_date][model_id]['cache_read'] += int(
            entry.get('cache_read', 0) or 0
        )
        daily_models[entry_date][model_id]['cache_write'] += int(
            entry.get('cache_write', 0) or 0
        )
    return {entry_date: dict(models) for entry_date, models in daily_models.items()}


def resolve_pricing(
    model_id: str,
    *,
    pricing_lookup: Callable[[str], dict | None] = get_pricing,
) -> dict | None:
    """Resolve Antigravity prices consistently for daily and window usage."""
    pricing = pricing_lookup(model_id) or pricing_lookup(f'antigravity-{model_id}')
    # Unresolved Gemini variants and placeholders use the dashboard fallback.
    lowered = (model_id or '').lower()
    if not pricing and ('gemini' in lowered or 'placeholder' in lowered):
        pricing = pricing_lookup('gemini-3-flash')
    return pricing


def calculate_cost(
    detailed: dict[date, dict[str, dict[str, int]]],
    *,
    pricing_lookup: Callable[[str], dict | None] = get_pricing,
    cost_calculator: Callable[..., float] = calc_cost_from_parts,
) -> DailyCosts:
    result: defaultdict[date, float] = defaultdict(float)
    for entry_date, models in detailed.items():
        for model_id, tokens in models.items():
            pricing = resolve_pricing(model_id, pricing_lookup=pricing_lookup)
            if not pricing:
                continue
            result[entry_date] += cost_calculator(
                pricing,
                input_non_cached=tokens['input'],
                input_cached=tokens['cache_read'],
                output=tokens['output'],
                cache_write=tokens['cache_write'],
            )
    return dict(result)


def model_family(label: str, model_id: str) -> str:
    combined = f'{label} {model_id}'.lower()
    if any(value in combined for value in (
        'gemini',
        'placeholder_m20',
        'placeholder_m132',
        'placeholder_m187',
        'placeholder_m36',
        'placeholder_m16',
    )):
        return 'Gemini'
    if any(value in combined for value in (
        'claude',
        'placeholder_m35',
        'placeholder_m26',
    )):
        return 'Claude'
    if 'gpt' in combined or 'gpt-oss' in combined:
        return 'GPT'
    return 'Other'


def parse_quota_summary(response: dict | None) -> list[dict]:
    """Read independent shared buckets, preserving fractional quota movement."""
    body = response.get('response') if isinstance(response, dict) else None
    groups = body.get('groups') if isinstance(body, dict) else None
    if not isinstance(groups, list):
        return []
    snapshots: dict[str, dict] = {}
    for group in groups:
        if not isinstance(group, dict) or not isinstance(group.get('buckets'), list):
            continue
        for bucket in group['buckets']:
            if not isinstance(bucket, dict) or bucket.get('disabled'):
                continue
            bucket_id = bucket.get('bucketId')
            window = bucket.get('window')
            # Do not infer shared billing scope for unrecognized future buckets.
            if bucket_id not in ('gemini-weekly', 'gemini-5h', '3p-weekly', '3p-5h'):
                continue
            if window != ('weekly' if bucket_id.endswith('-weekly') else '5h'):
                continue
            remaining = bucket.get('remainingFraction')
            if isinstance(remaining, bool) or not isinstance(remaining, (int, float)):
                continue
            if not math.isfinite(remaining) or not 0 <= remaining <= 1:
                continue
            reset = bucket.get('resetTime')
            try:
                parsed = datetime.fromisoformat(reset.replace('Z', '+00:00'))
                if parsed.tzinfo is None:
                    continue
                reset_ms = int(parsed.timestamp() * 1000)
            except (AttributeError, ValueError, TypeError, OverflowError):
                continue
            family = 'Gemini' if bucket_id.startswith('gemini-') else 'Claude/GPT'
            snapshots[bucket_id] = {
                'provider': 'antigravity',
                'pool_id': f'antigravity:{bucket_id}',
                'quota_scope': 'shared_bucket',
                'label': f'{family} {"7d" if window == "weekly" else "5h"}',
                'percentage': quota_capture.fraction_used(remaining),
                'next_reset_time_ms': reset_ms,
                'next_reset_iso': parsed.astimezone().replace(tzinfo=None).isoformat(timespec='minutes'),
            }
    return list(snapshots.values())


def export_quota(
    *,
    discover: Callable[[], list[AntigravityConnection]],
    rpc_call: Rpc,
    family_for_model: Callable[[str, str], str] = model_family,
) -> list[dict]:
    connections = discover()
    if not connections:
        return []
    for connection in connections:
        summary = parse_quota_summary(rpc_call(connection, 'RetrieveUserQuotaSummary', {'forceRefresh': True}))
        if summary:
            return summary
    # Older language servers expose only a per-model bottleneck reading.
    # Keep it distinguishable from independently identified shared buckets.
    response = None
    for connection in connections:
        response = rpc_call(connection, 'GetCascadeModelConfigData', {})
        if response:
            break
    if not response:
        return []
    configs = response.get('clientModelConfigs', [])
    if not isinstance(configs, list):
        return []

    families: dict[str, dict] = {}
    model_readings: defaultdict[str, list[dict]] = defaultdict(list)
    for config in configs:
        if not isinstance(config, dict):
            continue
        label = config.get('label', '')
        model_or_alias = config.get('modelOrAlias')
        model_id = (
            model_or_alias.get('model', '')
            if isinstance(model_or_alias, dict)
            else ''
        )
        quota_info = config.get('quotaInfo', {})
        if not isinstance(quota_info, dict):
            continue
        remaining = quota_info.get('remainingFraction')
        if not isinstance(remaining, (int, float)):
            continue
        family = family_for_model(label, model_id)
        used_percentage = max(0.0, min(100.0, quota_capture.fraction_used(remaining)))
        model_readings[family].append({
            'model_id': model_id,
            'label': label,
            'percentage': used_percentage,
            'remaining_fraction': remaining,
            'next_reset_iso': quota_info.get('resetTime'),
        })
        existing = families.get(family)
        if existing is None or used_percentage > existing['percentage']:
            families[family] = {
                'percentage': used_percentage,
                'reset_iso': quota_info.get('resetTime'),
            }

    snapshots: list[dict] = []
    for family, info in sorted(families.items()):
        reset_iso = info.get('reset_iso')
        reset_ms: int | None = None
        reset_iso_local: str | None = None
        if reset_iso:
            try:
                parsed = datetime.fromisoformat(reset_iso.replace('Z', '+00:00'))
                reset_ms = int(parsed.timestamp() * 1000)
                reset_iso_local = (
                    parsed.astimezone()
                    .replace(tzinfo=None)
                    .isoformat(timespec='minutes')
                )
            except ValueError:
                pass
        snapshots.append({
            'provider': 'antigravity',
            'quota_scope': 'family_max',
            'model_quotas': model_readings[family],
            'label': f'{family} quota',
            'percentage': info['percentage'],
            'next_reset_time_ms': reset_ms,
            'next_reset_iso': reset_iso_local,
        })
    return snapshots
