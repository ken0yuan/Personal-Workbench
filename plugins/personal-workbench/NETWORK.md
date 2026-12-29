# Personal Workbench 网络接口

工作台只提供网络出口，AI 根据当前任务选择。没有预置服务清单，也不把一次选择写成长期规则。在「设备与网络 → 网络出口」查看可用性和网关路径，或点「复制调用说明」交给 AI。

## 三个出口

| ID | 用途 | 可用条件 |
| --- | --- | --- |
| `direct` | 将 TCP 连接绑定到物理网卡 | 有一张已连接且有 IPv4 默认路由的有线或无线网卡 |
| `company` | 绑定到工作台的公司 VPN 网卡 | 公司外网已登录且隧道就绪 |
| `flclash` | 交给本机 FlClash 的 HTTP 混合代理 | 已识别由 FlClash 监听的端口。最终线路取决于它自己的规则 |

「可用」说明接口在本机就绪。具体目标是否能访问需要单独检查。网关列表优先显示已建立连接的本地网卡，缺少连接证据时标为路由表推算。

## AI 调用

仅在用户要求打开工作台时调用无参数工具 `open_personal_workbench`。它会等待本地页面就绪并返回 `opened` 或 `activated`。下面的网络工具无需先打开工作台。

Codex 和 Claude Code 从插件的本地 MCP 进程发现以下工具。客户端可能显示额外的插件名前缀。

| 工具 | 输入 | 效果 |
| --- | --- | --- |
| `network_list` | 无 | 返回 `count`、`available_count` 和 `interfaces`。无法读取系统连接表时可用数为 null |
| `network_login` | `via`，可选 `configure` | 公司外网打开本机账号窗口，FlClash 打开已配置的程序。已在线时无需重复登录。直连不需要登录 |
| `network_check` | `via`、`host`、可选 `port` 和 `smtp_noop` | 验证单个服务的 TLS。仅当明确要求检查 465 端口并开启 NOOP 时，才读取 SMTP 问候并执行 NOOP。不登录、不发信 |
| `network_open` | `via`、`host`、可选 `port`、`ttl` | 返回短期 `proxy_url` 和 `handle`。仅在调用它的电脑上使用，限制到指定域名和端口 |
| `network_close` | `handle` | 释放当前任务的本机端口，返回 `released` 和 `used`。不退出公司 VPN |

让 AI 先查可用出口，再针对你指定的目标建连。目标只接受单个公网 DNS 名称和端口，默认 443，系统 DNS 需要能解析出公网 IPv4。连接不可用时不会自动换线。服务客户端应继续用原域名做 TLS 验证，并仅为这次请求指定 HTTP CONNECT 代理。不要把含临时授权值的代理地址贴到对话或日志、写入系统代理或保存到文件。默认有效期 300 秒，范围 30 到 900 秒。使用完成后关闭，超时或 MCP 进程退出也会自动释放。创建连接不代表目标已响应，代理使用状态不代表业务操作成功。

### 调用例子

可以直接告诉 AI「先查 Personal Workbench 有哪些出口，按本次任务选择一个，只检查我指定的服务，结束后释放连接。」如果只做连通性检查，调用 `network_check` 即可，无需开启临时代理。

## 本地入口

在插件的 `skills/personal-workbench` 目录通过 PowerShell 运行 `.\network.cmd list`。其他子命令为 `check`、`login`、`open` 和 `serve`，使用 `--help` 查看参数。`open` 的进程需保持运行至请求结束。自有 Python 程序在本地也可以用 `with egress.open_tls(via,host,port) as conn`。接口不改写现有发信脚本或其他应用。

Windows x64 完整安装包已包含所需的 Python 环境、PySide6、psutil 和 pywin32。安装或更新后在新会话中加载插件。公司网关证书由系统信任链或本机已保存的证书验证。新网关无法验证时，从可信来源导入公开证书。密码、短信验证码只在本机窗口中填写。

新版公司引擎使用低优先级 IPv4 路由，供绑定网卡的应用访问。常规流量保留原有出口，不改 Windows DNS 或 FlClash 系统代理。已在运行的旧引擎保持原有状态，下一次重新连接公司外网后才使用新方式。
