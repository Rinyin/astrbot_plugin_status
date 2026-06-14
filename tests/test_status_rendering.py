from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests
from jinja2 import Template
from PIL import Image

from tests.support import (
    create_core_package,
    install_astrbot_stubs,
    install_psutil_stub,
    load_core_module,
)

ROOT = Path(__file__).resolve().parents[1]
T2I_ENDPOINT = "http://localhost:8999/text2img/generate"
PACKAGE_NAME = "status_core_rendering_tests"

install_astrbot_stubs(include_event=True)
install_psutil_stub()
create_core_package(PACKAGE_NAME)

load_core_module(PACKAGE_NAME, "constants")
load_core_module(PACKAGE_NAME, "logger")
models_module = load_core_module(PACKAGE_NAME, "models")
load_core_module(PACKAGE_NAME, "utils")
load_core_module(PACKAGE_NAME, "data_source")
load_core_module(PACKAGE_NAME, "config_manager")
load_core_module(PACKAGE_NAME, "remote_data_source")
load_core_module(PACKAGE_NAME, "bot_identity_resolver")
html_render_module = load_core_module(PACKAGE_NAME, "html_render")

HtmlRender = html_render_module.HtmlRender
Metric = models_module.Metric
StatusCard = models_module.StatusCard


def _metric(
    icon_class: str, label: str, value: str, offset: float
) -> dict[str, object]:
    return {
        "icon_class": icon_class,
        "label": label,
        "value": value,
        "offset": offset,
    }


def _render_payload() -> tuple[str, dict[str, object]]:
    html = (ROOT / "templates/main.html").read_text(encoding="utf-8-sig")
    css = (ROOT / "templates/res/css/style.css").read_text(encoding="utf-8-sig")
    css = css.replace("${topBannerImage}", "")
    css = css.replace("${characterImage}", "")

    payload: dict[str, object] = {
        "css_style": f"<style>{css}</style>",
        "bot_name": "AstrBot",
        "metrics": [
            _metric("icon-cpu", "CPU", "12.3% - 3.20GHz [8 Core]", 297.55),
            _metric("icon-ram", "RAM", "4.25 / 16.00 GB", 249.11),
            _metric("icon-swap", "SWAP", "0.00 / 2.00 GB", 339.29),
            _metric("icon-disk", "DISK", "120.00 / 512.00 GB", 259.79),
            _metric("icon-load", "LOAD", "22.0% / 100%", 264.65),
        ],
        "cpu_name": "Apple M1 Pro",
        "os_name": "Darwin 25.0.0",
        "project_version": "AstrBot v4.0.0",
        "plugin_count": "12",
        "upload_speed": "1.2",
        "download_speed": "3.4",
        "dashboard_name": "AstrBot",
        "uptime": "00:12:34",
    }
    return html, payload


def test_background_paws_stay_inside_card() -> None:
    html = (ROOT / "templates/main.html").read_text(encoding="utf-8-sig")
    card_start = html.index('<div class="card')
    card_end = html.index("{% endmacro %}")

    for class_name in (
        "bg-tiny-paw",
        "bg-small-paw",
        "bg-medium-paw",
        "bg-big-paw",
    ):
        paw_index = html.index(class_name)
        assert card_start < paw_index < card_end


def test_template_viewport_matches_card_width() -> None:
    html = (ROOT / "templates/main.html").read_text(encoding="utf-8-sig")

    assert 'content="width=500' in html
    assert "height=1000" not in html


def test_rendered_template_contains_paw_decorations() -> None:
    html, payload = _render_payload()
    rendered = Template(html).render(
        **{
            key: [
                SimpleNamespace(**item) if isinstance(item, dict) else item
                for item in value
            ]
            if key == "metrics"
            else value
            for key, value in payload.items()
        }
    )

    assert 'class="card"' in rendered
    assert 'class="header"' in rendered
    assert 'class="card card-no-banner"' not in rendered
    assert rendered.count("bg-") >= 4


