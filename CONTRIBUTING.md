# 参与 BobCam 开发

先阅读 [README](README.md)、[运行环境](BobCam_zh.md) 和[第三方许可](docs/licenses.md)。请将 BobCam 业务逻辑放入 studio，Windows 构建放入 portable，尽量减少对上游 modules 的改动。

## 提交前

1. 为行为变化补充测试。测试使用模拟设备或已授权样例，避免自动打开用户摄像头或麦克风。
2. 从仓库根目录运行下列检查。Windows 集成测试需要本地编译 stretch.dll、安装 FFmpeg 并确保 ffprobe 可用。检查跳过项，未准备运行库时不能据此宣称完整通过。

```powershell
.venv/Scripts/python.exe -m pytest -q -rs
.venv/Scripts/python.exe -m studio.version --check
git diff --cached --check
git diff --cached --stat
```

3. 界面改动请启动程序核对预览、停止、异常提示及录制。便携版需从干净目录验证，避免系统 Python 或系统 FFmpeg 掩盖缺失依赖。
4. 同步修改使用说明及 [CHANGELOG](CHANGELOG.md)。版本调整见[版本流程](docs/versioning.md)。
5. 仅提交源码、文本配置、测试与文档。禁止提交私钥、访问令牌、模型、视频、真实人脸或声音、运行日志、虚拟环境、安装包、编译器缓存及二进制文件。

报告故障请给出 BobCam 版本、Windows 版本、设备类型、可复现步骤和脱敏错误信息。
