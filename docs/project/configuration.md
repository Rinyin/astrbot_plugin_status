# 配置说明

配置真源是根目录 `_conf_schema.json`。修改配置字段时必须同步更新 README、本文档和相关测试。

## 字段

| 字段 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `auto_use_current_name` | `bool` | `true` | 自动获取机器人自身名称或标识；取不到时回退到平台实例 ID，再取不到时使用 `bot_name`。 |
| `bot_name` | `string` | `AstrBot` | 显示在状态卡片上的机器人名称。 |
| `banner_image` | `file` | `[]` | 自定义状态背景图，可上传多张随机展示。 |
| `enable_remote_status` | `bool` | `false` | 是否通过 SSH 采集远程服务器状态。 |
| `remote_status_render_mode` | `string` | `combined` | 多服务器图片模式：`combined` 合并为一张图，`separate` 分别发送多张图。 |
| `remote_servers` | `object` | 全部关闭 | 面向用户的远程服务器 1-5 表单槽位。 |
| `remote_status_connect_timeout` | `int` | `8` | SSH 连接超时秒数。 |
| `remote_status_command_timeout` | `int` | `8` | 远程状态命令超时秒数。 |
| `remote_status_max_concurrency` | `int` | `3` | 远程服务器最大并发采集数。 |
| `enable_llm_analysis` | `bool` | `false` | `/状态` 返回图片后是否调用 LLM 分析。 |
| `vision_provider_id` | `string` | 空字符串 | 识图模型 provider。留空时优先使用 AstrBot 全局图片描述模型，再回退到当前会话模型。 |
| `comment_provider_id` | `string` | 空字符串 | 文本转述 provider。留空时使用当前会话模型。 |
| `vision_prompt` | `string` | `把图片中各种指标用文字描述出来` | 发送给视觉模型的提示词。 |
| `comment_prompt` | `string` | 见 schema | 发送给文本模型的提示词，使用 `{description}` 表示识图结果占位符。 |

## 远程服务器配置

用户在 AstrBot 管理面板中通过 `remote_servers` 配置远程服务器。该分组提供 `server_1` 到 `server_5` 五个固定槽位；开启某个槽位的 `enabled` 后，再填写连接字段即可。

每个服务器槽位支持下列字段：

| 字段 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `enabled` | `bool` | `false` | 是否启用该服务器。 |
| `name` | `string` | `host` | 状态卡标题。 |
| `host` | `string` | 必填 | SSH 主机名或 IP。 |
| `port` | `int` | `22` | SSH 端口。 |
| `username` | `string` | 必填 | SSH 用户名。 |
| `auth_type` | `string` | `key` | `key` 或 `password`。 |
| `password` | `string` | 空字符串 | SSH 密码；建议优先使用 `password_env`。 |
| `password_env` | `string` | 空字符串 | 从环境变量读取 SSH 密码。 |
| `key_path` | `string` | 空字符串 | 私钥路径；留空时使用默认 SSH key/agent。 |
| `key_passphrase_env` | `string` | 空字符串 | 从环境变量读取私钥口令。 |
| `strict_host_key` | `bool` | `true` | 是否校验 host key。 |
| `known_hosts` | `string` | 空字符串 | 自定义 known_hosts 文件路径。 |
| `disk_path` | `string` | `/` | 远程磁盘统计路径。 |

远程采集当前面向 Linux 服务器，通过 SSH 执行只读 shell 命令读取 `/proc`、`df`、`uname` 等状态信息；远程主机不需要安装 Python 或 psutil。某台远程服务器连接或命令失败时，插件会生成该服务器的错误状态卡，不影响本机状态和其他服务器状态。

## 配置维护规则

- README 中的配置表必须和 `_conf_schema.json` 保持一致。
- 运行时代码通过 `core.config_manager.ConfigManager` 读取配置，业务流程不要直接散落调用 `config.get(...)`。
- 删除、重命名或改变字段类型时，必须说明兼容影响。
- Provider 字段使用 AstrBot 的 `select_provider` 特殊选择器。
- `banner_image` 是用户文件路径入口，读取时必须保留路径范围检查。
- `remote_servers` 中的密码和私钥口令字段不得写入日志；文档和示例优先使用环境变量。
- `auto_use_current_name` 表示状态卡片优先显示机器人自身身份，不表示命令发送者名称；平台无法提供机器人名称时按 `event.get_platform_id()`、`bot_name` 顺序回退。OneBot v11 平台标识使用 AstrBot 的真实名称 `aiocqhttp`，并通过 `get_login_info.nickname` 尝试获取机器人昵称。
- 状态卡片渲染 payload 会限制机器人名称或服务器名称展示长度，超长时在中间用 `...` 省略；`HtmlRender.build_status_text()` 的文本摘要保留完整名称。
- `comment_prompt` 修改时必须保留 `{description}` 语义，或同步修改代码中的替换逻辑。
