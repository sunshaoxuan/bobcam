# BobCam for macOS

## 下载包与设备

首次安装请双击与本机架构一致的 .pkg，目标是当前用户的 ~/Applications/BobCam.app。若之前手动放在 /Applications，请退出旧版并确认打开的是新位置。ZIP 也可用 Finder 解压后放到 ~/Applications，保留 BobCam.app 原名。在“关于本机”查看芯片或处理器。两版均以 macOS 14 为最低目标系统，包含本地 Python、Qt、FFmpeg、换脸模型和变调库。当前为交叉构建测试版，未进行 Developer ID 签名或 Apple 公证，尚未在 Mac 实机验收。若系统阻止启动，请使用可信、经过签名的构建，不建议关闭系统安全设置。

| 架构 | 适用机器 | AI 变声 |
| --- | --- | --- |
| arm64 | Apple M 系列 | VCClient 3.0.2 服务，优先 Metal。包含仅限 VCClient 使用的 JVNV_F1。 |
| x86_64 | Intel Mac | 直接调用 VCClient 3.0.2 的原生 CPU 核心，要求 AVX2、FMA、F16C。需自行导入授权 RVC v2 的 ContentVec 模型。 |

两版均支持普通变调，换脸优先尝试 Core ML，缺少该提供程序时使用 CPU。没有达到实时帧率时建议先用 720p。默认输入为测试画面和测试音。选择真实设备并开始后才请求摄像头或麦克风权限。拒绝后可在“系统设置 > 隐私与安全性”中调整。虚拟摄像头依赖另行安装的兼容驱动。

- 录制目录为 `~/Movies/BobCam`。
- 日志、用户音色数据和自检结果位于 `~/Library/Application Support/BobCam`。Intel 版本直接读取选择的 .pth 文件。
- 本地视频只取画面，声音单独选择。漏检时输出原画。仅使用获授权的素材并遵守模型许可。

## 从源码构建

在项目根目录使用 Python 3.11、uv、Git、curl 和 Pillow。以下步骤可以在 Windows PowerShell 交叉构建，依赖目录和编译缓存均位于 .tmp/mac。模型放置参见 BobCam_zh.md。两个架构都需要 det_10g.onnx、w600k_r50.onnx、inswapper_128_fp16.onnx、hubert_base.pt 和 rmvpe.pt。Apple 芯片版另需 JVNV_F1.pth。准备干净的构建目录，避免复用其他 Python 或架构的依赖。

```powershell
uv venv --python 3.11 .venv
uv pip install pillow
uv pip install --target .tmp/mac/compiler ziglang==0.13.0 macholib
git clone https://github.com/Signalsmith-Audio/signalsmith-stretch.git .tmp/mac/stretch
git -C .tmp/mac/stretch checkout 88061fd4eda56a2353c5d65c74aa3f4ccf76f9da
git clone https://github.com/Signalsmith-Audio/linear.git .tmp/mac/stretch/signalsmith-linear
git -C .tmp/mac/stretch/signalsmith-linear checkout 7bb1c8f36794d6980080ce817c91f8da8fe56a66
git clone --depth 1 --branch v.3.0.2 https://github.com/w-okada/voice-changer.git .tmp/mac/voice-src
.venv/Scripts/python.exe portable/build_mac.py arm64
.venv/Scripts/python.exe portable/build_mac.py x86_64
```

构建脚本按目标平台解析固定的 Python wheel 清单，核对 Python 运行时和官方变声服务的 SHA-256，并写入 ZIP 的 Unix 可执行权限。生成目录为 .tmp/mac/arm64 和 .tmp/mac/x86_64。包内包含受限模型，仅供本地非商业研究，不纳入 Git。

在 PowerShell 中逐包检查 ZIP、Mach-O 架构、最低系统要求和依赖名称。请在 Mac 上继续验证动态加载。

```powershell
$env:PYTHONPATH = "$PWD/.tmp/mac/compiler"
$version = (Get-Content VERSION).Trim()
foreach ($arch in "arm64","x86_64") {
    .venv/Scripts/python.exe portable/verify_mac.py ".tmp/mac/$arch/BobCam-$version-macOS-$arch.zip" $arch
    if ($LASTEXITCODE) { throw "检查失败 $arch" }
}
```

## Mac 验收

在已允许运行的测试机上启动应用并检查测试画面、音量表及停止操作。终端可运行以下自检：

```sh
~/Applications/BobCam.app/Contents/MacOS/BobCam --verify
```

查看用户数据目录中新建的 verify-* 子目录。核对 check.json 的版本、推理后端与路径、preview.png 以及 check.mp4 的音视频轨道。Intel 机可预先在用户数据目录放入已授权的 verify.pth。缺少该文件时自检会明确标记未测 AI 变声。另需在真机上确认授权、录制、实际口型同步、耳机监听、虚拟设备以及长时间运行。静态架构检查不能证明这些行为。

## 安装与自动更新

从 1.2.0 起，启动时后台检查签名清单，下载完整的对应架构 ZIP，正常退出后更新。请保持应用所在目录可写。把 update-url.txt 放到用户数据目录可指定 HTTPS 清单地址，写入 off 可关闭。安装包、更新发布和恢复方式见 [版本指南](versioning.md)。
