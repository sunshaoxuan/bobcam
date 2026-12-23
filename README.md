# BobCam

BobCam 是面向 Windows x64、Apple Silicon 和 Intel Mac 的本地实时换脸、变声与录制工具。它将 Deep-Live-Cam 的人脸融合、W-Okada VCClient 的 RVC 变声和 Signalsmith Stretch 的音调调节放在同一个中文桌面窗口内。

**当前版本**见 [VERSION](VERSION)，改动记录见 [CHANGELOG](CHANGELOG.md)。仓库仅提供源码、配置、测试和文档。Windows 与 macOS 程序、模型、录制文件与编译缓存均不随 Git 分发。

## 先看使用场景

| 需求 | 操作与限制 |
| --- | --- |
| 实时换脸 | 选择摄像头或本地视频，导入一张授权正脸照片。每帧只处理一张脸，漏检时会显示原画。 |
| 实时变声 | 选择麦克风和 RVC v2 音色，或只调节音高、增益。监听建议使用耳机。 |
| 录制 MP4 | 可选 720p 或 1080p。H.264 视频配 AAC 音轨，关闭声音输入则仅录画面。 |
| 向其他软件输出 | 使用已安装的兼容虚拟摄像头驱动及虚拟音频线。需在接收软件中校准同步。 |

本地视频只提供画面。应用默认使用测试图和 220 Hz 测试音，启动时不自动开启摄像头和麦克风。处理速度取决于模型、显卡与 CPU，录制时间轴为 30 FPS，缺帧会补帧。

## 快速开始

Mac 本机编译和签名见 [Mac 原生构建指南](docs/macos.md#在-mac-本机编译)。在已准备 Xcode、uv 和模型的 Mac 上，在项目根目录运行 `uv run portable/macos.py --verify`。

Mac 用户请先阅读 [macOS 使用与构建](docs/macos.md)，按芯片选择 arm64 或 x86_64 的 .pkg 测试安装包。当前 Mac 包尚未签名和公证，需实机验收。

1.2.0 起，Windows x64、Intel Mac 和 Apple Silicon 版启动时后台检查签名清单，下载完成后在正常退出时升级。旧版需手动安装一次。更新依赖已配置且已发布的 HTTPS 清单。地址、关闭选项和恢复流程见[自动更新](docs/versioning.md#自动更新)。

Windows 已有便携版时，完整解压到可写目录，保留同级的 `app` 目录，双击 `BobCam.exe`。先用「开始预览」检查测试图和电平，预览时可直接切换真实设备。使用「停止并保存」结束录制。

从源码运行时，请准备 Windows x64、Python 3.11、uv、Git 和含 ffprobe 的 FFmpeg。在 PowerShell 中执行：

```powershell
git clone https://github.com/sunshaoxuan/bobcam.git
Set-Location bobcam
uv venv --python 3.11 .venv
uv pip install --no-deps -r requirements-studio.txt
```

按[环境准备与构建指南](BobCam_zh.md#本机运行及重建)编译普通变调库，按需准备人脸和声音模型，然后执行 `.\BobCam.cmd`。首次加载部分音色可能联网获取共享权重。只使用自己拥有或已获明确授权的声音和肖像，并告知受众内容经过处理。

## 开发导航

- [使用、安装与便携版构建](BobCam_zh.md)
- [架构、音画同步与排障](docs/architecture.md)
- [版本号与发布检查](docs/versioning.md)
- [开发和测试流程](CONTRIBUTING.md)
- [代码来源及模型许可](docs/licenses.md)

BobCam 的应用代码位于 `studio/`，Windows 启动器和打包脚本位于 `portable/`，上游人脸处理代码位于 `modules/`。上游入口 `run.py`、`requirements.txt` 和 CUDA 启动脚本保留供参考，BobCam 使用 `requirements-studio.txt`。

## 许可

本项目基于 [Deep-Live-Cam](https://github.com/hacksider/Deep-Live-Cam)，沿用 [GNU AGPL v3](LICENSE)。模型及外部组件有独立许可。InsightFace 预训练权重存在非商业研究限制，请先核对授权再使用。
