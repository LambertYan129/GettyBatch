# 从源码构建 GettyBatch 1.0

使用 Windows x64、.NET Framework 4.8 的 64 位 C# 编译器、Windows PowerShell 和本机 Python 3.12。以下命令在仓库根目录运行。下载版用户无需构建。

## 准备依赖

将 v1.0 的 `GettyBatch-1.0-win-x64.zip` 放在仓库的上一级目录。运行下列命令，脚本将压缩包及内附的 EXE 当作归档读取，不启动其中的程序。仅复制 `tools/runtime.sha256` 列出的运行环境文件，逐一校验 SHA-256。脚本拒绝覆盖已有 `runtime.zip`。

```powershell
py -3.12 tools\prepare_runtime.py ..\GettyBatch-1.0-win-x64.zip
.\build.ps1
```

程序生成在仓库根目录，文件名为 `GettyBatch-1.0.exe`。已有同名文件时，可用 `.\build.ps1 -Destination .\GettyBatch-local.exe` 指定新文件名。编译器和归档时间戳可能导致不同构建的 EXE 哈希不同。

也可把本地的 CPython 3.12.10 Windows x64 嵌入版 ZIP 与三个 Windows x64 wheel 文件依次作为脚本的参数传入。各组件版本见 `requirements.txt`，文件内容必须和运行环境清单匹配。脚本不联网。

## 导出测试

在装有 `requirements.txt` 所列依赖的 Python 环境中运行 `py -3.12 tests\test_export.py`。测试使用临时目录和合成像素，覆盖并发重名、同秒日志、后缀清理和框外像素校验失败的情形。

## 文件说明

| 文件 | 用途 |
| --- | --- |
| `Launcher.cs`、`Desktop.cs`、`Folders.cs`、`Window.xaml` | 启动器、WPF 界面和系统目录处理 |
| `worker.py`、`app.py` | 本地任务、PNG 校验及批次报告 |
| `pairing.py`、`legacy.py` | 模板定位、内容比对和配准 |
| `inverse.py`、`fusion.py`、`restore.py` | 多尺寸反算和缺少参考时的处理 |
| `calibrate.py`、`matte.npz` | 标定工具及随版本提供的统计量，构建时无需样本照片 |
| `tools/icon.cs` | 本地应用图标的绘制代码 |

程序内嵌 CPython、NumPy、Pillow 和 OpenCV。发布包包含第三方许可文本。
