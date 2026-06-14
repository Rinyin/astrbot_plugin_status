from __future__ import annotations

from dataclasses import replace

import pytest

from tests.support import (
    create_core_package,
    install_astrbot_stubs,
    load_core_module,
)

PACKAGE_NAME = "status_core_remote_tests"

install_astrbot_stubs()
create_core_package(PACKAGE_NAME)

load_core_module(PACKAGE_NAME, "constants")
load_core_module(PACKAGE_NAME, "logger")
load_core_module(PACKAGE_NAME, "models")
config_manager_module = load_core_module(PACKAGE_NAME, "config_manager")
remote_data_source_module = load_core_module(PACKAGE_NAME, "remote_data_source")

RemoteServerConfig = config_manager_module.RemoteServerConfig
RemoteStatusConfig = config_manager_module.RemoteStatusConfig
RemoteSystemDataSource = remote_data_source_module.RemoteSystemDataSource
parse_remote_status_output = remote_data_source_module.parse_remote_status_output


def _server() -> RemoteServerConfig:
    return RemoteServerConfig(
        enabled=True,
        name="VPS",
        host="192.0.2.10",
        port=22,
        username="root",
        auth_type="key",
        password="",
        password_env="",
        key_path="",
        key_passphrase_env="",
        strict_host_key=True,
        known_hosts="",
        disk_path="/",
    )


def _remote_config(server: RemoteServerConfig) -> RemoteStatusConfig:
    return RemoteStatusConfig(
        enabled=True,
        render_mode="combined",
        servers=(server,),
        connect_timeout=1.0,
        command_timeout=1.0,
        max_concurrency=1,
    )


def test_parse_remote_status_output_reads_marker_block() -> None:
    snapshot = parse_remote_status_output(
        """
noise
__ASTRBOT_STATUS_BEGIN__
hostname=vps-1
os_name=Linux 6.1 x86_64 GNU/Linux
cpu_name=AMD EPYC
cpu_percent=12.5
cpu_threads=4
mem_used_bytes=2147483648
mem_total_bytes=4294967296
swap_used_bytes=0
swap_total_bytes=1073741824
disk_used_bytes=10737418240
disk_total_bytes=21474836480
disk_percent=50
load_percent=25
upload_kbs=1.5
download_kbs=2.5
uptime_seconds=3661
__ASTRBOT_STATUS_END__
"""
    )

    assert snapshot.hostname == "vps-1"
    assert snapshot.cpu_name == "AMD EPYC"
    assert snapshot.cpu_percent == 12.5
    assert snapshot.cpu_threads == 4
    assert snapshot.uptime_seconds == 3661


def test_remote_snapshot_converts_to_status_card() -> None:
    server = _server()
    source = RemoteSystemDataSource(_remote_config(server))
    snapshot = parse_remote_status_output(
        """
__ASTRBOT_STATUS_BEGIN__
hostname=vps-1
os_name=Linux 6.1 x86_64 GNU/Linux
cpu_name=AMD EPYC
cpu_percent=12.5
cpu_threads=4
mem_used_bytes=2147483648
mem_total_bytes=4294967296
swap_used_bytes=0
swap_total_bytes=1073741824
disk_used_bytes=10737418240
disk_total_bytes=21474836480
disk_percent=50
load_percent=25
upload_kbs=1.5
download_kbs=2.5
uptime_seconds=3661
__ASTRBOT_STATUS_END__
"""
    )

    card = source._snapshot_to_card(server, snapshot)

    assert card.bot_name == "VPS"
    assert card.project_version == "SSH Remote"
    assert card.plugin_label == "Status"
    assert card.plugin_count == "Connected"
    assert card.uptime == "01:01:01"
    assert card.metrics[0].value == "12.5% [4 Threads]"
    assert card.metrics[1].value == "2.00 / 4.00 GB"


def test_build_connect_kwargs_prefers_password_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STATUS_TEST_PASSWORD", "from-env")
    server = replace(
        _server(),
        auth_type="password",
        password="from-config",
        password_env="STATUS_TEST_PASSWORD",
    )
    source = RemoteSystemDataSource(_remote_config(server))

    kwargs = source._build_connect_kwargs(server)

    assert kwargs["password"] == "from-env"


def test_build_connect_kwargs_uses_key_options(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STATUS_TEST_KEY_PASSPHRASE", "passphrase")
    server = replace(
        _server(),
        key_path="/home/bot/.ssh/status_key",
        key_passphrase_env="STATUS_TEST_KEY_PASSPHRASE",
        strict_host_key=False,
    )
    source = RemoteSystemDataSource(_remote_config(server))

    kwargs = source._build_connect_kwargs(server)

    assert kwargs["client_keys"] == ["/home/bot/.ssh/status_key"]
    assert kwargs["passphrase"] == "passphrase"
    assert kwargs["known_hosts"] is None


@pytest.mark.asyncio
async def test_collect_card_returns_error_card_on_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = _server()
    source = RemoteSystemDataSource(_remote_config(server))

    async def fail(_server: RemoteServerConfig) -> str:
        raise RuntimeError("permission denied")

    monkeypatch.setattr(source, "_run_remote_status_command", fail)

    card = await source.collect_card(server)

    assert card.bot_name == "VPS"
    assert card.plugin_count == "Failed"
    assert card.error_message == "permission denied"
    assert card.metrics[0].value == "N/A"
