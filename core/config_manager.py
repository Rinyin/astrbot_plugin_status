from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .constants import (
    DEFAULT_BOT_NAME,
    DEFAULT_COMMENT_PROMPT,
    DEFAULT_VISION_PROMPT,
)

REMOTE_SERVER_SLOT_KEYS = tuple(f"server_{index}" for index in range(1, 6))


@dataclass(slots=True, frozen=True)
class LLMAnalysisConfig:
    """LLM 分析相关配置，供命令处理流程直接读取。"""

    enabled: bool
    vision_provider_id: str
    comment_provider_id: str
    vision_prompt: str
    comment_prompt: str


@dataclass(slots=True, frozen=True)
class RemoteServerConfig:
    """单台远程服务器配置。"""

    enabled: bool
    name: str
    host: str
    port: int
    username: str
    auth_type: str
    password: str
    password_env: str
    key_path: str
    key_passphrase_env: str
    strict_host_key: bool
    known_hosts: str
    disk_path: str


@dataclass(slots=True, frozen=True)
class RemoteStatusConfig:
    """远程服务器状态采集和渲染配置。"""

    enabled: bool
    render_mode: str
    servers: tuple[RemoteServerConfig, ...]
    connect_timeout: float
    command_timeout: float
    max_concurrency: int


class ConfigManager:
    """集中解析 status 插件配置，避免业务逻辑散落直接读取 AstrBotConfig。"""

    def __init__(self, config: dict[str, Any]):
        self.config = config
        self.auto_use_current_name = True
        self.bot_name = DEFAULT_BOT_NAME
        self.banner_paths: list[str] = []
        self.llm_analysis = LLMAnalysisConfig(
            enabled=False,
            vision_provider_id="",
            comment_provider_id="",
            vision_prompt=DEFAULT_VISION_PROMPT,
            comment_prompt=DEFAULT_COMMENT_PROMPT,
        )
        self.remote_status = RemoteStatusConfig(
            enabled=False,
            render_mode="combined",
            servers=(),
            connect_timeout=8.0,
            command_timeout=8.0,
            max_concurrency=3,
        )

    def load(self) -> None:
        """加载并校验全部配置字段。"""
        self.auto_use_current_name = self._get_bool("auto_use_current_name", True)
        self.bot_name = self._get_non_empty_string("bot_name", DEFAULT_BOT_NAME)
        self.banner_paths = self._get_string_list("banner_image")
        self.llm_analysis = LLMAnalysisConfig(
            enabled=self._get_bool("enable_llm_analysis", False),
            vision_provider_id=self._get_string("vision_provider_id").strip(),
            comment_provider_id=self._get_string("comment_provider_id").strip(),
            vision_prompt=self._get_non_empty_string(
                "vision_prompt",
                DEFAULT_VISION_PROMPT,
            ),
            comment_prompt=self._get_non_empty_string(
                "comment_prompt",
                DEFAULT_COMMENT_PROMPT,
            ),
        )
        self.remote_status = RemoteStatusConfig(
            enabled=self._get_bool("enable_remote_status", False),
            render_mode=self._get_render_mode(),
            servers=tuple(self._get_remote_servers()),
            connect_timeout=self._get_positive_float(
                "remote_status_connect_timeout",
                8.0,
            ),
            command_timeout=self._get_positive_float(
                "remote_status_command_timeout",
                8.0,
            ),
            max_concurrency=self._get_positive_int(
                "remote_status_max_concurrency",
                3,
            ),
        )

    def _get_bool(self, key: str, default: bool) -> bool:
        value = self.config.get(key, default)
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"true", "1", "yes", "on"}:
                return True
            if normalized in {"false", "0", "no", "off"}:
                return False
        return default

    def _get_string(self, key: str, default: str = "") -> str:
        value = self.config.get(key, default)
        return value if isinstance(value, str) else default

    def _get_non_empty_string(self, key: str, default: str) -> str:
        value = self._get_string(key, default).strip()
        return value or default

    def _get_string_list(self, key: str) -> list[str]:
        value = self.config.get(key, [])
        if not isinstance(value, list):
            return []
        return [item for item in value if isinstance(item, str) and item.strip()]

    def _get_render_mode(self) -> str:
        mode = self._get_string("remote_status_render_mode", "combined")
        mode = mode.strip().lower()
        return mode if mode in {"combined", "separate"} else "combined"

    def _get_positive_float(self, key: str, default: float) -> float:
        value = self.config.get(key, default)
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            return default
        return parsed if parsed > 0 else default

    def _get_positive_int(self, key: str, default: int) -> int:
        value = self.config.get(key, default)
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return default
        return parsed if parsed > 0 else default

    def _get_remote_servers(self) -> list[RemoteServerConfig]:
        servers: list[RemoteServerConfig] = []
        for item in self._get_remote_server_slot_items():
            if not isinstance(item, dict):
                continue
            server = self._build_remote_server_config(item)
            if server:
                servers.append(server)
        return servers

    def _get_remote_server_slot_items(self) -> list[dict[str, Any]]:
        raw = self.config.get("remote_servers", {})
        if not isinstance(raw, dict):
            return []

        items: list[dict[str, Any]] = []
        for key in REMOTE_SERVER_SLOT_KEYS:
            value = raw.get(key)
            if isinstance(value, dict):
                items.append(value)
        return items

    def _build_remote_server_config(
        self,
        item: dict[str, Any],
    ) -> RemoteServerConfig | None:
        host = self._dict_string(item, "host")
        username = self._dict_string(item, "username")
        if not host or not username:
            return None

        name = self._dict_string(item, "name") or host
        auth_type = self._dict_string(item, "auth_type", "key").lower()
        if auth_type not in {"key", "password"}:
            auth_type = "key"

        disk_path = self._dict_string(item, "disk_path", "/") or "/"
        return RemoteServerConfig(
            enabled=self._dict_bool(item, "enabled", True),
            name=name,
            host=host,
            port=self._dict_positive_int(item, "port", 22),
            username=username,
            auth_type=auth_type,
            password=self._dict_string(item, "password"),
            password_env=self._dict_string(item, "password_env"),
            key_path=self._dict_string(item, "key_path"),
            key_passphrase_env=self._dict_string(item, "key_passphrase_env"),
            strict_host_key=self._dict_bool(item, "strict_host_key", True),
            known_hosts=self._dict_string(item, "known_hosts"),
            disk_path=disk_path,
        )

    def _dict_string(
        self,
        item: dict[str, Any],
        key: str,
        default: str = "",
    ) -> str:
        value = item.get(key, default)
        return value.strip() if isinstance(value, str) else default

    def _dict_bool(
        self,
        item: dict[str, Any],
        key: str,
        default: bool,
    ) -> bool:
        value = item.get(key, default)
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"true", "1", "yes", "on"}:
                return True
            if normalized in {"false", "0", "no", "off"}:
                return False
        return default

    def _dict_positive_int(
        self,
        item: dict[str, Any],
        key: str,
        default: int,
    ) -> int:
        value = item.get(key, default)
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return default
        return parsed if parsed > 0 else default
