# 版本与交付

[VERSION](../VERSION) 是 BobCam 版本的唯一来源。采用稳定版语义化版本号 `主版本.次版本.修订号`。不写 v 前缀，不写前导零。每段范围为 0 至 65535，以适配 Windows。上游模块的版本信息仅描述其来源。

| 改动 | 升级方式 |
| --- | --- |
| 破坏已有配置、调用方式或兼容性 | 主版本加一，其余归零 |
| 增加兼容功能 | 次版本加一，修订号归零 |
| 兼容的缺陷修复 | 修订号加一 |

## 准备版本

1. 修改 VERSION，并在 [CHANGELOG.md](../CHANGELOG.md) 顶部新增同名二级标题和变化说明。常规开发提交不自动递增版本。
2. 在仓库根目录执行以下命令，检查 Git 清单、版本格式、更新记录和回归测试。

```powershell
.venv/Scripts/python.exe -m studio.version --check
.venv/Scripts/python.exe -m pytest -q
git diff --cached --check
git diff --cached --stat
```

3. 按[构建指南](../BobCam_zh.md#windows-x64-免安装版)在空目标目录构建。应用使用三段版本，Windows 文件及产品版本追加第四段 0。例如 1.0.0 对应 1.0.0.0。
4. 在解压的测试副本运行 `BobCam.exe --verify`。比对 check.json 的 version、VERSION 与 EXE 文件属性。确认音视频流可解码、录制文件名前缀正确。检查片尾有效声音，避免把静音填充误当作完整音频。
5. 经发布授权后才创建对应的 `v主版本.次版本.修订号` Git 标签。已使用的版本和标签不覆盖。本仓库不自动发布，不上传便携包、模型、录像或测试输出。

回退时从已验证提交重建，保留录制和用户模型。如需要对已发布版本修复，提交修正并使用新的修订号。
