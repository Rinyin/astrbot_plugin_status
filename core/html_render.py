from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path

from astrbot.api.event import AstrMessageEvent
from astrbot.api.star import Context

from .bot_identity_resolver import BotIdentityResolver
from .config_manager import ConfigManager
from .constants import (
    DEFAULT_DASHBOARD_NAME,
    MAX_RENDERED_BOT_NAME_LENGTH,
    RENDER_OPTIONS,
)
from .data_source import SystemDataSource
from .models import StatusCard, StatusPayload
from .remote_data_source import RemoteSystemDataSource
from .utils import get_random_file_data_uri, inline_fonts_in_css, truncate_middle

HtmlRenderCallable = Callable[..., Awaitable[str]]


class HtmlRender:
    """负责状态图 HTML 数据拼接、图片渲染和文本摘要构建。"""

    def __init__(
        self,
        *,
        context: Context,
        config_manager: ConfigManager,
        base_dir: Path,
        plugin_data_dir: Path,
        html_render: HtmlRenderCallable,
        data_source: SystemDataSource | None = None,
        remote_data_source: RemoteSystemDataSource | None = None,
        bot_identity_resolver: BotIdentityResolver | None = None,
    ) -> None:
        self.context = context
        self.config_manager = config_manager
        self.base_dir = base_dir
        self.plugin_data_dir = plugin_data_dir
        self.html_render = html_render
        self.template_path = self.base_dir / "templates" / "main.html"
        self.css_path = self.base_dir / "templates" / "res" / "css" / "style.css"
        self.character_dir = self.base_dir / "templates" / "res" / "image" / "character"
        self.default_banner_dir = (
            self.base_dir / "templates" / "res" / "image" / "banner"
        )
        self.render_options = dict(RENDER_OPTIONS)
        self.data_source = data_source or SystemDataSource(context, self.base_dir)
        remote_config = getattr(config_manager, "remote_status", None)
        self.remote_data_source = remote_data_source
        if self.remote_data_source is None and remote_config is not None:
            self.remote_data_source = RemoteSystemDataSource(remote_config)
        self.bot_identity_resolver = bot_identity_resolver or BotIdentityResolver(
            context,
            config_manager,
        )

    async def render_status_image(self, event: AstrMessageEvent) -> str:
        """构建状态卡数据，并调用 AstrBot html_render 生成第一张图片 URL。"""
        image_urls = await self.render_status_images(event)
        return image_urls[0]

    async def render_status_images(self, event: AstrMessageEvent) -> list[str]:
        """按配置生成一张组合状态图或多张独立状态图。"""
        image_urls, _ = await self.render_status_images_with_cards(event)
        return image_urls

    async def render_status_images_with_cards(
        self,
        event: AstrMessageEvent,
    ) -> tuple[list[str], list[StatusCard]]:
        """生成状态图，并返回同一次采集得到的状态卡数据。"""
        cards = await self.build_status_cards(event)
        if self._should_render_separate(cards):
            image_urls: list[str] = []
            for card in cards:
                html_content, payload = await self.build_render_data(
                    event,
                    cards=[card],
                )
                image_urls.append(
                    await self.html_render(
                        html_content,
                        asdict(payload),
                        return_url=True,
                        options=self.render_options,
                    )
                )
            return image_urls, cards

        html_content, payload = await self.build_render_data(event, cards=cards)
        return [
            await self.html_render(
                html_content,
                asdict(payload),
                return_url=True,
                options=self.render_options,
            )
        ], cards

    async def build_status_cards(self, event: AstrMessageEvent) -> list[StatusCard]:
        """构建本机和远程服务器状态卡。"""
        cards = [await self._build_local_status_card(event)]
        if self.remote_data_source is not None:
            cards.extend(await self.remote_data_source.collect_cards())
        return cards

    def _should_render_separate(self, cards: list[StatusCard]) -> bool:
        remote_config = getattr(self.config_manager, "remote_status", None)
        return (
            remote_config is not None
            and remote_config.enabled
            and remote_config.render_mode == "separate"
            and len(cards) > 1
        )

    async def build_status_text(self, event: AstrMessageEvent) -> str:
        """构建给 LLM tool 返回的纯文本状态摘要。"""
        return self.build_status_text_from_cards(await self.build_status_cards(event))

    def build_status_text_from_cards(self, cards: list[StatusCard]) -> str:
        """基于已采集的状态卡构建纯文本摘要，避免重复 SSH 采集。"""
        current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        sections: list[str] = []
        for index, card in enumerate(cards, start=1):
            metrics_map = {m.label: m.value for m in card.metrics}
            header = (
                "系统状态信息"
                if len(cards) == 1
                else f"服务器 {index}: {card.bot_name}"
            )
            sections.append(
                f"""\
{header}
================
名称: {card.bot_name}
当前时间: {current_time}
来源: {card.project_version}
运行时间: {card.uptime}
{card.plugin_label}: {card.plugin_count}{card.plugin_suffix}
{f"错误: {card.error_message}" if card.error_message else ""}

系统信息
--------
操作系统: {card.os_name}
CPU: {card.cpu_name}

资源使用
--------
CPU: {metrics_map.get("CPU", "N/A")}
内存: {metrics_map.get("RAM", "N/A")}
交换: {metrics_map.get("SWAP", "N/A")}
磁盘: {metrics_map.get("DISK", "N/A")}
负载: {metrics_map.get("LOAD", "N/A")}

网络
----
网络速度: ↑{card.upload_speed} KB/s ↓{card.download_speed} KB/s"""
            )
        return "\n\n".join(sections)

    async def _build_local_status_card(self, event: AstrMessageEvent) -> StatusCard:
        """构建本机状态卡。"""
        metrics = self.data_source.get_metrics()
        cpu_name = await self.data_source.get_cpu_name()
        os_name = self.data_source.get_os_name()
        project_version = self.data_source.get_project_version(event)
        plugin_count = await self.data_source.get_plugin_counts()
        upload_kbs, download_kbs = self.data_source.get_net_speed_kbs()
        uptime = self.data_source.get_uptime_text()
        bot_name = await self.bot_identity_resolver.resolve(event)

        return StatusCard(
            bot_name=bot_name,
            metrics=metrics,
            cpu_name=cpu_name,
            os_name=os_name,
            project_version=project_version,
            plugin_count=str(plugin_count),
            upload_speed=f"{upload_kbs:.1f}",
            download_speed=f"{download_kbs:.1f}",
            dashboard_name=DEFAULT_DASHBOARD_NAME,
            uptime=uptime,
        )

    async def build_render_data(
        self,
        event: AstrMessageEvent,
        cards: list[StatusCard] | None = None,
    ) -> tuple[str, StatusPayload]:
        """构建 HTML 模板和渲染 payload。"""
        html = self.template_path.read_text(encoding="utf-8-sig")
        banner_uri = get_random_file_data_uri(
            paths=self.config_manager.banner_paths,
            base_dir=self.base_dir,
            plugin_data_dir=self.plugin_data_dir,
            is_user_path=True,
            log_prefix="尝试使用自定义 Banner",
        )

        if not banner_uri:
            banner_uri = get_random_file_data_uri(
                directory=self.default_banner_dir,
                base_dir=self.base_dir,
                plugin_data_dir=self.plugin_data_dir,
                log_prefix="使用默认 Banner",
            )

        character_uri = get_random_file_data_uri(
            directory=self.character_dir,
            base_dir=self.base_dir,
            plugin_data_dir=self.plugin_data_dir,
        )

        css = self.css_path.read_text(encoding="utf-8-sig")
        css = css.replace("${topBannerImage}", banner_uri or "")
        css = css.replace("${characterImage}", character_uri or "")
        css = inline_fonts_in_css(css, self.base_dir)

        status_cards = cards or [await self._build_local_status_card(event)]
        render_cards = [
            replace(
                card,
                bot_name=truncate_middle(card.bot_name, MAX_RENDERED_BOT_NAME_LENGTH),
            )
            for card in status_cards
        ]
        primary = render_cards[0]

        payload = StatusPayload(
            css_style=f"<style>{css}</style>",
            bot_name=primary.bot_name,
            metrics=primary.metrics,
            cpu_name=primary.cpu_name,
            os_name=primary.os_name,
            project_version=primary.project_version,
            plugin_count=primary.plugin_count,
            upload_speed=primary.upload_speed,
            download_speed=primary.download_speed,
            dashboard_name=primary.dashboard_name,
            uptime=primary.uptime,
            cards=render_cards if len(render_cards) > 1 else None,
            layout_class="cards-combined" if len(render_cards) > 1 else "",
        )
        return html, payload
