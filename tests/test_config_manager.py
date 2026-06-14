from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PACKAGE_NAME = "status_core_for_tests"
package = types.ModuleType(PACKAGE_NAME)
package.__path__ = [str(ROOT / "core")]
sys.modules[PACKAGE_NAME] = package

CONSTANTS_SPEC = importlib.util.spec_from_file_location(
    f"{PACKAGE_NAME}.constants",
    ROOT / "core" / "constants.py",
)
assert CONSTANTS_SPEC is not None
assert CONSTANTS_SPEC.loader is not None
status_constants = importlib.util.module_from_spec(CONSTANTS_SPEC)
sys.modules[CONSTANTS_SPEC.name] = status_constants
CONSTANTS_SPEC.loader.exec_module(status_constants)

CONFIG_SPEC = importlib.util.spec_from_file_location(
    f"{PACKAGE_NAME}.config_manager",
    ROOT / "core" / "config_manager.py",
)
assert CONFIG_SPEC is not None
assert CONFIG_SPEC.loader is not None
status_config_manager = importlib.util.module_from_spec(CONFIG_SPEC)
sys.modules[CONFIG_SPEC.name] = status_config_manager
CONFIG_SPEC.loader.exec_module(status_config_manager)

ConfigManager = status_config_manager.ConfigManager
DEFAULT_BOT_NAME = status_config_manager.DEFAULT_BOT_NAME
DEFAULT_COMMENT_PROMPT = status_config_manager.DEFAULT_COMMENT_PROMPT
DEFAULT_VISION_PROMPT = status_config_manager.DEFAULT_VISION_PROMPT


def test_config_manager_loads_defaults() -> None:
    manager = ConfigManager({})
    manager.load()

    assert manager.auto_use_current_name is True
    assert manager.bot_name == DEFAULT_BOT_NAME
    assert manager.banner_paths == []
    assert manager.llm_analysis.enabled is False
    assert manager.llm_analysis.vision_provider_id == ""
    assert manager.llm_analysis.comment_provider_id == ""
    assert manager.llm_analysis.vision_prompt == DEFAULT_VISION_PROMPT
    assert manager.llm_analysis.comment_prompt == DEFAULT_COMMENT_PROMPT
    assert manager.remote_status.enabled is False
    assert manager.remote_status.render_mode == "combined"
    assert manager.remote_status.servers == ()
    assert manager.remote_status.connect_timeout == 8.0
    assert manager.remote_status.command_timeout == 8.0
    assert manager.remote_status.max_concurrency == 3


def test_config_manager_normalizes_valid_values() -> None:
    manager = ConfigManager(
        {
            "auto_use_current_name": "false",
            "bot_name": "  酒狐  ",
            "banner_image": [
                "/tmp/banner-a.png",
                "",
                123,
                "/tmp/banner-b.jpg",
            ],
            "enable_llm_analysis": "true",
            "vision_provider_id": "  vlm-provider  ",
            "comment_provider_id": "  text-provider  ",
            "vision_prompt": "  描述状态图  ",
            "comment_prompt": "  总结：{description}  ",
            "enable_remote_status": "true",
            "remote_status_render_mode": "separate",
            "remote_servers": {
                "server_1": {
                    "enabled": True,
                    "name": "VPS-1",
                    "host": "192.0.2.1",
                    "port": "2222",
                    "username": "root",
                    "auth_type": "password",
                    "password_env": "STATUS_VPS_PASSWORD",
                    "strict_host_key": "false",
                    "disk_path": "/data",
                },
                "server_2": {
                    "enabled": False,
                    "name": "disabled",
                    "host": "192.0.2.2",
                    "username": "root",
                },
            },
            "remote_status_connect_timeout": "5",
            "remote_status_command_timeout": "6",
            "remote_status_max_concurrency": "2",
        }
    )
    manager.load()

    assert manager.auto_use_current_name is False
    assert manager.bot_name == "酒狐"
    assert manager.banner_paths == ["/tmp/banner-a.png", "/tmp/banner-b.jpg"]
    assert manager.llm_analysis.enabled is True
    assert manager.llm_analysis.vision_provider_id == "vlm-provider"
    assert manager.llm_analysis.comment_provider_id == "text-provider"
    assert manager.llm_analysis.vision_prompt == "描述状态图"
    assert manager.llm_analysis.comment_prompt == "总结：{description}"
    assert manager.remote_status.enabled is True
    assert manager.remote_status.render_mode == "separate"
    assert manager.remote_status.connect_timeout == 5.0
    assert manager.remote_status.command_timeout == 6.0
    assert manager.remote_status.max_concurrency == 2

    server = manager.remote_status.servers[0]
    assert server.name == "VPS-1"
    assert server.host == "192.0.2.1"
    assert server.port == 2222
    assert server.username == "root"
    assert server.auth_type == "password"
    assert server.password_env == "STATUS_VPS_PASSWORD"
    assert server.strict_host_key is False
    assert server.disk_path == "/data"

    disabled_server = manager.remote_status.servers[1]
    assert disabled_server.enabled is False
    assert disabled_server.name == "disabled"


def test_config_manager_falls_back_for_invalid_types() -> None:
    manager = ConfigManager(
        {
            "auto_use_current_name": object(),
            "bot_name": 123,
            "banner_image": "/tmp/banner.png",
            "enable_llm_analysis": object(),
            "vision_provider_id": [],
            "comment_provider_id": {},
            "vision_prompt": "",
            "comment_prompt": "",
            "enable_remote_status": object(),
            "remote_status_render_mode": "unknown",
            "remote_servers": "not a server map",
            "remote_status_connect_timeout": 0,
            "remote_status_command_timeout": -1,
            "remote_status_max_concurrency": "bad",
        }
    )
    manager.load()

    assert manager.auto_use_current_name is True
    assert manager.bot_name == DEFAULT_BOT_NAME
    assert manager.banner_paths == []
    assert manager.llm_analysis.enabled is False
    assert manager.llm_analysis.vision_provider_id == ""
    assert manager.llm_analysis.comment_provider_id == ""
    assert manager.llm_analysis.vision_prompt == DEFAULT_VISION_PROMPT
    assert manager.llm_analysis.comment_prompt == DEFAULT_COMMENT_PROMPT
    assert manager.remote_status.enabled is False
    assert manager.remote_status.render_mode == "combined"
    assert manager.remote_status.servers == ()
    assert manager.remote_status.connect_timeout == 8.0
    assert manager.remote_status.command_timeout == 8.0
    assert manager.remote_status.max_concurrency == 3


def test_config_manager_ignores_remote_slots_outside_schema() -> None:
    manager = ConfigManager(
        {
            "enable_remote_status": True,
            "remote_servers": {
                "server_1": {
                    "host": "192.0.2.1",
                    "username": "root",
                },
                "server_6": {
                    "host": "192.0.2.6",
                    "username": "root",
                },
                "custom": {
                    "host": "192.0.2.99",
                    "username": "root",
                },
            },
        }
    )
    manager.load()

    assert [server.host for server in manager.remote_status.servers] == ["192.0.2.1"]
