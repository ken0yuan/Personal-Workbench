---
name: gitpulse
description: Open GitPulse for GitHub, GitCode, GPU, NPU and VPN management. Discover and use a network exit for one requested service. 用户调用个人工作台或让 AI 为指定服务选择直连、公司外网或 FlClash 时使用。
---

## 打开工作台

用户要求打开 GitPulse 或管理网络、代码消息及设备时，从本文件所在目录使用绝对路径执行一次 `launch.cmd`。启动器会打开或唤起同一个窗口。仅在收到启动确认后汇报成功。

## 为本次任务选择网络出口

如果用户只要求查询、检测或接入网络，直接调用 GitPulse 的 MCP 工具。无需打开主窗口或提前创建服务列表。

1. 调用 `network_list` 查询可用出口。按用户的明确选择或本次任务要求，在 `direct`、`company`、`flclash` 中选择一个。遵守服务数据的发送范围。用户没有授权切换时，不要自动重试其他出口。
2. 需要登录时，调用 `network_login` 打开本机窗口，用户自行完成登录。仅在需要编辑时传 `configure=true`。重新查询确认可用状态。不要收集账号、密码、验证码或证书指纹。
3. 仅检查连通性时，调用 `network_check` 并传入 `via`、`host` 和 `port`，目标须来自当前任务。需要检查隐式 TLS 邮件连接时可明确选择 `smtp_noop=true` 和 465。不要发送邮件。
4. 要实际接入服务，调用 `network_open`，用相同参数取得临时 HTTP CONNECT 代理。只把返回的 `proxy_url` 传给当前目标的客户端，保留原域名和 TLS 验证。临时地址含随机本机授权值，禁止展示给用户、写日志或保存到文件，禁止设为系统代理。
5. 完成或取消后通过 `network_close` 传入 `handle` 释放代理。按请求结果汇报接口和连通性，不能把创建代理当成服务成功。

没有 MCP 时，在本目录执行 `network.cmd list`。另有 `check`、`login` 和有时限的 `open` 命令。详细参数见插件根目录的 `NETWORK.md`。
