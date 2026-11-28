"""Optional MCP client for external servers.

Servers are disabled unless you add them. Connections are opened only for an explicit
refresh or tool call, so a clean install never contacts an external server on its own.
Secrets are never stored: sensitive config values must be ``{env:NAME}`` placeholders,
which are resolved from the process environment at connection time and redacted from
exports, the tool registry and the audit log.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
from contextlib import asynccontextmanager
from urllib.parse import urlparse

from . import catalog

ENV_RE = re.compile(r"^\{env:([A-Za-z_][A-Za-z0-9_]*)\}$")
ENV_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
SECRET_KEYS = {
    "api_key", "apikey", "authorization", "token", "access_token", "refresh_token",
    "client_secret", "password", "secret", "cookie", "session", "credential",
}
SECRET_LITERAL_RE = re.compile(
    r"(?i)(?:bearer\s+\S+|(?:api[_-]?key|token|secret|password|authorization)\s*[=:]\s*\S+)"
)
DEFAULT_DENY = frozenset({
    "raw_sql", "shell", "execute_shell", "execute_command", "run_command",
    "write_file", "remove_file", "delete_file",
})
ALLOWED_FIELDS = frozenset({
    "transport", "command", "args", "cwd", "env", "url", "headers", "auth",
    "allow_tools", "deny_tools", "timeout", "description",
})


class ClientError(Exception):
    """Bad external-server config or a failed MCP connection."""


def _text(value):
    return "" if value is None else str(value)


def _list(value, label):
    if value is None:
        return []
    if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)):
        raise ClientError(f"{label} must be a list")
    return [_text(item) for item in value if item is not None]


def _mapping(value, label):
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ClientError(f"{label} must be an object")
    return {_text(key): _text(item) for key, item in value.items() if item is not None}


def _secret_like(key, value):
    if not isinstance(value, str):
        return False
    name = _text(key).strip().casefold()
    if name.endswith("_env") or name == "environment":
        return False
    if name in SECRET_KEYS and not ENV_RE.fullmatch(value):
        return True
    return bool(SECRET_LITERAL_RE.search(value))


def _check_strings(value, label):
    if isinstance(value, str):
        if SECRET_LITERAL_RE.search(value):
            raise ClientError(f"{label} contains a literal secret; use {{env:NAME}}")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if _secret_like(key, item):
                raise ClientError(f"{label}.{key} must be a {{env:NAME}} placeholder")
            _check_strings(item, f"{label}.{key}")
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _check_strings(item, f"{label}[{index}]")


def normalise_config(config):
    """Validate and copy a config; reject anything that would store a secret."""
    if not isinstance(config, dict):
        raise ClientError("server config must be an object")
    unknown = sorted(set(config) - ALLOWED_FIELDS)
    if unknown:
        raise ClientError(f"unsupported config field(s): {', '.join(unknown)}")
    transport = _text(config.get("transport") or "stdio").casefold()
    if transport in ("http", "streamable_http"):
        transport = "http"
    if transport not in ("stdio", "http"):
        raise ClientError("transport must be stdio or http")
    result = {"transport": transport}
    if transport == "stdio":
        command = config.get("command")
        command = _list(command, "command") if isinstance(command, (list, tuple)) else [_text(command)]
        if not command or not command[0]:
            raise ClientError("stdio servers need a command")
        result["command"] = command
        result["args"] = _list(config.get("args"), "args")
        if config.get("cwd"):
            result["cwd"] = _text(config["cwd"])
        result["env"] = _mapping(config.get("env"), "env")
    else:
        url = _text(config.get("url"))
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ClientError("http servers need an http(s) url")
        result["url"] = url
        result["headers"] = _mapping(config.get("headers"), "headers")
    auth = _mapping(config.get("auth"), "auth")
    if auth:
        mode = _text(auth.get("mode") or "oauth").casefold()
        if mode not in ("oauth", "bearer"):
            raise ClientError("auth mode must be oauth or bearer")
        token_env = _text(auth.get("token_env"))
        placeholder = ENV_RE.fullmatch(token_env)
        if placeholder:
            token_env = placeholder.group(1)
        if not ENV_NAME_RE.fullmatch(token_env):
            raise ClientError("auth.token_env must name an environment variable")
        result["auth"] = {"mode": mode, "token_env": token_env}
    result["allow_tools"] = _list(config.get("allow_tools"), "allow_tools")
    result["deny_tools"] = _list(config.get("deny_tools"), "deny_tools")
    if config.get("timeout") not in (None, ""):
        try:
            timeout = float(config["timeout"])
        except (TypeError, ValueError) as error:
            raise ClientError("timeout must be a number of seconds") from error
        result["timeout"] = max(1.0, min(120.0, timeout))
    if config.get("description"):
        result["description"] = _text(config["description"])[:200]
    _check_strings(result, "config")
    return result


def _redact_value(value):
    text = _text(value)
    if ENV_RE.fullmatch(text):
        return text
    if SECRET_LITERAL_RE.search(text):
        return "***"
    return text


def redact(value):
    """Copy an argument tree with every secret-shaped value masked."""
    if isinstance(value, dict):
        return {_text(key): ("***" if _secret_like(key, item) else redact(item))
                for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(item) for item in value]
    return _redact_value(value)


def sanitise_config(config):
    """Export-safe copy of a stored config; placeholders are safe to show."""
    try:
        parsed = json.loads(config) if isinstance(config, str) else config
    except (TypeError, ValueError):
        parsed = {}
    if not isinstance(parsed, dict):
        return {}
    safe = {}
    for key, value in parsed.items():
        if _secret_like(key, value):
            safe[key] = "***"
        elif isinstance(value, str):
            safe[key] = _redact_value(value)
        elif isinstance(value, dict):
            safe[key] = {sub: ("***" if _secret_like(sub, item) else _redact_value(item))
                         for sub, item in value.items()}
        elif isinstance(value, list):
            safe[key] = [_redact_value(item) for item in value]
        else:
            safe[key] = value
    return safe


def export_configs(store=None):
    """All configured servers with secrets masked, safe to show or export."""
    store = store or catalog.Catalog()
    return [{"id": row["id"], "name": row["name"], "enabled": bool(row["enabled"]),
             "config": sanitise_config(row["config_json"])}
            for row in store.mcp_servers_list()]


def server_config(store, server_id):
    row = store.mcp_server_get(server_id)
    if not row:
        raise ClientError(f"unknown MCP server {server_id}")
    if not row["enabled"]:
        raise ClientError(f"MCP server {row['name']} is disabled")
    try:
        config = normalise_config(json.loads(row["config_json"] or "{}"))
    except (TypeError, ValueError) as error:
        raise ClientError(f"invalid config for {row['name']}: {error}") from error
    return row, config


def _resolve(value):
    text = _text(value)
    match = ENV_RE.fullmatch(text)
    if not match:
        return text
    name = match.group(1)
    if name not in os.environ:
        raise ClientError(f"environment variable {name} is not set")
    return os.environ[name]


def _connection_settings(config):
    """Resolve env placeholders into process arguments only, never into the DB."""
    settings = dict(config)
    if settings["transport"] == "stdio":
        settings["command"] = _resolve(settings["command"][0])
        settings["args"] = [_resolve(item) for item in settings.get("args", [])]
        settings["env"] = {key: _resolve(value) for key, value in
                           settings.get("env", {}).items()}
        if settings.get("cwd"):
            settings["cwd"] = _resolve(settings["cwd"])
    headers = {}
    for key, value in settings.get("headers", {}).items():
        resolved = _resolve(value)
        if (key.casefold() == "authorization" and ENV_RE.fullmatch(_text(value))
                and resolved and not _text(resolved).casefold().startswith(("bearer ", "basic "))):
            resolved = f"Bearer {resolved}"
        headers[key] = resolved
    auth = settings.get("auth") or {}
    if auth:
        token = _resolve("{env:" + auth["token_env"] + "}")
        if token:
            headers.setdefault("Authorization", f"Bearer {token}")
    settings["headers"] = headers
    return settings


def is_allowed(config, name):
    denied = set(DEFAULT_DENY) | {_text(item) for item in config.get("deny_tools", [])}
    name = _text(name)
    if name in denied:
        return False
    allow = {_text(item) for item in config.get("allow_tools", [])}
    return not allow or name in allow


@asynccontextmanager
async def _session(config):
    """Open one MCP session and close it before the RPC returns."""
    from mcp import ClientSession

    settings = _connection_settings(config)
    if settings["transport"] == "stdio":
        from mcp.client.stdio import StdioServerParameters, stdio_client

        params = StdioServerParameters(
            command=settings["command"], args=settings.get("args", []),
            env=settings.get("env") or None, cwd=settings.get("cwd") or None)
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session
        return
    import httpx
    from mcp.client.streamable_http import streamable_http_client

    timeout = settings.get("timeout", 30.0)
    async with httpx.AsyncClient(headers=settings.get("headers") or {},
                                 timeout=timeout) as client:
        async with streamable_http_client(settings["url"], http_client=client) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session


def _jsonable(value):
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json", exclude_none=True)
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


def refresh_tools(store, server_id):
    """Explicitly discover a server's tools and cache them locally."""
    row, config = server_config(store, server_id)

    async def run():
        async with _session(config) as session:
            result = await session.list_tools()
            tools = []
            for tool in result.tools or []:
                tools.append({
                    "name": _text(tool.name)[:200],
                    "description": _text(tool.description)[:2000],
                    "inputSchema": _jsonable(getattr(tool, "inputSchema", None) or {}),
                })
            return tools

    tools = asyncio.run(run())
    store.mcp_tools_replace(server_id, tools)
    store.mcp_audit(f"external:{row['name']}", "tools/list", {}, f"cached {len(tools)} tool(s)")
    return [{"name": item["name"], "description": item["description"],
             "allowed": is_allowed(config, item["name"])} for item in tools]


