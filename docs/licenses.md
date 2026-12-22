# 代码来源与使用边界

BobCam 以 [hacksider/Deep-Live-Cam 的 b8ecb070](https://github.com/hacksider/Deep-Live-Cam/tree/b8ecb07079e4659ba186cd1a1b47b483b2081b94) 为基础。保留了 modules、locales、原有测试和相关启动代码。上游使用 GNU AGPL v3，完整文本见 [LICENSE](../LICENSE)。感谢 [上游贡献者](https://github.com/hacksider/Deep-Live-Cam/graphs/contributors) 和 [roop](https://github.com/s0md3v/roop) 作者 s0md3v。上游说明与致谢可查阅[原始 README](https://github.com/hacksider/Deep-Live-Cam/blob/b8ecb07079e4659ba186cd1a1b47b483b2081b94/README.md)。

BobCam 新增统一桌面窗口、音频采集与变声、录制器、便携启动器、构建工具及测试。上游演示媒体和模型权重未纳入本仓库。完整应用源代码和构建步骤按 AGPL v3 提供。分发修改版或通过网络提供服务时需核对相应源码提供义务。

| 组件 | 许可与注意事项 |
| --- | --- |
| [InsightFace](https://github.com/deepinsight/insightface#license) | 代码与预训练模型许可分开。预训练模型受非商业研究限制。 |
| [VCClient 3.0.2](https://github.com/w-okada/voice-changer/tree/v.3.0.2) | 项目采用 MIT。发行包内第三方依赖与模型分别适用原许可。 |
| [JVNV_F1](https://huggingface.co/wok000/vcclient_model/blob/c46962577db8cf3fba2b3fc3526af98eb6611840/v2.1/sample/JVNV_F1/terms_of_use.txt) | 署名 JVNV_F1，来源为 JVNV 语料。仅在 VCClient 中使用，遵守 CC BY-SA 4.0 及原条款。 |
| [Signalsmith Stretch](https://github.com/Signalsmith-Audio/signalsmith-stretch) 与 [Linear](https://github.com/Signalsmith-Audio/linear) | MIT，保留[原许可文本](../studio/Signalsmith-LICENSE.txt)。 |
| [FFmpeg](https://ffmpeg.org/legal.html) | 许可依赖具体构建选项。检查所用版本的 LICENSE 和编译配置。 |
| [Qt for Python](https://doc.qt.io/qtforpython-6/licenses.html) | 按实际选用模块及发行方式遵守对应许可。 |

Intel Mac 版本从 [VCClient 3.0.2 源码](https://github.com/w-okada/voice-changer/tree/v.3.0.2/src/engines/rvc) 构建 CPU 核心，随本地包保留 MIT 许可。Mac 构建另使用 [Python Build Standalone](https://github.com/astral-sh/python-build-standalone) 和 [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) 的目标平台组件，分发前需复核各自的第三方许可及 FFmpeg 构建选项。

这份说明用于识别依赖和许可边界，不授予第三方肖像、声音或模型权利。仅使用已授权素材，不冒充他人或误导受众。
