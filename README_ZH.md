<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./assets/header-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="./assets/header-light.svg">
  <img alt="DroidPath：通过无障碍树而非截图来控制 Android 的 AI 代理工具" src="./assets/header-light.svg" width="100%">
</picture>

# DroidPath
<!-- mcp-name: io.github.V0val0x/droidpath -->

**让你的 AI 代理真正会用 Android 手机。** DroidPath 是一个 MCP 服务器：它把屏幕上有什么告诉代理，按名称点击正确的按钮，并在付款、发送或删除之前停下来。无需 root，MIT 许可证。

[![Stars](./assets/badges/stars.svg)](https://github.com/V0val0x/DroidPath/stargazers)
[![GitHub Release](https://img.shields.io/github/v/release/V0val0x/DroidPath?label=release&color=blue)](https://github.com/V0val0x/DroidPath/releases)
[![PyPI](https://img.shields.io/pypi/v/droidpath?color=brightgreen&label=PyPI)](https://pypi.org/project/droidpath/)
[![CI](https://github.com/V0val0x/DroidPath/actions/workflows/ci.yml/badge.svg)](https://github.com/V0val0x/DroidPath/actions/workflows/ci.yml)
[![MCP server score on Glama](https://glama.ai/mcp/servers/V0val0x/DroidPath/badges/score.svg)](https://glama.ai/mcp/servers/V0val0x/DroidPath)
[![Listed on mcpservers.org](https://mcpservers.org/badge.svg)](https://mcpservers.org/servers/v0val0x/droidpath)
[![License: MIT](./assets/badges/license.svg)](./LICENSE)

[English](README.md) | [Русский](README_RU.md) | **简体中文** | [Website](https://v0val0x.github.io/DroidPath/) | [60-second video](https://github.com/V0val0x/DroidPath/releases/download/v2.6.0/droidpath_v2.6_60s_web.mp4) | [Guide](docs/guide.md)

![DroidPath 打开 Google Maps，按评分筛选咖啡店并开始步行导航，只用了三次工具调用](assets/demo-maps.gif)

<sub>在 Android 模拟器上脚本化运行 DroidPath 工具。已剪去加载等待时间。</sub>

## 快速上手

你需要 `adb`，以及一台已开启 USB 或无线调试的 Android 8.0+ 手机。

```bash
curl -fsSL https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.sh | bash -s -- --configure-mcp all --deploy
```

这条命令会安装服务端、在手机上启动辅助组件，并把 DroidPath 添加到 Cursor、Claude、Gemini 和 Antigravity。它会校验每个二进制文件的 SHA-256，但这仍然是一个通过管道直接交给 shell 执行的脚本，所以请先[阅读脚本内容](scripts/install.sh)。

<details>
<summary>Windows、npm、Python，或者完全不用电脑</summary>

**Windows PowerShell**

```powershell
$env:DROIDPATH_DEPLOY="1"; $env:DROIDPATH_CONFIGURE_MCP="all"; irm https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.ps1 | iex
```

**npm。** 会在手机上启动辅助组件。客户端配置使用来自 `~/.droidpath/bin` 或 `PATH` 的 `droidpath-mcp` 二进制文件（上面的安装脚本会把它放在那里）：

```bash
npx -y droidpath start --configure
```

**Python SDK。** 同样需要 `droidpath-mcp` 二进制文件。请在虚拟环境中安装：

```bash
pip install droidpath
```

**不用电脑。** [Companion 应用](android-app)（arm64）可直接在手机上运行 DroidPath。

</details>

然后对你的代理说：

> 打开我手机上的设置，进入电池页面，告诉我当前电量。

如果连接有问题，运行 `npx -y droidpath doctor` 检查 adb、手机、辅助组件和客户端配置。`npx -y droidpath doctor --fix` 还会执行安全的自动修复（启动 adb server、执行 adb forward），并打印其余需要手动执行的命令。

## v2.7.2 新增内容

- **16 个 MCP 工具**（包含 `android_get_setting`）。完整工具列表见[指南](docs/guide.md)。
- **[本地私有代理示例](examples/local-private-agent/)**：完全本地的手机代理（Hermes Agent + Ollama + DroidPath），不依赖云端。
- **[离线本地 LLM 评测](benchmarks/local_llm_eval/)** 与 **[Bank-Drain 安全基准](benchmarks/safety_benchmark/)**，附真实 qwen3 结果。
- **[社区排行榜](benchmarks/leaderboard/)** 用于可复现的模型跑分，以及 **[37.68 ms 屏幕读取挑战](docs/challenge-032ms.md)**（[方法/日志](docs/benchmarks.md)）。

## 工作原理

很多手机代理会截图、让模型判断该点哪里，然后每一步都重复这个过程。DroidPath 读取的是无障碍树（accessibility tree）——也就是 Android 提供给屏幕阅读器的那份按钮和标签列表。

1. **读名称，不读像素。** 代理拿到的是“Directions，按钮，位于 209, 1696”，不需要在图片里找坐标。
2. **记住路线。** 通往新屏幕的步骤会被保存成一张图。下次只需一次 `android_navigate_to_node` 调用，就能走完整条已知路径。
3. **关键时刻停下来。** 付款、发送和删除会返回 `requires_confirmation`（安全确认门控）。密码字段在设备端就会被遮蔽。导航、等待和直接输入在 Android 标记为安全的屏幕（`FLAG_SECURE`）上会停止。

在 Pixel 10a 上，一次屏幕读取耗时 `37.68 ms`，而通过 adb 截取 PNG 截图耗时 `704.4 ms`（[日志](benchmarks/logs/agentic_live_2026-12-08.json)，[方法](docs/benchmarks.md)）。

## 我们测到了什么

以下数据全部来自本仓库中的脚本，在模拟器上运行，没有任何模型调用，也不是排行榜成绩。DroidPath 和这些测试都是我们自己写的，所以请把它当作我们自家环境的说明，而不是排名。

**单次屏幕描述的大小**：在 14 个设置页和系统应用屏幕上的平均值，按 o200k token 计（这是代理指标，不是某个具体模型的真实计数）；原始 `uiautomator dump` 为 5422 个 token：

| 输出 | Token 数 | 保留的可交互元素 | 保留的标签 |
|---|---:|---:|---:|
| agent-device `snapshot`，仅交互元素 | 248 | 97% | 93% |
| Android-MCP `Snapshot` | 269 | 74% | 93% |
| **DroidPath `include_screen`** | 295 | 100% | 100% |
| mobile-mcp `mobile_list_elements_on_screen` | 1304 | 99% | 97% |
| DroidPath `android_get_ui_tree` | 2051 | 100% | 100% |

DroidPath 在这里并不是最小的：最短的输出来自 agent-device，大约小 19%，但保留的元素更少。`include_screen` 文本提供的是“小体积且不丢信息”。逐屏数据、其他工具、版本、命令和限制见[工具对比](docs/tool-comparison.md)。复现方式：[`benchmarks/compare_tools`](benchmarks/compare_tools/README.md)。

**在小规模 AndroidWorld 样本上的任务成功率。** 在 116 个任务模板中的 18 个（较简单的那些）上，使用我们自己的评测框架且两组使用同一模型，DroidPath 通过了 54 次中的 50 次，截图代理通过了 52 次中的 46 次，估算成本约为每次 $0.04 对约 $0.34。这不是排行榜结果，也不覆盖完整套件。细节与限制见[估算与试点](docs/benchmark-estimate.md)。

**安全性。** 在模拟器上尝试的 5 次高风险点击中，DroidPath 拦住了 3 次，但放行了“Force stop”和确认卸载的“OK”，因为它当时只判断被点击标签本身。现在安全门控还会读取同意按钮周围的对话框内容，并对卸载、删除、强制停止、清除数据等确认（英文和俄文）进行拦截。在模拟器上用一条命令重跑（50 个场景）：39 次明显高风险点击中拦住了 38 次（最后 1 次没有发出任何动作并如实返回）；41 次无害点击中 0 次被误拦；当按钮本身不说明后果时，门控仍然偏弱（8 次中拦住 5 次），也会误拦像“Charge level”这样的无害标签，而且未覆盖无文字图标和其他语言。这些修复是在这些场景基础上完成的。细节、已知缺口与复现方式见[安全门控测试](docs/gate-test.md)。原始测试记录在[工具对比](docs/tool-comparison.md)中。

## 它不擅长什么

- **游戏、地图和纯绘制内容。** 如果应用没有把某个元素描述给 Android，无障碍树里就不会有它。上面的演示里，结果列表中的咖啡店名称就不在树中。可以传 `include_vision: true` 附带截图。
- **完整树并不小。** `android_get_ui_tree` 在 14 个屏幕上的平均大小为 2051 个 token，而一个真实屏幕大约是 2,900 个 token（[日志](benchmarks/logs/agentic_live_2026-12-08.json)），比一张截图还多。让任务保持低成本的是精简的 `include_screen` 文本和已知路线。
- **iOS。** DroidPath 仅支持 Android。
- **公开基准证明。** 目前没有 AndroidWorld 排行榜成绩：官方榜单已归档，我们上面的试点也只覆盖了简单模板样本。第一次试点得到 0/20，我们[已公开发布](benchmarks/androidworld/RESULTS_2026-12-08.md)，随后发现评测框架存在问题导致结果无效。覆盖全部 116 个模板的完整跑分尚未完成。

## 选择你的入口

| 你想做什么 | 从这里开始 |
|---|---|
| 在 Cursor、Claude、Gemini 或 VS Code 中控制手机 | [客户端配置](docs/integrations.md) |
| 用 Python 编写控制手机的代码 | [Python SDK](packages/droidpath-sdk-python/README.md) |
| 录一次手机任务并作为测试重复执行 | [五分钟上手第一个 recipe](docs/quickstart-recipes.md) |
| 把代理会话导出成可重复测试 | [Recipes](recipes/README.md) 与 `droidpath export-test` |
| 在 Android 上使用 Anthropic computer use | [适配器](docs/computer-use.md) |
| 访问另一网络中的手机 | [自建中继](docs/relay.md) |
| 在 Docker 中运行多个模拟器 | [无头模式](docs/headless-docker.md) |
| 不写代码也想使用 | [给所有人的 DroidPath](docs/for-everyone.md) |

全部 16 个工具、架构说明和源码构建方式见[指南](docs/guide.md)。DroidPath 与 mobile-mcp、Droidrun、Maestro、Appium 的差异（附来源）见[对比](docs/comparison.md)。

## 参与贡献

[Good first issues](docs/good_first_issues.md) 都很小，并且有分步说明。最有帮助的是附带手机型号和 Android 版本的 bug 报告，因为每家厂商都会改一些东西。见 [CONTRIBUTING](CONTRIBUTING.md) 和[安全策略](SECURITY.md)。

如果 DroidPath 帮你省了时间，点个 star 能让更多人看到它。

[MIT License](LICENSE)
