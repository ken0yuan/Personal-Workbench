'use strict'
// This page is a live inventory. Routing decisions belong to each caller.
function routeView(data,action,message) {
  const paths=data.paths
  const keys=['direct','company','flclash']
  const titles={direct:'直连',company:'公司外网',flclash:'FlClash'}
  const friendly=adapter=>adapter===paths.company.interface&&paths.company.ready?'公司外网':adapter||'未识别'
  const amount=keys.filter(k=>paths[k]?.ready).length
  const summaries={
    direct:paths.direct.ready?[paths.direct.interface,paths.direct.ip]:['没有可用的物理网卡','等待有线网络或 WLAN'],
    company:paths.company.ready?[paths.company.label,paths.company.ip]:['尚未连接','可在登录窗口选择账号'],
    flclash:paths.flclash.ready?['127.0.0.1:'+paths.flclash.port,({rule:'规则模式',global:'全局模式',direct:'直连模式'})[paths.flclash.mode]||'本机代理']:['本机代理未监听','从网络连接页管理']
  }
  const cards=keys.map(k=>`<article class="exitCard">
      <div class="netTitle"><b>${titles[k]}</b><span class="netStatus ${paths[k].ready?'ready':''}">${paths[k].ready?'可用':'未就绪'}</span></div>
      <code class="exitID">${k}</code>
      <div class="exitDetail">${summaries[k].map(value=>`<span title="${esc(value||'')}">${esc(value||'')}</span>`).join('')}</div>
    </article>`).join('')
  const routes=data.routes.map(r=>`<div class="gatewayRow">
    <div><strong>${esc(r.label)}</strong><small>${esc(r.state)}</small></div>
    <div><b>${esc(friendly(r.interface))}</b><small>${esc(r.ip||'—')}</small></div>
    <span class="pathArrow" aria-hidden="true">→</span>
    <div><code>${esc(r.gateway)}</code><small>${r.observed?'已建立的 TCP 连接':r.ready?'路由表推算，未观察到连接':'暂无连接信息'}</small></div>
    </div>`).join('')
  const upstream=(paths.flclash.via||[]).map(friendly).join('、')
  return `<div class="pathIntro"><b>${amount} / ${keys.length} 个出口可用</b><span>系统默认 · <b>${esc(friendly(data.default.interface))}</b></span></div>
    ${message?`<div class="netNote" role="status">${esc(message)}</div>`:''}
    <div class="exitCards">${cards}</div>
    <div class="pathGuide"><div><b>让 AI 按需选择</b>
      <p>告诉 AI 你要访问的服务。它可以查询可用出口，为本次请求建立临时连接。任务结束即可释放。</p>
      <p>需要登录时会打开本机窗口，账号密码和验证码由你填写。</p></div>
      ${action('copyGuide','复制调用说明','outline')}</div>
    ${paths.company.primary?'<div class="pathAlert">当前公司外网正在接管系统默认出口。方便时断开并重新连接公司外网，即可启用按需模式，服务器专线可以保持连接。</div>':''}
    <div class="netSub"><b>网关连接路径</b><small>本机网卡 → VPN 网关</small></div>
    <div class="pathMatrix">${routes||'<div class="netNote">没有配置 VPN 网关。</div>'}</div>
    <p class="pathHelp">FlClash 由本机代理按自身规则转发。${upstream?'已观察到的上游网卡 · '+esc(upstream):''}</p>`
}
