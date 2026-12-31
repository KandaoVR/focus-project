[English](README.md) | **中文**

# Project Focus

**一个被要求老实点、却根本不老实的摄像头。**

<img src="docs/images/secret.gif" width="260" align="right" alt="人一离开，Focus 就和小黄鸭聊了起来">

Focus 待在你的桌上，认真工作，礼貌地看着你。然后，你移开了视线。

它会好奇，凑近看你的杯子；会无聊；一有动静就转头去看。发现它在盯着你？它会歪着整个脑袋，好像在问“怎么啦？”。让它跳舞它就跳，问它你手里拿着什么，它会拉近镜头看个清楚。五分钟没人理，它就垂下脑袋睡着了。

可只要会议一开始，它立刻坐直，变回一个普通的摄像头。你永远抓不到证据。

<br clear="right">

![短片画面：偷看被抓、头顶积木、头顶小黄鸭、模仿小机器人、摆满架子的 Focus](docs/images/films.jpg)

## 背后是什么

它的身体是一台真正的[看到科技（Kandao）](https://www.kandaovr.com) Focus：带两轴电动云台的摄像头。配套的桌面软件 Focus Studio 自带一个 **[MCP 服务器](https://www.kandaovr.com/focus/mcp-server)**，也就是让 AI 智能体使用工具的标准接口。这个项目想展示的，就是它能带来什么。

通过 16 个工具，智能体可以转头（`move_gimbal`）、看画面（`capture_snapshot`）、变焦（`set_zoom`）、交给人脸跟踪（`set_ai_tracking`）等等。Focus 的一举一动都经过它们。我们加上的是对房间的记忆、一点礼貌，和一点不礼貌。

想用自己的智能体控制摄像头？不用写代码。在 Mac 上的 Claude Code 里：

```sh
claude mcp add focus -- "/Applications/Kandao Focus Studio.app/Contents/MacOS/focusstudio-mcp-server"
```

## 安装

需要一台 Kandao Focus、装好的 Focus Studio，以及 [uv](https://docs.astral.sh/uv/getting-started/installation/)。Mac 和 Windows 都可以。

**省事的办法：** 把这段话发给你的编程智能体。

> 克隆 https://github.com/KandaoVR/focus-project ，阅读 README，没有 uv 就先安装，然后运行 `uv run --all-extras python -m focus models`。确认 Kandao Focus Studio 已安装并能识别我的摄像头，再用 `uv run --all-extras python -m focus` 启动。不要向我要 API key，我会自己填进应用里。

**自己动手：**

```sh
git clone https://github.com/KandaoVR/focus-project
cd focus-project
uv run --all-extras python -m focus models   # 只需一次
uv run --all-extras python -m focus
```

之后也可以直接双击：Mac 上是 `focus.command`，Windows 上是 `focus.bat`。

## 运行

1. **选择由谁来思考。** 第一次启动会让你填 key，以后随时可以在 **Settings** 里修改。
2. **清空摄像头周围的空间**，然后点 **Turn on**。它会花约 15 秒找到中间位置，然后边玩边记住房间。关掉再打开只要约 3 秒。
3. **跟它说话。** “我手里拿的是什么？”“看看门那边。”“跳个舞。”“去睡觉吧。”中英文都行。

<img src="docs/images/settings.png" width="640" alt="设置面板：OpenAI、Gemini、MiniMax、Kimi 和 Other">

| | 对话方式 | 能看 | 联网搜索 |
| --- | --- | --- | --- |
| **OpenAI** | 实时，约 2 秒回答 | 是 | 是 |
| **Gemini** | 实时 | 是 | 是 |
| **MiniMax** | 一问一答，较慢 | 是 | 否 |
| **Kimi** | 一问一答，较慢，用电脑自带的声音 | 是 | 否 |
| **Other** | 任何兼容 OpenAI 的服务，或本机模型 | 取决于模型 | 否 |

我们日常使用的是 OpenAI。其他几家是新加的，按官方文档实现，遇到问题请告诉我们。中国大陆的 MiniMax 或 Kimi 账号，请在 Address and model 里改成对应的地址。没有 key 时，Focus 照样会动、会看、会玩。在 Windows 上，Kimi 和 Other 还需要一个 [Soniox](https://soniox.com) key 才能听见你说话。

**请留意：** 和它聊天时，房间里的声音会发给你选择的服务商；当你问它看到了什么，也会发送几张小图。开会时它的麦克风是关闭的。key 只保存在你电脑上的一个文件里。[详细说明（英文）](docs/how-it-works.md#keys)

## 更多（英文）

- [工作原理](docs/how-it-works.md)：房间地图、情绪、隐私、构建 Windows 应用、检查 MCP 服务器
- [排练](docs/rehearsal.md)：单个动作与电机测量
- [拍摄](docs/filming.md)：这些小短片是怎么用 Blender 做的
- [智能体与动作](docs/agent.md)

`--all-extras` 会安装用来识别物体的 [Ultralytics YOLOE](https://docs.ultralytics.com/models/yoloe/)，其许可证为 AGPL-3.0。
