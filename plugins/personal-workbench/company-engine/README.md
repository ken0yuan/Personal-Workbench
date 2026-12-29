# Personal Workbench Internet

公司外网引擎基于本机 univpn-desktop-manager 的 windows/engine（7f832f2），保留 GPLv3 许可与第三方声明。引擎使用独立公司模式、凭据命名空间和网关验证。临时网卡使用低优先级 IPv4 默认路由供绑定网卡的连接使用，不设置系统 DNS。持续核对原有出口，检测到冲突就停止本次隧道。随附 source.zip 含对应 Go 源码和依赖版本锁。Wintun 使用原始官方二进制及其许可。不要分享个人配置。

在 Windows x64 环境用 Go 1.26.12 解压源码后构建，设置 CGO_ENABLED=0，依次执行 go mod download、go mod verify、go test ./...、go vet ./... 和 go build -mod=readonly -trimpath -buildvcs=false -ldflags "-s -w" -o PersonalWorkbench.Selective.exe . 。使用构建结果替换时，把 SHA-256 小写十六进制写到同目录 PersonalWorkbench.Login.cs 的 CompanyEngineHash，同时更新仓库中 `packaging/windows/layout.json` 对应的哈希。运行 `build.ps1` 会从源码编译登录组件。公司外网引擎按原有路径读写配置并使用原有凭据名称。
