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

## 在 Mac 本机编译

在 macOS 14 或更高版本上准备 Xcode、命令行工具、Git、curl 和 [uv](https://docs.astral.sh/uv/)。请从原生终端运行，Apple Silicon 请避免 Rosetta。首次使用先在 Xcode 完成许可与组件配置。

```sh
git clone --branch main https://github.com/sunshaoxuan/bobcam.git
cd bobcam
uv run portable/macos.py --verify
```

已有仓库时在仓库根目录更新到 main 后执行最后一行即可。脚本根据本机架构选择依赖和编译器，使用 Xcode clang 编译启动器、变调库及 Intel 变声核心，下载固定版本的依赖，执行包检查和应用自检，再由 pkgbuild、productbuild 生成当前用户安装包。首次联网构建需要数 GB 可用空间。自检不会采集真实声音和画面。输出在 `dist/<版本>/<架构>/test-*/`，中间目录在 `.tmp/mac`。构建不会替换已安装的 BobCam。

模型按顺序从仓库 models、`~/Applications/BobCam.app/Contents/Resources/models`、`/Applications/BobCam.app/Contents/Resources/models` 查找。只使用第一个包含全部必要文件的目录。可通过 `--models "/path/to/models"` 指定其他目录。仅复制下文列出的权重，旧版 Python、动态库、用户录音和密钥均不会从安装目录复制。只使用来源可信且已获授权的权重。

## Developer ID 签名与公证

分发前按 [Apple 公证要求](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution) 配置签名。钥匙串需同时包含 Developer ID Application、Developer ID Installer 证书及对应私钥。将以下两个证书名替换成钥匙串中的完整名称。更新清单的 Ed25519 私钥与这两个身份相互独立，Mac 编译、签名和公证均不需要更新私钥。

```sh
export BOBCAM_APPLICATION_ID='Developer ID Application: Your Name (TEAMID)'
export BOBCAM_INSTALLER_ID='Developer ID Installer: Your Name (TEAMID)'
uv run portable/macos.py --verify --sign
```

先签内层库、Qt 框架和可执行文件，再签 BobCam.app。启用 Hardened Runtime、安全时间戳、摄像头和音频输入权限，保留系统库验证。若签名或自检失败会停止。已签名目录为 `dist/<版本>/<架构>/signed-*/`，只有 app 与 pkg 的公证请求均被 Apple 接受并通过装订与评估才可作为公证版使用。

确认允许将包含模型的应用及安装包提交给 Apple 后，在本机交互式保存公证凭据，已有配置时跳过第一行。请勿把口令写进仓库。

```sh
xcrun notarytool store-credentials BobCamNotary
uv run portable/macos.py --verify --sign --notary-profile BobCamNotary
```

仅指定 `--notary-profile` 时会把应用归档和安装包提交至 Apple，不会发布到 GitHub。若公证被拒，可用 `xcrun notarytool log 提交编号 --keychain-profile BobCamNotary` 查看原因。交付前在目标机检查实际安装、启动、麦克风与摄像头授权、实时切换和录制。1.2.0 客户端应先手动安装本次原生版本，以保留 Qt 框架的符号链接。

## Windows 交叉构建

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

## Intel 版 CoreMedia 加载错误

1.2.0 如果在摄像头列表或采集授权时显示 `_CoreMedia.cpython-311-darwin.so` 和 `Symbol not found`，请退出 BobCam，使用同架构 1.3.0 完整安装包更新。使用 ZIP 时请将旧应用单独保留，整个替换应用，避免混合不同版本的 Python 扩展。无需修改系统 Swift 库。启动后先检查摄像头列表，再选择设备测试权限与预览。

构建时使用独立的 Intel 依赖目录，确保全部六个 pyobjc 包版本一致。验证器要求 Intel 的两个 CoreMedia 扩展直接链接系统框架。运行上方自检时，check.json 中的 camera_count 为枚举结果，0 只表示未发现设备，仍需实机测试采集。能看到音频设备只说明系统列出了设备。真实输入首次使用时才请求授权，系统已有决定时通常不会再弹窗。组件加载失败时可能尚未进入权限查询。若加载失败，请点「复制完整错误」，或保留 BobCam.log 中 Symbol not found、Referenced from 和 Expected in 三行及系统版本。
