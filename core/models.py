from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Metric:
    """
    单个指标的数据模型
    """

    icon_class: str  # 指标图标的CSS类
    label: str  # 指标名称
    value: str  # 指标值
    offset: float  # 指标的偏移量


@dataclass
class StatusPayload:
    """
    状态页面渲染所需的数据
    """

    css_style: str  # 内联的CSS样式
    bot_name: str  # 机器人名称
    metrics: list[Metric]  # 指标列表
    cpu_name: str  # CPU名称
    os_name: str  # 操作系统名称
    project_version: str  # 项目版本
    plugin_count: str  # 插件数量 (格式化后的字符串)
    upload_speed: str  # 上传速度
    download_speed: str  # 下载速度
    dashboard_name: str  # 仪表盘名称
    uptime: str  # 运行时间
    cards: list[StatusCard] | None = None  # 多服务器渲染时的卡片列表
    layout_class: str = ""  # 多卡片渲染布局类名


@dataclass
class StatusCard:
    """
    单台服务器状态卡的数据模型。
    """

    bot_name: str  # 卡片标题，通常是机器人名或服务器名
    metrics: list[Metric]  # 指标列表
    cpu_name: str  # CPU名称
    os_name: str  # 操作系统名称
    project_version: str  # AstrBot版本或远程服务器标识
    plugin_count: str  # 插件数量或远程状态
    upload_speed: str  # 上传速度
    download_speed: str  # 下载速度
    dashboard_name: str  # 仪表盘名称
    uptime: str  # 运行时间
    error_message: str = ""  # 远程采集失败时的提示
    version_label: str = "Version"  # 详情区版本字段标签
    plugin_label: str = "Plugins"  # 详情区插件/状态字段标签
    plugin_suffix: str = " loaded"  # 插件/状态字段后缀
