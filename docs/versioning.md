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
## Mac 安装包

按 [macOS 构建](macos.md) 生成、校验两个 ZIP。Windows 构建机需 Docker Linux x64 容器环境及 python:3.12-slim 镜像。以下命令将安装工具放在临时目录，用 Zig 编译指定版本的 bomutils，隔离生成同名 .pkg。只在空输出位置执行。

```powershell
uv pip install --target .tmp/portable/compiler ziglang==0.13.0
.venv/Scripts/python.exe -m portable.installer
$v = (Get-Content VERSION).Trim()
foreach ($arch in "x86_64","arm64") {
    docker run --rm --network none -v "${PWD}/.tmp/mac/${arch}:/work:ro" -v "${PWD}/studio:/code/studio:ro" -v "${PWD}/portable:/code/portable:ro" -v "${PWD}/VERSION:/code/VERSION:ro" -w /code python:3.12-slim python -B -m portable.check_pkg "/work/BobCam-$v-macOS-$arch.pkg" $arch
    if ($LASTEXITCODE) { throw "包内容验证失败 $arch" }
}
```

清单生成器包含隐藏文件，读取工具只解析 Paths 树，适配仅发生在临时编译副本。校验程序比较 XAR 校验值、系统安装配置、CPIO 文件与更新 ZIP 解压结果。发布前还需在对应 Mac 上进行安装、升级、权限和运行验收，完成 Developer ID 应用与安装包签名和公证。更新清单的签名独立于 Apple 的签名。

## 自动更新

1.2.0 起，三个平台的成品启动时检查一次稳定清单。旧版需要手动安装一次。默认请求 `https://github.com/sunshaoxuan/bobcam/releases/latest/download/stable.json`，该地址是预设值，未配置发布时不会更新。客户端仅下载自身架构的完整 ZIP，校验内置 Ed25519 公钥签名、版本、长度、SHA-256 和包结构。清单和下载均使用 HTTPS。下载约 1.2 GB，请预留解压及备份空间。

- Windows 在 BobCam.exe 同级、Mac 在 ~/Library/Application Support/BobCam 内新建 update-url.txt，第一行写其他 HTTPS 清单地址，或仅写 off 停用。文件只写这一行。源码模式和 --verify 不检查更新。
- 下载完成后，正常关闭 BobCam 才应用更新。Windows 辅助程序等待原进程退出，Mac 在退出时替换 .app。未下载完便关闭则下次启动重试。下次打开时使用新版。保持安装目录可写，升级时只运行一个实例。
- 更新失败请查 BobCam.log。替换过程异常时尝试撤销已完成的移动。保留安装目录下 .bobcam-update-*/previous，Mac 备份在 .app 同级。Windows 的录制目录独立保留，同时迁移音色库和设置。新版本启动失败时可在退出后保留故障副本，从 previous 还原同一批应用文件，暂时关闭更新。确认新版可用后再清理旧备份。突然断电或强制结束可能需要手动恢复。

### 为每个稳定版本准备清单

使用已验证的新构建，先备齐两个 Mac ZIP 和 Windows 便携目录。设置 BOBCAM_ASSET_BASE 为本次版本的 HTTPS 文件目录。发布机的 release.key 是与内置公钥配对的 Ed25519 私钥，须限制权限并安全备份。禁止提交、随包分发或每版重新生成。独立构建者需使用自己的密钥对并在首个客户端构建前更换公钥。

```powershell
$v = (Get-Content VERSION).Trim()
$dir = New-Item -ItemType Directory -Path "release/$v"
foreach ($arch in "x86_64","arm64") {
    Copy-Item ".tmp/mac/$arch/BobCam-$v-macOS-$arch.zip" $dir
    Copy-Item ".tmp/mac/$arch/BobCam-$v-macOS-$arch.pkg" $dir
}
.venv/Scripts/python.exe -m portable.release $dir.FullName --windows .tmp/portable/BobCam --base $env:BOBCAM_ASSET_BASE --key "$env:LOCALAPPDATA/BobCam/Signing/release.key"
```

工具只在本地生成文件。经授权且满足[模型与组件许可](licenses.md)后，在选定的分发服务先放置三个版本化 ZIP 和两个安装包，逐项核对下载字节与签名清单。最后将 stable.json 放到客户端配置的稳定地址。勿将产物放入源码 Git 历史。若使用其他服务，需确保首次安装包和既有客户端使用该清单地址。发布后用上一版本各平台实机检查更新和用户数据，未授权不得发布。