def test_rendered_template_supports_multiple_cards() -> None:
    html, payload = _render_payload()
    payload["cards"] = [
        {
            "bot_name": "Local",
            "metrics": payload["metrics"],
            "cpu_name": "CPU",
            "os_name": "OS",
            "project_version": "AstrBot",
            "plugin_count": "12",
            "upload_speed": "1.0",
            "download_speed": "2.0",
            "dashboard_name": "Local",
            "uptime": "00:00:01",
            "error_message": "",
            "version_label": "Version",
            "plugin_label": "Plugins",
            "plugin_suffix": " loaded",
        },
        {
            "bot_name": "Remote",
            "metrics": payload["metrics"],
            "cpu_name": "CPU",
            "os_name": "Linux",
            "project_version": "SSH Remote",
            "plugin_count": "Connected",
            "upload_speed": "3.0",
            "download_speed": "4.0",
            "dashboard_name": "Remote",
            "uptime": "00:00:02",
            "error_message": "",
            "version_label": "Source",
            "plugin_label": "Status",
            "plugin_suffix": "",
        },
    ]
    payload["layout_class"] = "cards-combined"

    rendered = Template(html).render(
        **{
            key: [
                SimpleNamespace(**item) if isinstance(item, dict) else item
                for item in value
            ]
            if key == "metrics"
            else value
            for key, value in payload.items()
        }
    )

    assert 'class="cards-container cards-combined"' in rendered
    assert rendered.count('<div class="card">') == 1
    assert rendered.count('<div class="card card-no-banner">') == 1
    assert rendered.count('class="header"') == 1


@pytest.mark.asyncio
async def test_render_payload_uses_truncated_bot_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeResolver:
        async def resolve(self, _event: object) -> str:
            return "SuperLongAstrBotDisplayName"

    class FakeDataSource:
        def get_metrics(self) -> list[object]:
            return []

        async def get_cpu_name(self) -> str:
            return "CPU"

        def get_os_name(self) -> str:
            return "OS"

        def get_project_version(self, _event: object) -> str:
            return "AstrBot"

        async def get_plugin_counts(self) -> int:
            return 0

        def get_net_speed_kbs(self) -> tuple[float, float]:
            return 0.0, 0.0

        def get_uptime_text(self) -> str:
            return "00:00:00"

    async def fake_html_render(*_args: object, **_kwargs: object) -> str:
        return "image-url"

    monkeypatch.setattr(html_render_module, "get_random_file_data_uri", lambda **_: "")
    monkeypatch.setattr(html_render_module, "inline_fonts_in_css", lambda css, _: css)

    renderer = HtmlRender(
        context=SimpleNamespace(),
        config_manager=SimpleNamespace(banner_paths=[]),
        base_dir=ROOT,
        plugin_data_dir=ROOT,
        html_render=fake_html_render,
        data_source=FakeDataSource(),
        bot_identity_resolver=FakeResolver(),
    )

    _, payload = await renderer.build_render_data(SimpleNamespace())

    assert payload.bot_name == "SuperL...ayName"


