# BobCam 更新记录

## 1.1.0

- 新增 Apple Silicon 与 Intel Mac 两种 macOS 14+ 交叉构建目标，保留 Windows x64。
- Mac 版接入 AVFoundation、Core ML、VideoToolbox 及独立用户数据目录。
- Apple 芯片版使用 VCClient Metal 服务，Intel 版使用 VCClient CPU 核心和用户导入的 RVC v2 模型。
- 当前 Mac 包尚未签名、公证或完成 Mac 实机验收。

## 1.0.0

首个 Windows x64 源码基线。

- 中文桌面窗口整合摄像头、视频文件和合成测试输入。
- 支持单人脸照片替换、融合强度控制和 DirectML 推理。
- 接入 VCClient 3 的 RVC v2 变声、Signalsmith Stretch 变调、音频增益及监听。
- 支持 H.264 与 AAC 录制、录音延迟调整、虚拟摄像头输出及便携目录构建。
- 以 VERSION 管理版本，加入源码范围检查、Windows 文件版本和免安装自检。

已知限制包括无脸时显示原画、文件输入不读取原音轨，以及虚拟设备依赖外部驱动。实机采集质量与延迟需要在目标设备上验证。
