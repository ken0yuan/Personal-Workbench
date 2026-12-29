# 构建 Personal Workbench 的 Windows x64 安装包

要使用工作台，可以直接从 [GitHub Releases](https://github.com/ken0yuan/Personal-Workbench/releases/latest) 下载安装包。下面的步骤适用于从仓库构建、验证和调试。

## 构建环境

- Windows x64，PowerShell，64 位 Python 3.11 或更新版本。系统 Python 只驱动构建，工作台使用包内的 Python。
- Visual Studio Build Tools，安装 MSVC x64、Windows SDK 和 C++ 桌面开发工具。构建脚本通过 `vswhere.exe` 自动查找编译器，也可从 x64 开发者命令行启动。
- .NET Framework 4.8 的 64 位 `csc.exe` 和 Windows 自带的 `tar.exe`。若能找到 `node.exe`，构建会额外检查 JavaScript 语法。
- 打开主窗口需要 Microsoft Edge WebView2 运行时。构建和离线测试无需登录 Codex、Claude Code、GitHub、GitCode 或 VPN。

## 在仓库根目录运行

```powershell
python -I -B -X utf8 .\tests\test_workbench.py
.\build.ps1
python -I -B -X utf8 .\tests\windows_smoke.py
```

如果系统有多个 Python，可指定 `-Python`。首次构建从 [dependencies.lock.json](dependencies.lock.json) 中的来源获取 13 个归档文件，逐一验证大小和 SHA-256，并只提取列出的成员。若要在联网机器准备缓存，再在另一台机器离线构建，可复制完整的缓存目录，使用相同版本的源码。

```powershell
.\build.ps1 -Python 'C:\Python313\python.exe' -Cache 'D:\pwb-cache' -DownloadOnly
.\build.ps1 -Python 'C:\Python313\python.exe' -Cache 'D:\pwb-cache' -Output 'D:\pwb-out' -Offline
python -I -B -X utf8 .\tests\windows_smoke.py 'D:\pwb-out'
```

输出目录必须为空或尚未创建。选择本地磁盘上的短路径，含 `Personal-Workbench` 子目录最多 130 个 UTF-16 代码单元。若构建目录本身很深，也请缩短仓库路径。默认缓存为 `.build\downloads`，默认输出为 `dist`。

## 生成的文件

| 文件或目录 | 用途 |
| --- | --- |
| `Personal-Workbench-Setup-1.14.0-x64.exe` | Windows 安装向导。可以只装工作台，也可以同时注册两个客户端 |
| 同名 `.sha256` | 此次安装包的 SHA-256，发布时和 EXE 一起上传 |
| `manifest.json` | 安装包内的文件清单和逐项 SHA-256 |
| `Personal-Workbench\PersonalWorkbench.exe` | 直接打开工作台 |
| `Personal-Workbench\PersonalWorkbench.Plugins.exe` | 为已安装工作台接入或更新客户端 |
| `Personal-Workbench\marketplace` | Codex 和 Claude Code 的轻量本地插件源，依赖同级的 `core` |

构建脚本编译 WebView2 适配器、工作台入口、插件启动器、登录弹窗和两个安装向导。公司外网引擎和 Wintun 使用 [layout.json](layout.json) 中固定摘要的二进制文件，随附[引擎源码与构建说明](../../plugins/personal-workbench/company-engine/README.md)。运行时组件来源见 [SOURCES.txt](SOURCES.txt)。

构建后，脚本会用新生成的安装包解压到输出目录，核对每个文件的哈希，并检查 `core.path` 指向本次安装的共享目录。这个绝对路径只在解压时生成。不要提交它或直接分发已解压的插件缓存。重新构建涉及本机编译器、时间戳和程序集标识，安装包总哈希可能不同。

## 发布前检查

1. `test_workbench.py` 检查插件标识、两个客户端入口、版本、依赖、引擎源码及二进制摘要。
2. `windows_smoke.py` 复核安装包和解压清单，检查已有文件不会被覆盖，使用临时模拟配置验证升级兼容性，并通过两个客户端清单启动 MCP、握手和枚举工具。测试不会注册客户端、打开实际网络连接或读取系统密码。
3. 要做交互验证，请在测试用 Windows 账号中运行安装器。选择两个客户端，分别使用 `$personal-workbench` 和 `/personal-workbench:personal-workbench`，确认先打开一个窗口，再从最小化状态恢复同一窗口。再验证只安装工作台的流程。
4. 确保待发布提交包含本次构建的源码，且没有个人配置、下载缓存、登录凭据和 `core.path`。将版本标签指向该提交，上传 EXE 和同名校验文件，下载后再次核对 SHA-256。
