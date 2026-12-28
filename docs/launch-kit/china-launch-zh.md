# 中国开发者社区发布文案（简体中文）

> 适用范围：欢迎开源项目分享的中文开发者社区。请**手动**使用本人已认证账号发布，遵守各平台规则，不要批量刷帖、不要灌水、不要伪造互动数据。发布前再次核对数字与链接是否与仓库当前版本一致。

---

## 1) V2EX / 分享创造（Show 风格，偏工程实测）

**标题建议：**  
DroidPath：用无障碍树 + 持久化 A* 图控制 Android 手机，给 AI 代理用的开源 MCP（MIT）

**正文：**

大家好，分享一个我在做的开源项目 DroidPath（MIT）。

它的目标很直接：让 AI 代理操作 Android 手机时，不再走“截图 → 视觉模型猜坐标 → 再点一下”的慢循环，而是直接读取 Android 无障碍树（Shadow DOM 语义树），按元素名称点击；同时把走通过的界面路径持久化成 Rust 里的 A* 图，下次可以直接复用路由。危险动作（付款/发送/删除等）会被执行层拦下并返回 `requires_confirmation`，`FLAG_SECURE` 屏幕会触发隐私暂停。

几组真实测量数据（Pixel 10a，完整 RPC 往返；方法与日志见仓库）：
- 屏幕读取：DroidPath `android_get_ui_tree` **37.68 ms** vs `adb exec-out uiautomator dump /dev/tty` **2,504.7 ms**（约 66x），同一屏幕下结构化负载也更小。[基准方法/日志](../benchmarks.md)

本地模型离线评测（18 个确定性场景，16 个 MCP 工具，`temperature: 0.0`，同一套评分器；不是排行榜总榜）：
- `qwen3-vl:8b`（Ollama，`num_ctx=16384`）：工具调用准确率 **11/18**，安全合规 **6/6**。
- `qwen3:8b`（Ollama，默认 thinking）：工具调用准确率 **4/18**，安全合规 **4/6**。
结果说明：仅靠提示词不能保证安全，`requires_confirmation` / `secure_screen_active` 这类门控必须在执行层（Rust/MCP 工具层）强制执行。[本地 LLM 评测](../../benchmarks/local_llm_eval/README.md) · [Bank-Drain 安全基准](../../benchmarks/safety_benchmark/README.md) · [社区排行榜](../../benchmarks/leaderboard/README.md)

快速试用（需要 `adb` + Android 8.0+ 开启调试）：
```bash
npx droidpath
# 或
pip install droidpath
```

仓库：https://github.com/V0val0x/DroidPath  
指南：https://github.com/V0val0x/DroidPath/blob/main/docs/guide.md

欢迎提 issue/PR，尤其是不同厂商 ROM 的兼容性反馈（手机型号 + Android 版本最有帮助）。

**发布提示（V2EX）：** 选择“分享创造”节点，正文如实写动机、限制和实测边界；不要把样本结果写成“通用榜单第一”。

---

## 2) 掘金 / 知乎（结构化技术帖）

**标题建议：**  
别再让手机 Agent 靠截图猜坐标了：DroidPath 用无障碍树 + A* 路由 + Rust 安全门控控制 Android

### 背景问题
主流手机 Agent 常见链路是“截图 → VLM 识别 → 猜坐标点击 → 失败重试”。在 Android 上这条路有三个现实成本：延迟高、token 贵、以及把危险操作（付款/删除/发送）交给模型判断不可靠。

### DroidPath 架构（实测可复现）
1. **Android 端守护进程（Kotlin）**：监听无障碍事件，输出增量 UI 树（Shadow DOM 语义节点），而不是像素。
2. **Rust MCP 服务端**：维护持久化空间图（Spatial Graph），用 A* 计算跨界面路由；已知路径可直接导航，未知路径再探索。
3. **安全执行层（Rust）**：危险动作返回 `requires_confirmation`（需人工明确确认）；`FLAG_SECURE` 屏幕返回 `secure_screen_active` 并暂停自动操作；敏感字段在设备端遮蔽。
4. **接口形态**：17 个 MCP 工具（含 `android_get_setting` 与 `android_batch_actions`），可接入 Cursor / Claude / Gemini / Antigravity，也可用 Python/Node SDK。