@pytest.mark.asyncio
async def test_render_status_images_can_return_separate_images(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeResolver:
        async def resolve(self, _event: object) -> str:
            return "LocalBot"

    class FakeDataSource:
        def get_metrics(self) -> list[object]:
            return [
                Metric("icon-cpu", "CPU", "1.0%", 335.9),
                Metric("icon-ram", "RAM", "1.00 / 2.00 GB", 169.6),
            ]

        async def get_cpu_name(self) -> str:
            return "CPU"

        def get_os_name(self) -> str:
            return "OS"

        def get_project_version(self, _event: object) -> str:
            return "AstrBot"

        async def get_plugin_counts(self) -> int:
            return 1

        def get_net_speed_kbs(self) -> tuple[float, float]:
            return 0.0, 0.0

        def get_uptime_text(self) -> str:
            return "00:00:01"

    class FakeRemoteSource:
        async def collect_cards(self) -> list[object]:
            return [
                StatusCard(
                    bot_name="Remote",
                    metrics=[Metric("icon-cpu", "CPU", "2.0%", 332.5)],
                    cpu_name="Remote CPU",
                    os_name="Linux",
                    project_version="SSH Remote",
                    plugin_count="Connected",
                    upload_speed="1.0",
                    download_speed="2.0",
                    dashboard_name="Remote",
                    uptime="00:00:02",
                    version_label="Source",
                    plugin_label="Status",
                    plugin_suffix="",
                )
            ]

    rendered_payloads: list[dict[str, object]] = []

    async def fake_html_render(
        _html: str,
        payload: dict[str, object],
        **_kwargs: object,
    ) -> str:
        rendered_payloads.append(payload)
        return f"image-{len(rendered_payloads)}"

    monkeypatch.setattr(html_render_module, "get_random_file_data_uri", lambda **_: "")
    monkeypatch.setattr(html_render_module, "inline_fonts_in_css", lambda css, _: css)

    renderer = HtmlRender(
        context=SimpleNamespace(),
        config_manager=SimpleNamespace(
            banner_paths=[],
            remote_status=SimpleNamespace(enabled=True, render_mode="separate"),
        ),
        base_dir=ROOT,
        plugin_data_dir=ROOT,
        html_render=fake_html_render,
        data_source=FakeDataSource(),
        remote_data_source=FakeRemoteSource(),
        bot_identity_resolver=FakeResolver(),
    )

    assert await renderer.render_status_images(SimpleNamespace()) == [
        "image-1",
        "image-2",
    ]
    assert len(rendered_payloads) == 2
    assert rendered_payloads[0]["cards"] is None
    assert rendered_payloads[1]["bot_name"] == "Remote"


def test_bottom_paw_decorations_remain_visible_inside_card() -> None:
    css = (ROOT / "templates/res/css/style.css").read_text(encoding="utf-8-sig")

    for class_name in ("bg-small-paw", "bg-big-paw"):
        rule = re.search(
            rf"^\s*\.{class_name}\s*\{{(?P<body>[^}}]+)\}}",
            css,
            re.MULTILINE,
        )
        assert rule is not None

        bottom = re.search(r"bottom:\s*(-?\d+)px", rule["body"])
        height = re.search(r"height:\s*(\d+)px", rule["body"])
        assert bottom is not None
        assert height is not None
        assert int(bottom.group(1)) > -int(height.group(1))


def test_t2i_render_has_no_large_white_bottom_gap() -> None:
    html, payload = _render_payload()
    post_data = {
        "tmpl": html,
        "tmpldata": payload,
        "json": True,
        "options": {"full_page": True, "type": "png", "scale": "device"},
    }

    try:
        response = requests.post(T2I_ENDPOINT, json=post_data, timeout=15)
    except requests.RequestException as exc:
        pytest.skip(f"T2I service is unavailable: {exc}")

    if response.status_code >= 500:
        pytest.skip(f"T2I service is unavailable: HTTP {response.status_code}")
    response.raise_for_status()

    image_id = response.json()["data"]["id"]
    image_url = f"http://localhost:8999/text2img/{image_id}"
    image_response = requests.get(image_url, timeout=15)
    image_response.raise_for_status()

    output_dir = ROOT / "tests" / "output"
    output_dir.mkdir(exist_ok=True)
    image_path = output_dir / "status_t2i_regression.jpg"
    image_path.write_bytes(image_response.content)

    image = Image.open(image_path).convert("RGB")
    width, height = image.size
    bottom_band = image.crop((0, max(0, height - 160), width, height))
    pixels = list(bottom_band.get_flattened_data())
    near_white = sum(
        1 for red, green, blue in pixels if red > 245 and green > 245 and blue > 245
    )
    near_white_ratio = near_white / len(pixels)

    assert width == 500
    assert near_white_ratio < 0.2
