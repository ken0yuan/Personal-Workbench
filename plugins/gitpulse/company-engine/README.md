# GitPulse Internet

公司外网引擎基于本机 univpn-desktop-manager 的 windows/engine（7f832f2），保留 GPLv3 许可与第三方声明。GitPulse 1.10.0 使用独立公司模式、凭据命名空间和网关验证。临时网卡使用低优先级 IPv4 默认路由供绑定网卡的连接使用，不设置系统 DNS。持续核对原有出口，检测到冲突就停止本次隧道。随附 source.zip 含对应 Go 源码和依赖版本锁。Wintun 使用原始官方二进制及其许可。不要分享个人配置。

在 Windows x64 环境用 Go 1.26.12 解压源码后构建，设置 CGO_ENABLED=0，依次执行 go mod download、go mod verify、go test ./...、go vet ./... 和 go build -mod=readonly -trimpath -buildvcs=false -ldflags "-s -w" -o GitPulse.Selective.exe . 。使用构建结果替换时，把 SHA-256 小写十六进制写到同目录 GitPulse.Login.cs 的 CompanyEngineHash，并用 .NET Framework 4 的 csc.exe /platform:x64 /target:winexe /codepage:65001 /reference:System.Web.Extensions.dll /out:GitPulse.Login.exe GitPulse.Login.cs 重新编译。发布文件在 skills/gitpulse 目录。