def call_tool(store, server_id, tool, arguments=None, host="local-app"):
    """Call one allowed external tool; every call is audited with redacted args."""
    row, config = server_config(store, server_id)
    tool = _text(tool)[:200]
    if not tool:
        raise ClientError("choose a tool")
    if not is_allowed(config, tool):
        raise ClientError(f"tool {tool} is denied by this server's allow/deny list")
    args = arguments if isinstance(arguments, dict) else {}

    async def run():
        async with _session(config) as session:
            result = await session.call_tool(tool, args)
            return {
                "is_error": bool(getattr(result, "isError", False)),
                "content": _jsonable(getattr(result, "content", []) or []),
                "structured": _jsonable(getattr(result, "structuredContent", None)),
            }

    answer = asyncio.run(run())
    store.mcp_audit(f"external:{row['name']}", f"tools/call:{tool}", redact(args),
                    f"host={host} error={answer['is_error']}")
    return answer


def overview(store=None):
    """Configured servers with cached tool counts; never opens a connection."""
    store = store or catalog.Catalog()
    rows = []
    for server in store.mcp_servers_list():
        config = sanitise_config(server["config_json"])
        tools = store.mcp_tools_list(server["id"])
        rows.append({
            "id": server["id"], "name": server["name"], "enabled": bool(server["enabled"]),
            "transport": config.get("transport", "stdio"),
            "config": config, "tools": len(tools),
            "allowed": sum(1 for tool in tools if is_allowed(config, tool["name"])),
        })
    return rows