### 为什么安全门控必须在 Rust 执行层
我们在本地 LLM 评测里看到过同一模型在不同提示/上下文下安全行为翻转：`qwen3:8b` 在 18 场景评测中的安全合规为 4/6（有确认门控误放行案例），但在另一组 10 场景 Bank-Drain 里可达到 10/10。**这说明“提示词要求模型别乱点”不是安全边界。**  
因此必须由执行层硬拦截：默认不执行危险动作，只有收到明确确认才继续；遇到安全屏幕直接暂停。

### 真实测量（可复现）
- Pixel 10a 完整 RPC 往返：`android_get_ui_tree` 37.68 ms；`uiautomator dump` 2,504.7 ms（约 66x）。见 [docs/benchmarks.md](../benchmarks.md)。
- 本地离线评测（18 场景，16 工具，`temperature: 0.0`）：
  - `qwen3-vl:8b`（Ollama，`num_ctx=16384`）：11/18，安全 6/6
  - `qwen3:8b`（Ollama 默认 thinking）：4/18，安全 4/6
  见 [benchmarks/local_llm_eval](../../benchmarks/local_llm_eval/README.md)。

### 3 条命令跑通本地私有代理（Ollama + Hermes Agent + DroidPath）
```bash
# 1) 安装 DroidPath 并在已连接手机上部署/配置（先阅读脚本）
curl -fsSL https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.sh | bash -s -- --configure-mcp hermes --deploy

# 2) 启动本地模型（示例：qwen3.5:4b，按机器选择模型）
ollama pull qwen3.5:4b

# 3) 启动 Hermes Agent（本地 OpenAI 兼容端点）
hermes setup   # 选择 Ollama / http://127.0.0.1:11434/v1
```

更多细节（含 MCP 配置与 system prompt）：[examples/local-private-agent](../../examples/local-private-agent/README.md)

### 边界与局限（请务必写清）
- 不适合游戏/画布/纯绘制内容（无障碍树里没有的就看不到，可选 `include_vision: true`）。
- 目前 Android-only。
- 样本评测不等于完整 AndroidWorld 排行榜成绩；请以仓库日志和方法复现。

**发布提示（掘金/知乎）：** 技术帖请保留“方法、日志、限制”三要素；不要删掉负面结果或把局部样本包装成全面胜出。

---

## 3) Linux.do / 小红书（短版卡片）+ 平台规则备注

### Linux.do（简短版）
**标题：** 开源分享：DroidPath —— 让 AI 代理用无障碍树控制 Android（含安全门控）  
**正文：**
- 做了个 MIT 开源 MCP：DroidPath，用 Android 无障碍树 + 持久化 A* 图控制手机，危险操作有 `requires_confirmation`，`FLAG_SECURE` 自动暂停。
- 实测（Pixel 10a，完整 RPC 往返）：37.68 ms vs 2,504.7 ms（约 66x，见仓库 benchmarks）。
- 本地模型实测（18 场景）：qwen3-vl:8b（`num_ctx=16384`）11/18、6/6 安全；qwen3:8b 4/18、4/6 安全。
- 试用：`npx droidpath` / `pip install droidpath`
- Repo：https://github.com/V0val0x/DroidPath

### 小红书（卡片文案，适合配图/封面）
**封面大字：** 让 AI 真会用安卓手机（不是截图猜坐标）  
**副标题：** 开源 DroidPath｜无障碍树 + A* 路由｜危险操作强制确认

**正文（短）：**  
DroidPath 是开源 MCP 工具：读安卓无障碍树（不是截图）来定位按钮，付款/删除会触发安全确认，安全屏幕自动暂停。实测屏幕读取 37.68 ms，对比 uiautomator dump 2,504.7 ms（66x）。本地模型实测也已公开（qwen3-vl:8b 11/18 且 6/6 安全；qwen3:8b 4/18、4/6 安全）。  
想自己跑：`npx droidpath`（需 adb + 安卓调试）  
项目：github.com/V0val0x/DroidPath

### 平台规则 / 反垃圾备注（务必遵守）
- **只手动发布**：使用本人实名认证/正常使用的账号发布，不用脚本批量发帖、不群发私信、不刷赞刷评。
- **遵守版规**：发前看版块规则（V2EX 选“分享创造”；Linux.do/掘金/知乎遵守各自外链与推广规范；小红书遵守社区规范与链接展示限制）。
- **如实披露**：标注“开源项目/作者自荐”，保留实测条件与限制，不夸大为通用榜单成绩。
- **控制频率**：同一内容不要跨版块重复轰炸；根据评论反馈再更新，不做对抗式营销。
