from __future__ import annotations

import asyncio
import os
import shlex
from dataclasses import dataclass

from .config_manager import RemoteServerConfig, RemoteStatusConfig
from .logger import logger
from .models import Metric, StatusCard

STATUS_BEGIN_MARKER = "__ASTRBOT_STATUS_BEGIN__"
STATUS_END_MARKER = "__ASTRBOT_STATUS_END__"

REMOTE_LINUX_STATUS_SCRIPT = r"""
disk_path=__DISK_PATH__

read_cpu() {
    awk '/^cpu / {print $2" "$3" "$4" "$5" "$6" "$7" "$8" "$9" "$10" "$11}' /proc/stat 2>/dev/null
}

calc_cpu() {
    awk -v a="$1" -v b="$2" 'BEGIN {
        split(a, av, " ");
        split(b, bv, " ");
        idle1 = av[4] + av[5];
        idle2 = bv[4] + bv[5];
        total1 = 0;
        total2 = 0;
        for (i = 1; i <= 10; i++) {
            total1 += av[i];
            total2 += bv[i];
        }
        delta_total = total2 - total1;
        delta_idle = idle2 - idle1;
        if (delta_total <= 0) {
            print "0.0";
        } else {
            printf "%.1f", ((delta_total - delta_idle) * 100.0) / delta_total;
        }
    }'
}

read_net() {
    awk -F '[: ]+' 'NR > 2 && $2 != "lo" {rx += $3; tx += $11} END {printf "%.0f %.0f", tx, rx}' /proc/net/dev 2>/dev/null
}

calc_net() {
    awk -v a="$1" -v b="$2" 'BEGIN {
        split(a, av, " ");
        split(b, bv, " ");
        up = (bv[1] - av[1]) / 0.2 / 1024.0;
        down = (bv[2] - av[2]) / 0.2 / 1024.0;
        if (up < 0) {
            up = 0;
        }
        if (down < 0) {
            down = 0;
        }
        printf "%.1f %.1f", up, down;
    }'
}

cpu_a="$(read_cpu)"
net_a="$(read_net)"
sleep 0.2
cpu_b="$(read_cpu)"
net_b="$(read_net)"

cpu_percent="$(calc_cpu "$cpu_a" "$cpu_b")"
net_speed="$(calc_net "$net_a" "$net_b")"

cpu_name="$(awk -F ':' '/model name|Hardware|Processor/ {gsub(/^[ \t]+/, "", $2); print $2; exit}' /proc/cpuinfo 2>/dev/null)"
if [ -z "$cpu_name" ]; then
    cpu_name="Unknown CPU"
fi

cpu_threads="$(getconf _NPROCESSORS_ONLN 2>/dev/null)"
if [ -z "$cpu_threads" ]; then
    cpu_threads="$(grep -c '^processor' /proc/cpuinfo 2>/dev/null)"
fi
if [ -z "$cpu_threads" ] || [ "$cpu_threads" -le 0 ] 2>/dev/null; then
    cpu_threads="1"
fi

mem_line="$(awk '/MemTotal:/ {total=$2*1024} /MemAvailable:/ {avail=$2*1024} END {printf "%.0f %.0f", total-avail, total}' /proc/meminfo 2>/dev/null)"
swap_line="$(awk '/SwapTotal:/ {total=$2*1024} /SwapFree:/ {free=$2*1024} END {printf "%.0f %.0f", total-free, total}' /proc/meminfo 2>/dev/null)"
disk_line="$(df -B1 -P "$disk_path" 2>/dev/null | awk 'NR == 2 {gsub("%", "", $5); print $3" "$2" "$5}')"
if [ -z "$disk_line" ]; then
    disk_line="0 0 0"
fi

load1="$(awk '{print $1}' /proc/loadavg 2>/dev/null)"
load_percent="$(awk -v load="$load1" -v cpus="$cpu_threads" 'BEGIN {
    if (cpus <= 0) {
        cpus = 1;
    }
    pct = (load / cpus) * 100.0;
    if (pct > 100) {
        pct = 100;
    }
    if (pct < 0) {
        pct = 0;
    }
    printf "%.1f", pct;
}')"

uptime_seconds="$(awk '{printf "%.0f", $1}' /proc/uptime 2>/dev/null)"
if [ -z "$uptime_seconds" ]; then
    uptime_seconds="0"
fi

os_name="$(uname -srmo 2>/dev/null || uname -a 2>/dev/null)"
hostname="$(hostname 2>/dev/null)"

set -- $mem_line
mem_used="$1"
mem_total="$2"
set -- $swap_line
swap_used="$1"
swap_total="$2"
set -- $disk_line
disk_used="$1"
disk_total="$2"
disk_percent="$3"
set -- $net_speed
upload_kbs="$1"
download_kbs="$2"

printf '%s\n' "__ASTRBOT_STATUS_BEGIN__"
printf 'hostname=%s\n' "$hostname"
printf 'os_name=%s\n' "$os_name"
printf 'cpu_name=%s\n' "$cpu_name"
printf 'cpu_percent=%s\n' "$cpu_percent"
printf 'cpu_threads=%s\n' "$cpu_threads"
printf 'mem_used_bytes=%s\n' "$mem_used"
printf 'mem_total_bytes=%s\n' "$mem_total"
printf 'swap_used_bytes=%s\n' "$swap_used"
printf 'swap_total_bytes=%s\n' "$swap_total"
printf 'disk_used_bytes=%s\n' "$disk_used"
printf 'disk_total_bytes=%s\n' "$disk_total"
printf 'disk_percent=%s\n' "$disk_percent"
printf 'load_percent=%s\n' "$load_percent"
printf 'upload_kbs=%s\n' "$upload_kbs"
printf 'download_kbs=%s\n' "$download_kbs"
printf 'uptime_seconds=%s\n' "$uptime_seconds"
printf '%s\n' "__ASTRBOT_STATUS_END__"
"""


