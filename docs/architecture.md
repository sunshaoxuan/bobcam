# BobCam 架构与排障

## 运行路径

```mermaid
flowchart LR
    Camera[摄像头或视频] --> Face[检测与换脸]
    Face --> Preview[预览与虚拟摄像头]
    Face --> Queue[视频编码队列]
    Mic[麦克风或测试音] --> Audio[重采样与变声]
    Audio --> Monitor[监听或虚拟音频线]
    Audio --> PCM[单声道 PCM]
    Queue --> Mux[FFmpeg 封装 MP4]
    PCM --> Mux
```

| 入口 | 职责 |
| --- | --- |
| [studio/app.py](../studio/app.py) | PySide6 窗口、设备选择、参数和预览刷新 |
| [studio/media.py](../studio/media.py) | Session 管理工作线程与设备，Recorder 管理视频时间轴、音频与封装 |
| [studio/face.py](../studio/face.py) | 提取源人脸特征，逐帧检测一个目标，通过 InSwapper 和上游融合逻辑输出画面 |
| [studio/voice.py](../studio/voice.py) | 启动本机 VCClient，使用带临时令牌的 REST 控制及 WebSocket 音频流 |
| [studio/pitch.py](../studio/pitch.py) 和 [stretch.cpp](../studio/stretch.cpp) | 普通变调及无 F0 音色的音高处理 |
| [portable/launcher.c](../portable/launcher.c) | Windows GUI 入口，加载随包的 Python 3.11 与隔离路径 |
| [studio/portable.py](../studio/portable.py) | 调整便携录制目录、日志、自检与程序启动 |

Mac 入口、芯片差异、权限及用户目录参见 [macOS 文档](macos.md)。Intel Mac 通过原生 C API 变声，其他平台使用本机服务。

## 运行中切换

[设备与模型路由](../studio/routes.py)由视频、音频线程分别管理。界面只提交最新选择，设备打开或模型加载失败时保留原资源并通知界面。摄像头切换先检查首帧，音频设备使用 40 ms 采集块，RVC 每四块处理一次。模型在后台加载，切换期间仍使用原模型。手动刷新设备列表时保留当前选择。设备切换或模型预热期间可能出现短暂停顿。当前 MP4 的大小固定，虚拟摄像头按开启时协商的尺寸输出。

## 同步机制

使用单调时钟记录采集时刻。视频编码队列上限为四帧，过载时优先保持预览响应。录制器按 30 FPS 时间轴重复前帧以补足间隔。模型运算速度以界面显示为准。

音频重采样到 48 kHz 单声道。当前 AI 模式每块 160 ms，普通模式每块 40 ms。这是处理块长度，实际延迟还包含硬件缓冲、推理和算法延迟。停止时处理队列内已有输入并排出算法缓冲。录制时逐块应用用户延迟和算法延迟，时间跳变处填静音或裁剪重叠样本，最后使用 FFmpeg 封装。监听和虚拟设备的延迟需单独测量。

## 故障定位

| 现象 | 优先检查 |
| --- | --- |
| 打不开窗口 | 便携目录是否完整、可写，查看 BobCam.log。源码版从终端启动查看异常。 |
| 只有测试图或原画 | 检查摄像头权限和设备占用，确认选择人脸照片且能检测到人脸。 |
| 能看到电平但听不到 | 监听默认关闭。选择耳机，确认音量、输入和虚拟线方向。 |
| 变声模型无法加载 | 确认 RVC v2 模型、VCClient 路径、HuBERT 和 RMVPE 下载及模型授权。 |
| 录制卡顿或静音 | 先选 720p，检查丢块提示、磁盘可用空间和 FFmpeg。对持续测试音解码检查中段及片尾。 |

用户导入的模型、设置、录制与日志均留在本地。便携版备份时要单独保留 recordings 和 app/models/voice/data。不要把它们放入工单或源码仓库。
