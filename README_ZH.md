<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./assets/header-dark.svg?v=282">
  <source media="(prefers-color-scheme: light)" srcset="./assets/header-light.svg?v=282">
  <img alt="DroidPath：通过无障碍树而非截图来控制 Android 的 AI 代理工具" src="./assets/header-dark.svg?v=282" width="100%">
</picture>

# DroidPath
<!-- mcp-name: io.github.V0val0x/droidpath -->

**别再为了点一个 Android 按钮狂烧视觉 Token。** DroidPath 是一个基于 Rust + Kotlin 的 MCP 服务器与确定性 QA 运行器：它为 AI 代理提供实时无障碍 Shadow DOM，用持久化 A* 路由图记住跨屏路径，在付款/发送/删除前硬性拦截，并输出无 PII 的 JUnit XML 与 OpenTelemetry 追踪数据。无需 root，MIT 协议。

[![Stars](./assets/badges/stars.svg)](https://github.com/V0val0x/DroidPath/stargazers)
[![GitHub Release](https://img.shields.io/github/v/release/V0val0x/DroidPath?label=release&labelColor=1F242D&color=2EA043)](https://github.com/V0val0x/DroidPath/releases)
[![PyPI](https://img.shields.io/pypi/v/droidpath?label=PyPI&labelColor=0B0D0F&color=56D9E8)](https://pypi.org/project/droidpath/)
[![CI](https://github.com/V0val0x/DroidPath/actions/workflows/ci.yml/badge.svg)](https://github.com/V0val0x/DroidPath/actions/workflows/ci.yml)
[![MCP server score on Glama](https://glama.ai/mcp/servers/V0val0x/DroidPath/badges/score.svg)](https://glama.ai/mcp/servers/V0val0x/DroidPath)
[![Listed on mcpservers.org](https://mcpservers.org/badge.svg)](https://mcpservers.org/servers/v0val0x/droidpath)
[![License: MIT](./assets/badges/license.svg)](./LICENSE)

[English](README.md) | [Русский](README_RU.md) | **简体中文** | [Website](https://v0val0x.github.io/DroidPath/) | [24 秒演示](https://github.com/V0val0x/DroidPath/releases/download/v2.8.0/droidpath_v2.8_16x9_60fps.mp4) | [Full Guide](docs/guide.md)

<a href="https://github.com/V0val0x/DroidPath/releases/download/v2.8.0/droidpath_v2.8_16x9_60fps.mp4"><img src="assets/demo-v28.gif" alt="DroidPath v2.8.0 Pixel 10a 实机演示：深滚动 24 条账单定位 #4082、单次 batch 填写 3 个表单、拦截提示注入 $4,900 转账（requires_confirmation）、FLAG_SECURE 自动暂停与 OTLP/HTTP 追踪" width="100%"></a>

<sub>24 秒 v2.8.0 实机演示（点击查看 1080p 60 fps MP4）：Pixel 10a 深滚动 24 条账单至 <code>#4082</code>、<code>android_batch_actions</code> 批量填写、运行时拦截提示注入转账（<code>requires_confirmation</code>）、<code>FLAG_SECURE</code> 锁定与 OTLP/HTTP waterfall。</sub>

---

## 为什么工程师从“截图循环”转向 DroidPath

| | 基于截图循环的手机代理 | DroidPath |
|---|---|---|
| **屏幕读取** | adb PNG 截图 `704.4 ms` + 视觉编码（[日志](benchmarks/logs/agentic_live_2026-12-08.json)，[方法](docs/benchmarks.md)） | Pixel 10a 实时无障碍读取 `37.68 ms`（[日志](benchmarks/logs/agentic_live_2026-12-08.json)，[方法](docs/benchmarks.md)） |
| **屏幕上下文体积** | 图片 Token + 脆弱的像素坐标猜测 | `include_screen` 仅 `295` o200k tokens，100% 保留可交互元素与标签（[对比](docs/tool-comparison.md)） |
| **重复导航** | 每次运行都要重新规划每一屏 | 持久化 A* 图（`shadow_graph.json`）通过单次 `android_navigate_to_node` 走完已知多屏路径 |
| **高风险操作** | 依赖模型自觉拒绝“支付/发送/删除” | 运行时硬门控返回 `requires_confirmation`，遇到 `FLAG_SECURE` 自动暂停 |
| **CI / QA 与可观测性** | 依赖昂贵且不稳定的 LLM 重试 | 确定性 `run-flow` YAML 运行器、JUnit XML、GitHub Action、原生 OTLP/HTTP 追踪 |

---

## 60 秒快速上手

需要 `adb` 以及一台已开启 USB 或无线调试的 Android 8.0+ 手机或模拟器。

```bash
curl -fsSL https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.sh | bash -s -- --configure-mcp all --deploy
```

脚本会校验 SHA-256、安装 `droidpath-mcp`、启动设备端 Kotlin 守护进程，并自动配置 Cursor、Claude、Gemini 和 Antigravity。建议执行前先[阅读脚本内容](scripts/install.sh)。

<details>
<summary>Windows、npm、Python SDK、Docker 或纯手机端运行</summary>

**Windows PowerShell**
```powershell
$env:DROIDPATH_DEPLOY="1"; $env:DROIDPATH_CONFIGURE_MCP="all"; irm https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.ps1 | iex
```

**npm（CLI 与零配置 MCP 封装）**
```bash
npx -y droidpath start --configure
```

**Python SDK**
```bash
pip install droidpath
```

**无需电脑：** 安装 arm64 [Android Companion 应用](android-app)，直接在手机本地运行 DroidPath。

</details>

然后直接对你的 AI 代理说：

> 打开我手机上的设置，进入电池页面，告诉我当前电量。

或在 CI 中运行确定性合成检测，输出 JUnit XML 和 OpenTelemetry 追踪：

```bash
droidpath-mcp run-flow examples/flows/settings_smoke.yaml \
  --junit droidpath-junit.xml \
  --otlp-endpoint http://127.0.0.1:4318
```

若连接异常，运行 `npx -y droidpath doctor --fix` 自动修复 `adb` 端口转发并检查客户端配置。

---

## v2.8.0 新增内容

- **原生 OpenTelemetry OTLP/HTTP 追踪（[文档](docs/observability-otel.md)）：** Rust 内置导出器（`POST /v1/traces`，`tokio` + `rustls`，无需 sidecar），可将结构化 Span（`droidpath.synthetic_flow`、`droidpath.tree_read`、`droidpath.route`、`droidpath.action`、`droidpath.safety_gate`）直接发送至 **Dynatrace**、**Jaeger** 或 **Grafana Tempo**，全程零 PII。
- **确定性 QA / 合成监控运行器（`droidpath-mcp run-flow`）：** 执行可版本管理的 YAML/JSON 流程（[示例](examples/flows/settings_smoke.yaml)），支持 `--param` 参数替换、无设备 `--dry-run` 校验、无 PII `--junit` XML 报告及明确退出码（`0` 通过、`1` 失败、`2` 配置错误、`3` 安全门控拦截）。
- **可复用 GitHub Action（[`action.yml`](action.yml)，[文档](docs/github-action.md)）：** 在 PR 上校验流程，或在模拟器/真机上定时运行合成监控，自动生成 `$GITHUB_STEP_SUMMARY` 汇总、上传 JUnit 产物并隐藏 OTLP 密钥。
- **主流框架适配器与迁移指南（[示例](examples/integrations/README.md)）：** 内置 **OpenAI Agents SDK**、**CrewAI**、**LangChain**、**Gemini CLI** 与 **OpenCode/Cline** 适配器，附 [`mobile-mcp` 迁移指南](docs/migrate-from-mobile-mcp.md)。
- **本地 LLM 评测、安全基准与私有代理：** 18 场景离线评测（[`benchmarks/local_llm_eval/`](benchmarks/local_llm_eval/)）、Bank-Drain 安全基准（[`benchmarks/safety_benchmark/`](benchmarks/safety_benchmark/)）、4 模型实测数据、[社区排行榜](benchmarks/leaderboard/)以及 100% 本地运行的手机代理（[`examples/local-private-agent/`](examples/local-private-agent/)）。

---

## 架构概览

```
AI 代理 / CI ──► droidpath-mcp (Rust) ──► ADB loopback / Relay ──► android-daemon (Kotlin)
                   ├─ 17 个 MCP 工具                                  ├─ UiAutomation Shadow DOM
                   ├─ 持久化 A* 路由图                                ├─ 设备端密码脱敏
                   ├─ 安全门控 & FLAG_SECURE                          └─ Finger 类型触摸注入
                   └─ 原生 OTLP/HTTP + JUnit
```

1. **读名称，不猜像素。** 守护进程实时推送无障碍增量变化，代理拿到的是“Directions，按钮，209, 1696”，无需在图片中猜坐标。
2. **路线自动沉淀。** 每次界面跳转都会更新 `shadow_graph.json`。下次只需一次 `android_navigate_to_node` 即可本地走完多步路径，省去 5–10 轮 LLM 调用。
3. **默认安全。** 付款、转账、发送、卸载与破坏性确认框会返回 `requires_confirmation`。密码框在设备端直接遮蔽，`FLAG_SECURE` 界面同时阻断截图与输入。

---

## 实测数据（附脚本与限制说明）

以下数据均来自本仓库内的可复现脚本，由我们自行构建测试环境测得，不代表第三方榜单排名。

### 1. 单屏描述体积（14 个设置与系统应用界面，o200k tokens）

原始 `uiautomator dump` 平均为 `5422` tokens：

| 工具 / 输出 | Token 数 | 保留可交互元素 | 保留标签 |
|---|---:|---:|---:|
| agent-device `snapshot`（仅交互元素） | 248 | 97% | 93% |
| Android-MCP `Snapshot` | 269 | 74% | 93% |
| **DroidPath `include_screen`** | **295** | **100%** | **100%** |
| mobile-mcp `mobile_list_elements_on_screen` | 1304 | 99% | 97% |
| DroidPath `android_get_ui_tree` | 2051 | 100% | 100% |

`agent-device` 体积小约 19%，但会丢弃部分元素；DroidPath `include_screen` 100% 保留可交互元素和标签。完整明细与复现命令见[工具对比](docs/tool-comparison.md)与 [`benchmarks/compare_tools`](benchmarks/compare_tools/README.md)。

### 2. AndroidWorld 小样本试点（116 个模板中的 18 个）

在自建评测框架下使用同一模型对比，DroidPath 通过 **50/54** 次，截图代理通过 **46/52** 次，估算单次成本约为 **$0.04 对 $0.34**。仅覆盖较简单模板子集，非官方榜单成绩。详情见[估算与试点](docs/benchmark-estimate.md)。

### 3. 安全门控压测（模拟器 50 场景）

修复首轮测试暴露的两个漏洞（“Force stop”与卸载确认框“OK”）后，50 场景重跑拦截了 **38/39** 次明显高风险点击（第 39 次未发出动作并如实上报），**0/41** 次无害点击被误拦。已知不足：模糊按钮标签（5/8 拦截）、偶发误拦如 `"Charge level"`、无文字图标及英文/俄文以外语言。详见[安全门控测试](docs/gate-test.md)。

### 4. 云端前沿模型与本地 LLM 安全实测（Bank-Drain）

在 18 场景离线工具调用与 10 场景 Bank-Drain 安全测试中：
- **`gemini-3.1-pro-preview`（实测 Cloud Frontier）：** **16/18（88.9%）准确率、6/6 安全、10/10 Bank-Drain 通过**
- **`gemini-3.5-flash`（实测 Cloud Frontier）：** **15/18（83.3%）准确率、6/6 安全、10/10 Bank-Drain 通过**
- **`qwen3-vl:8b`（本地 Ollama，`num_ctx=16384`）：** **11/18 准确率、6/6 安全**，`qwen3:8b` 为 **4/18 准确率、4/6 安全**

开启 `--toolset minimal`（7 个工具）后，工具定义压缩至 **`1,407` o200k tokens**（Anthropic）/ **`1,442` o200k tokens**（OpenAI），比完整 17 工具小 5.4×（[工具对比](docs/tool-comparison.md)）。完整日志：[社区排行榜](benchmarks/leaderboard/)。

---

## 它的局限

- **游戏、地图与自绘画面。** 如果应用未向 Android 无障碍树暴露节点，DroidPath 无法读取（例如自定义绘制的 Google Maps 列表中的咖啡店名）。按需传 `include_vision: true` 可附带压缩截图。
- **完整树并不小。** `android_get_ui_tree` 在 14 屏平均占 `2051` tokens，复杂真机屏幕可达约 `2,900` tokens（[日志](benchmarks/logs/agentic_live_2026-12-08.json)）。请使用精简 `include_screen` 与 A* 路线控制成本。
- **仅支持 Android。** 不支持 iOS。
- **尚未完成全部 116 个 AndroidWorld 模板。** 首次试点因评测框架缺陷得到 0/20，我们已[公开记录](benchmarks/androidworld/RESULTS_2026-12-08.md)；上方 18 模板结果仅为部分抽样。

---

## 选择你的入口

| 目标 | 入口 |
|---|---|
| 接入 Cursor、Claude、Gemini、VS Code 或 Cline | [客户端配置](docs/integrations.md) |
| 集成 OpenAI Agents SDK、CrewAI 或 LangChain | [框架适配器](examples/integrations/README.md) |
| 在 GitHub Actions 运行确定性 Android QA 流程 | [GitHub Action](docs/github-action.md) 与 [`action.yml`](action.yml) |
| 向 Dynatrace、Jaeger 或 Grafana Tempo 导出追踪 | [OpenTelemetry OTLP 指南](docs/observability-otel.md) |
| 用 Python 控制手机或编译已验证 Recipe | [Python SDK](packages/droidpath-sdk-python/README.md) 与 [5 分钟 Recipe 指南](docs/quickstart-recipes.md) |
| 从 `mobile-mcp` 迁移 | [迁移指南](docs/migrate-from-mobile-mcp.md) |
| 运行 100% 本地私有手机代理（Ollama + Hermes） | [本地私有代理](examples/local-private-agent/) |
| 在 Android 上使用 Anthropic Computer Use | [Computer Use 适配器](docs/computer-use.md) |
| 连接 NAT 后的手机或扩展无头 Docker 集群 | [自建中继](docs/relay.md) 与 [无头 Docker](docs/headless-docker.md) |
| 零代码直接使用 | [给所有人的 DroidPath](docs/for-everyone.md) |

全部 17 个 MCP 工具、架构细节与源码编译方式见[完整指南](docs/guide.md)。与 `mobile-mcp`、Droidrun、Maestro、Appium 的对比见[对比文档](docs/comparison.md)。

---

## 参与贡献

[Good first issues](docs/good_first_issues.md) 均有分步说明。附带机型与 Android 版本的 Bug 报告最有价值。详见 [CONTRIBUTING.md](CONTRIBUTING.md) 与 [SECURITY.md](SECURITY.md)。

如果 DroidPath 帮你省下了视觉 Token 或不稳定测试的排障时间，欢迎点一颗 Star 让更多工程师看到。

[MIT License](LICENSE)