@dataclass(slots=True)
class RemoteStatusSnapshot:
    """远程命令输出解析后的状态快照。"""

    hostname: str
    os_name: str
    cpu_name: str
    cpu_percent: float
    cpu_threads: int
    mem_used_bytes: float
    mem_total_bytes: float
    swap_used_bytes: float
    swap_total_bytes: float
    disk_used_bytes: float
    disk_total_bytes: float
    disk_percent: float
    load_percent: float
    upload_kbs: float
    download_kbs: float
    uptime_seconds: int


class RemoteSystemDataSource:
    """通过 SSH 采集远程服务器状态。"""

    def __init__(self, config: RemoteStatusConfig) -> None:
        self.config = config

    async def collect_cards(self) -> list[StatusCard]:
        """并发采集所有启用的远程服务器状态。"""
        servers = [server for server in self.config.servers if server.enabled]
        if not self.config.enabled or not servers:
            return []

        semaphore = asyncio.Semaphore(self.config.max_concurrency)

        async def collect_one(server: RemoteServerConfig) -> StatusCard:
            async with semaphore:
                return await self.collect_card(server)

        return list(await asyncio.gather(*(collect_one(server) for server in servers)))

    async def collect_card(self, server: RemoteServerConfig) -> StatusCard:
        """采集单台服务器状态，失败时返回错误卡。"""
        try:
            stdout = await self._run_remote_status_command(server)
            snapshot = parse_remote_status_output(stdout)
            return self._snapshot_to_card(server, snapshot)
        except Exception as e:
            logger.warning(
                f"Failed to collect remote status from {server.name}@{server.host}: {e}"
            )
            return self._error_card(server, self._friendly_error(e))

    async def _run_remote_status_command(self, server: RemoteServerConfig) -> str:
        try:
            import asyncssh
        except ImportError as e:
            raise RuntimeError("asyncssh is not installed") from e

        connect_kwargs = self._build_connect_kwargs(server)
        conn = await asyncio.wait_for(
            asyncssh.connect(**connect_kwargs),
            timeout=self.config.connect_timeout,
        )
        try:
            result = await asyncio.wait_for(
                conn.run(self._build_status_command(server), check=False),
                timeout=self.config.command_timeout,
            )
        finally:
            conn.close()
            await conn.wait_closed()

        if result.exit_status != 0:
            stderr = str(result.stderr or "").strip()
            raise RuntimeError(stderr or f"remote command exited {result.exit_status}")
        return str(result.stdout or "")

    def _build_connect_kwargs(self, server: RemoteServerConfig) -> dict[str, object]:
        kwargs: dict[str, object] = {
            "host": server.host,
            "port": server.port,
            "username": server.username,
        }
        if server.auth_type == "password":
            password = self._secret_value(server.password, server.password_env)
            if password:
                kwargs["password"] = password
        else:
            if server.key_path:
                kwargs["client_keys"] = [server.key_path]
            passphrase = self._secret_value(
                "",
                server.key_passphrase_env,
            )
            if passphrase:
                kwargs["passphrase"] = passphrase

        if server.strict_host_key:
            if server.known_hosts:
                kwargs["known_hosts"] = server.known_hosts
        else:
            kwargs["known_hosts"] = None
        return kwargs

    def _build_status_command(self, server: RemoteServerConfig) -> str:
        disk_path = shlex.quote(server.disk_path or "/")
        return REMOTE_LINUX_STATUS_SCRIPT.replace("__DISK_PATH__", disk_path)

    @staticmethod
    def _secret_value(value: str, env_name: str) -> str:
        if env_name:
            env_value = os.getenv(env_name, "")
            if env_value:
                return env_value
        return value

    def _snapshot_to_card(
        self,
        server: RemoteServerConfig,
        snapshot: RemoteStatusSnapshot,
    ) -> StatusCard:
        mem_pct = _percent(snapshot.mem_used_bytes, snapshot.mem_total_bytes)
        swap_pct = _percent(snapshot.swap_used_bytes, snapshot.swap_total_bytes)
        disk_pct = snapshot.disk_percent or _percent(
            snapshot.disk_used_bytes,
            snapshot.disk_total_bytes,
        )

        return StatusCard(
            bot_name=server.name or snapshot.hostname or server.host,
            metrics=[
                Metric(
                    icon_class="icon-cpu",
                    label="CPU",
                    value=_cpu_display(snapshot.cpu_percent, snapshot.cpu_threads),
                    offset=_offset(snapshot.cpu_percent),
                ),
                Metric(
                    icon_class="icon-ram",
                    label="RAM",
                    value=_usage_display(
                        snapshot.mem_used_bytes, snapshot.mem_total_bytes
                    ),
                    offset=_offset(mem_pct),
                ),
                Metric(
                    icon_class="icon-swap",
                    label="SWAP",
                    value=_usage_display(
                        snapshot.swap_used_bytes,
                        snapshot.swap_total_bytes,
                    ),
                    offset=_offset(swap_pct),
                ),
                Metric(
                    icon_class="icon-disk",
                    label="DISK",
                    value=_usage_display(
                        snapshot.disk_used_bytes,
                        snapshot.disk_total_bytes,
                    ),
                    offset=_offset(disk_pct),
                ),
                Metric(
                    icon_class="icon-load",
                    label="LOAD",
                    value=f"{snapshot.load_percent:.1f}% / 100%",
                    offset=_offset(snapshot.load_percent),
                ),
            ],
            cpu_name=snapshot.cpu_name,
            os_name=snapshot.os_name or "Remote Linux",
            project_version="SSH Remote",
            plugin_count="Connected",
            upload_speed=f"{snapshot.upload_kbs:.1f}",
            download_speed=f"{snapshot.download_kbs:.1f}",
            dashboard_name=server.name or "Remote",
            uptime=_uptime_text(snapshot.uptime_seconds),
            version_label="Source",
            plugin_label="Status",
            plugin_suffix="",
        )

    def _error_card(self, server: RemoteServerConfig, message: str) -> StatusCard:
        metrics = [
            Metric("icon-cpu", "CPU", "N/A", _offset(0.0)),
            Metric("icon-ram", "RAM", "N/A", _offset(0.0)),
            Metric("icon-swap", "SWAP", "N/A", _offset(0.0)),
            Metric("icon-disk", "DISK", "N/A", _offset(0.0)),
            Metric("icon-load", "LOAD", "N/A", _offset(0.0)),
        ]
        return StatusCard(
            bot_name=server.name or server.host,
            metrics=metrics,
            cpu_name="Unavailable",
            os_name=f"{server.host}:{server.port}",
            project_version="SSH Remote",
            plugin_count="Failed",
            upload_speed="0.0",
            download_speed="0.0",
            dashboard_name=server.name or "Remote",
            uptime="N/A",
            error_message=message,
            version_label="Source",
            plugin_label="Status",
            plugin_suffix="",
        )

    @staticmethod
    def _friendly_error(error: Exception) -> str:
        message = str(error).strip() or error.__class__.__name__
        if len(message) > 120:
            return message[:117] + "..."
        return message


