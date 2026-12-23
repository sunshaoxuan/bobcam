# BobCam 首版

Windows 运行入口为 BobCam.cmd。首次打开不采集设备。点击「开始预览」检查测试图和电平表，预览中可以直接切换设备。预览不会写入磁盘。

## 使用

1. 在「来源」中选择摄像头，或用「选择本地视频」将文件作为实时画面源。按所选分辨率裁剪至 16:9。录制中固定 MP4 分辨率。视频文件只读取画面。
2. 导入获授权的清晰正脸照。每帧处理一张脸。多人场景可能切换目标，检测失败会输出原画。请先在预览中确认。
3. 在「输入」选择麦克风。默认是 220 Hz 测试音。「关闭输入」生成无声视频。监听默认关闭，选择耳机即可试听，也可选择已安装虚拟音频线的播放端，让其他软件读取对应录音端。
4. 可用普通变调，或选择 VCClient 示例音色 JVNV_F1，也可导入获授权的 RVC v2 .pth 模型。首次使用其他特征提取器时 VCClient 可能联网下载权重。预览和录制时可调整融合、音调、增益和录音延迟，也可切换视频源、麦克风、监听、虚拟摄像头、照片和音色。新设备打开失败时保留原选择。音调单位为半音，12 半音等于一个八度。
5. 点击「开始录制」，结束时点击「停止并保存」。成品位于 recordings，视频为 H.264，开启声音时包含 AAC 音轨。输出按 30 FPS 时间轴写入，缺帧时重复上一帧。界面 FPS 显示处理频率。录音延迟正值让声音推后，负值让声音提前，只影响录制文件。每个音频块补偿算法报告的延迟，设备延迟需要实测。
6. 虚拟摄像头需要已有的 pyvirtualcam 兼容驱动，如 OBS Virtual Camera。驱动由用户另行管理。分开输出到虚拟摄像头和音频线时，请在接收端校正同步。

## 本机运行及重建

从源码运行需要准备 .venv、模型、变声服务和变调库。使用 Python 3.11、FFmpeg 与 FFprobe。源码基线为 hacksider/Deep-Live-Cam 的 b8ecb07。应用调用其换脸融合代码，检测在 CPU 上运行，InSwapper 优先 DirectML。录制优先 NVENC，探测失败回退 libx264。VCClient 通过随机端口、临时令牌和本机 WebSocket 交换 48 kHz 单声道音频，随会话退出。

新机器在项目根目录运行以下 PowerShell 命令。依赖清单固定所有间接依赖。InsightFace 元数据依赖名为 onnxruntime，本项目只装提供同一导入包的 onnxruntime-directml，避免两份运行库覆盖。uv pip check 会报告这一项缺失。

```powershell
New-Item -ItemType Directory -Force models | Out-Null
uv venv --python 3.11 .venv
uv pip install --no-deps -r requirements-studio.txt
```

模型及第三方程序不进入 Git。按各自许可准备以下文件。

* [Deep-Live-Cam 权重](https://huggingface.co/hacksider/deep-live-cam/tree/main)中的 inswapper_128_fp16.onnx 放入 models。buffalo_l/buffalo_l 下的 det_10g.onnx 和 w600k_r50.onnx 放入 models/buffalo_l。遵守 [InsightFace 权重限制](https://github.com/deepinsight/insightface#license)，当前仅作本地非商业研究，商业化需另获许可。
* 将 [VCClient 3.0.2 Windows x64](https://github.com/w-okada/voice-changer/releases/tag/v.3.0.2) 解压至 models/voice/engine，确保该层含 vcclient-server.exe 和原许可。首次使用自动获取 HuBERT 和 RMVPE。用户导入的音色副本保存在 models/voice/data。
* 可选 [JVNV_F1 示例](https://huggingface.co/wok000/vcclient_model/tree/c46962577db8cf3fba2b3fc3526af98eb6611840/v2.1/sample/JVNV_F1) 的 pth 文件放入 models/voice/JVNV_F1.pth。来源为 JVNV 语料，署名 JVNV_F1，仅限 VCClient 内使用，遵守[原条款及 CC BY-SA 4.0](https://huggingface.co/wok000/vcclient_model/blob/c46962577db8cf3fba2b3fc3526af98eb6611840/v2.1/sample/JVNV_F1/terms_of_use.txt)。
* 本项目沿用 AGPL-3.0。Signalsmith 许可见 studio/Signalsmith-LICENSE.txt。使用以下命令重建普通变调库并运行测试。

```powershell
git clone https://github.com/Signalsmith-Audio/signalsmith-stretch.git .tmp/stretch
git -C .tmp/stretch checkout 88061fd4eda56a2353c5d65c74aa3f4ccf76f9da
git clone https://github.com/Signalsmith-Audio/linear.git .tmp/stretch/signalsmith-linear
git -C .tmp/stretch/signalsmith-linear checkout 7bb1c8f36794d6980080ce817c91f8da8fe56a66
uv pip install --target .tmp/compiler ziglang==0.13.0
.tmp/compiler/ziglang/zig.exe c++ -std=c++17 -O2 -shared -I.tmp/stretch studio/stretch.cpp -o models/stretch.dll
.venv/Scripts/python.exe -m pytest -q
```

## Windows x64 免安装版

使用者完整解压 ZIP 并双击 BobCam.exe。无需安装 Python、FFmpeg、编译器或切换系统环境。保留 app 文件夹，录制目录和日志在 EXE 旁边。便携版的模型目录为 app/models。解压到可写目录，建议使用短路径。仅在本机测试，未验证其他电脑或签名。

完整打包需要 JVNV_F1.pth 及 models/voice/data/shared 下的 hubert_base.pt、rmvpe.pt。先使用 VCClient 验证共享模型已下载。构建脚本从 PATH 查找 ffmpeg.exe，要求上两级目录内有 LICENSE。

开发者在完成上述源码环境和模型准备后，可在空的构建目标中生成便携版。以下命令需要 Windows x64、uv、项目虚拟环境与带许可证的 Gyan FFmpeg 发行包。构建前核实第三方组件与模型授权。仅限本地使用。

```powershell
uv pip install --target .tmp/portable/compiler ziglang==0.13.0
.venv/Scripts/python.exe portable/build.py
```

只压缩 .tmp/portable/BobCam 整个目录。在解压的独立测试副本中运行 BobCam.exe --verify，检查退出码、check.json、check.mp4 和 preview.png。自检使用测试信号和随包样例，不打开摄像头和麦克风。测试副本含自动生成的数据，请勿重新打包。