def parse_remote_status_output(output: str) -> RemoteStatusSnapshot:
    """解析远程脚本输出。"""
    values = _extract_key_values(output)
    if not values:
        raise ValueError("remote status output is empty or malformed")

    return RemoteStatusSnapshot(
        hostname=values.get("hostname", ""),
        os_name=values.get("os_name", ""),
        cpu_name=values.get("cpu_name", "Unknown CPU") or "Unknown CPU",
        cpu_percent=_float_value(values, "cpu_percent"),
        cpu_threads=max(1, _int_value(values, "cpu_threads", 1)),
        mem_used_bytes=_float_value(values, "mem_used_bytes"),
        mem_total_bytes=_float_value(values, "mem_total_bytes"),
        swap_used_bytes=_float_value(values, "swap_used_bytes"),
        swap_total_bytes=_float_value(values, "swap_total_bytes"),
        disk_used_bytes=_float_value(values, "disk_used_bytes"),
        disk_total_bytes=_float_value(values, "disk_total_bytes"),
        disk_percent=_float_value(values, "disk_percent"),
        load_percent=_float_value(values, "load_percent"),
        upload_kbs=_float_value(values, "upload_kbs"),
        download_kbs=_float_value(values, "download_kbs"),
        uptime_seconds=max(0, _int_value(values, "uptime_seconds")),
    )


def _extract_key_values(output: str) -> dict[str, str]:
    values: dict[str, str] = {}
    active = False
    for line in output.splitlines():
        if line == STATUS_BEGIN_MARKER:
            active = True
            continue
        if line == STATUS_END_MARKER:
            break
        if not active:
            continue
        key, separator, value = line.partition("=")
        if separator:
            values[key.strip()] = value.strip()
    return values


def _float_value(values: dict[str, str], key: str, default: float = 0.0) -> float:
    try:
        return float(values.get(key, default))
    except (TypeError, ValueError):
        return default


def _int_value(values: dict[str, str], key: str, default: int = 0) -> int:
    try:
        return int(float(values.get(key, default)))
    except (TypeError, ValueError):
        return default


def _usage_display(used_bytes: float, total_bytes: float) -> str:
    used_gb = used_bytes / (1024**3)
    total_gb = total_bytes / (1024**3)
    return f"{used_gb:.2f} / {total_gb:.2f} GB"


def _cpu_display(cpu_percent: float, cpu_threads: int) -> str:
    suffix = "" if cpu_threads == 1 else "s"
    return f"{cpu_percent:.1f}% [{cpu_threads} Thread{suffix}]"


def _percent(used: float, total: float) -> float:
    if total <= 0:
        return 0.0
    return (used / total) * 100.0


def _offset(percent: float) -> float:
    p = min(100.0, max(0.0, percent))
    return 339.29 * (1.0 - (p / 100.0))


def _uptime_text(seconds: int) -> str:
    days, rem = divmod(max(0, seconds), 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    if days > 0:
        return f"{days}天{hours}小时{minutes}分"
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"
