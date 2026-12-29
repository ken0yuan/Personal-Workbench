'use strict'
const networkView = (() => {
  let api, active = false, pending = '', data, note = '', error = ''
  let tests = {}, tested = '', updated = ''
  const now = () => new Date().toLocaleTimeString('zh-CN', {hour12:false})
  const modes = {rule:'规则', direct:'直连', global:'全局'}
  const modal = document.createElement('dialog')
  modal.id = 'lineModal'
  document.body.appendChild(modal)
  let loginOpen=false
  modal.addEventListener('keydown',e=>e.stopPropagation())
  let page='网络连接'
  const action = (key, label, cls='', disabled=false) =>
    `<button class="${cls}" data-network="${esc(key)}" ${pending || disabled ? 'disabled' : ''}>${label}</button>`
  const status = (ok, label) => `<span class="netStatus ${ok?'ready':''}">${esc(label)}</span>`
  function result(key) {
    if (!tests[key]) return ''
    return `<span class="netResult ${tests[key].endsWith('ms')?'':'failed'}">${esc(tests[key])}</span>`
  }

  function connect(channel) {
    api = channel
    hardwareView.connect(channel,()=>{if(active)draw()})
    api.updated.connect(message => {
      const response = JSON.parse(message)
      pending=''
      if(response.error){connecting='';fastUntil=0}
      if (response.error || response.note || response.tests || !data) error = response.error || ''
      if (response.data && JSON.stringify(data) !== JSON.stringify(response.data)) {
        tested = ''
        tests = {}
      }
      if (response.data) {data=response.data;updated=now()}
      if (response.note) note = response.note
      if (connecting && response.data) {
        const entry=data.companies[connecting] || data.servers[connecting]
        if(entry?.ready || entry?.state==='路由就绪') {
          note=entry.label+' 已连接。'
          connecting=''
          fastUntil=0
        } else if(response.error || Date.now()>=fastUntil) {
          connecting=''
          note=''
        }
      }
      if (response.tests) {
        tests = response.tests
        tested = now()
      }
      if (active) draw()
    })
    setInterval(() => {
      if (!active || document.hidden || pending || loginOpen || modal.open) return
      const working = [...Object.values(data?.servers||{}),...Object.values(data?.companies||{})].some(s=>['登录中','等待验证码','等待短信验证码'].includes(s.state))
      if (working || Date.now()<fastUntil || Date.now()-last>14500) request('refresh')
    }, 1500)
  }

  let last = 0, fastUntil = 0, connecting = ''
  function request(key) {
    if (pending) return
    last = Date.now()
    if(/^(officeConnect|connect):/.test(key)){connecting=key.split(':')[1];fastUntil=last+135000}
    if(/^(officeStop|stop|repair):/.test(key)){connecting='';fastUntil=last+9000}
    pending=key
    if (key !== 'refresh') note = ''
    draw()
    api.request(key, accepted => {
      if (!accepted) {
        pending = ''
        note = '正在检查网络，请稍后重试。'
        if (active) draw()
      }
    })
  }

  function navigation() {
    if (active) {
      document.querySelectorAll('#nav .on, #repos .on, #sites .on').forEach(el => el.classList.remove('on'))
    }
    $('nav').insertAdjacentHTML('beforeend',btn('network','open',ic('flow')+'设备与网络',active))
  }

  function configure(kind,name='') {
    const items=kind==='company'?data.companies:data.servers
    loginOpen=true
    api.connectionForm(kind,name,items[name]?.rev||'',reply=>{
      loginOpen=false
      error=''
      note=reply||''
      request('refresh')
    })
  }

  function handle(el) {
    const key = el.dataset.network
    if (key === 'open') {
      active = true
      document.querySelector('section').scrollTop = 0
      render()
      request('refresh')
      return true
    }
    if (!active) return false
    if(loginOpen)return true
    if(key==='copyGuide'){
      api.copyNetworkGuide(reply=>{error='';note=reply;draw()})
      return true
    }
    if(key?.startsWith('page:')){
      page=key.slice(5)
      error=note=''
      document.querySelector('section').scrollTop=0
      hardwareView.leave()
      draw()
      if(!data)request('refresh')
      return true
    }
    if(['NPU','GPU'].includes(page)&&hardwareView.handle(el.id==='sync'?'now':(key||'')))return true
    if(key?.startsWith('host:')){
      const [,kind,id]=key.split(':')
      loginOpen=true
      hardwareView.suspend(true)
      api.hostSetup(kind,id||'',reply=>{
        loginOpen=false
        const result=JSON.parse(reply)
        hardwareView.suspend(false)
        if(result.error){error=result.error;draw();return}
        if(!result.note)return
        hardwareView.changed(kind,id,result.marker)
        error=''
        request('refresh')
        note=result.note
      })
      return true
    }
    if(key?.startsWith('forgetGpu:')){
      loginOpen=true
      api.forgetGpu(key.slice(10),reply=>{
        loginOpen=false
        note=reply
        if(reply?.startsWith('已清除'))hardwareView.cleared(key.slice(10))
        error=''
        draw()
      })
      return true
    }

    if(key?.startsWith('ssh:')){
      const [,op,id]=key.split(':')
      loginOpen=true
      api.containerAccess(op,id||'',reply=>{
        loginOpen=false
        if(reply){note=reply;error=''}
        request('refresh')
      })
      return true
    }
    if(key==='add' || key==='company'){configure(key==='company'?'company':'server');return true}
    if(key?.startsWith('edit:')){configure('server',key.slice(5));return true}
    if(key?.startsWith('officeEdit:')){configure('company',key.split(':')[1]);return true}
    if(key==='chooseClash'){api.chooseClash();return true}
    if(/^(officeStop|stop):/.test(key||'')) {
      const name=key.split(':')[1]
      const item=(key.startsWith('officeStop')?data.companies:data.servers)[name]
      modal.innerHTML=`<div class="nTitle">断开连接</div><div class="nBody">断开「${esc(item.label)}」会中断正在使用它的连接。</div>
        <div class="nActions"><button value="cancel">取消</button><button class="primary" value="stop">断开</button></div>`
      modal.onclick=e=>{e.stopPropagation();if(e.target.value==='cancel'||e.target.value==='stop'){modal.close();if(e.target.value==='stop') request(key)}}
      modal.showModal()
      return true
    }
    if (key || el.id === 'sync') {
      request(key || 'refresh')
      return true
    }
    if (el.closest('aside')) {
      hardwareView.leave()
      active = false
      if (el.dataset.site || 'repo' in el.dataset) {
        settings = false
        if (el.dataset.site) render()
      }
    }
    return false
  }

  function companyCard(x) {
    const entries=Object.entries(data.companies)
    const live=entries.some(([,c])=>c.live)
    const list=entries.map(([name,c])=>{
      const suffix=':'+name+':'+c.rev
      const state=c.ready?(c.primary?'系统默认出口':'按需连接'):c.state
      return `<div class="companyEntry">
        <div class="netLine"><b class="clip" title="${esc(c.label)}">${esc(c.label)}</b>${status(c.ready,state)}</div>
        <code>${esc(c.gateway)}</code>
        <div class="netTools">${result(name)}
          ${c.rev?action('officeEdit:'+name,'设置','link')+
            (c.live?action('officeStop'+suffix,'断开','outline'):
            action('officeProbe'+suffix,pending==='officeProbe'+suffix?'检查中…':'检查网关','link')+
            action('officeConnect'+suffix,pending==='officeConnect'+suffix?'连接中…':'连接外网','primary',live||x.active)) : ''}
        </div></div>`
    }).join('')
    return `<article class="companyPanel">
      <div class="netTitle"><span class="netIcon teal">${ic('input',20)}</span>公司外网
        ${action('company','＋ 添加账号',entries.length?'link':'primary')}</div>
      ${list||'<div class="companyEmpty">填写公司网关和 VPN 账号，保存后在工作台完成短信验证。</div>'}
      ${x.active?`<div class="companyExisting">${result('external')}旧版外网在线。可先添加账号、选用已有网关并检查证书。切换前请先断开旧连接。</div>`:''}
    </article>`
  }

  function externalCards() {
    const {clash, external} = data
    const enabled = clash.enabled && clash.owns
    const change = enabled ? 'disable' : 'enable'
    const disabled = !clash.owns || (!enabled && !clash.listening)
    const proxy = clash.owns ? (enabled?'已开启':'已关闭') : (clash.enabled?'使用其他代理':'未配置')
    return `<div class="netGrid">
      <article>
        <div class="netTitle"><span class="netIcon">${ic('flow',20)}</span>FlClash
          ${status(clash.listening,clash.listening?'端口就绪':'未监听')}</div>
        <div class="netLine"><span>本机代理</span><code>${clash.port?'127.0.0.1:'+clash.port:'未识别'}</code>
          ${modes[clash.mode] ? ' · '+modes[clash.mode] : ''}</div>
        <div class="netLine"><span>系统代理</span>${proxy}
          <button role="switch" aria-label="Windows 系统代理" aria-checked="${enabled}"
            title="${disabled?'请先在 FlClash 中配置并启动本机代理':'切换 Windows 系统代理'}"
            data-network="${change}" ${disabled||pending?'disabled':''}></button></div>
        <div class="netFoot">${result('clash')}<span title="${esc(clash.path)}">${action('chooseClash','选择程序…','link')}</span>${action('clash','打开 FlClash ↗','link',!clash.path)}</div>
      </article>
      ${companyCard(external)}
    </div>`
  }

  function serverRows() {
    return Object.entries(data.servers).map(([name,s])=>{
      const ready=s.state==='路由就绪', suffix=':'+name+':'+s.rev
      const hosts=s.hosts.map(h=>`<div class="netHost"><code>${esc(h.address)}${h.port!==22?':'+h.port:''}</code>
        <span>${h.alias?'<b>'+esc(h.alias)+'</b> · ':''}${esc(h.user || '未选账号')}</span></div>`).join('')
      return `<div class="netRow">
        <div><b>${esc(s.label)}</b><small>${esc(name)} · ${esc(s.protocol||'—')}</small>${s.vpnAlias?'<small>VPN · '+esc(s.vpnAlias)+'</small>':''}</div>
        <div>${status(ready,s.state)}<small>${esc(s.ip)}</small></div>
        <div>${hosts}${s.ranges.map(r=>`<small>${esc(r)}</small>`).join('')}</div>
        <div class="netTools">${s.rev?action('edit:'+name,'设置','link')+action('ssh:add:'+name,'容器免密','link')+(
          s.live?(s.state==='检查路由'?action('repair'+suffix,'修复路由','link'):'')+action('stop'+suffix,'断开','outline'):
          action('probe'+suffix,pending==='probe'+suffix?'检查中…':'检查网关','link')+action('connect'+suffix,'连接','primary')
        ):'<small>请核对本机配置</small>'}</div>
      </div>`
    }).join('') || '<div class="netNote">还没有服务器专线，点「新增专线」开始配置。</div>'
  }

  function draw() {
    $('crumb').innerHTML = `<div class="devicePages" role="group" aria-label="切换设备和网络">
      ${['NPU','GPU','网络连接','网络出口'].map(p=>`<button data-network="page:${p}" aria-pressed="${page===p}">${p}</button>`).join('')}</div>`
    $('search').hidden = $('cards').hidden = $('tabs').hidden = true
    $('sync').style.marginLeft = 'auto'
    $('sync').title = '重新读取本机代理和路由'
    $('sync').innerHTML = ic('reset',15)+'刷新'
    if(page==='网络出口'){
      $('head').innerHTML=`<div class="head netHeading"><h1>网络出口</h1><small>${updated?'更新于 '+updated:''}</small>
        ${action('page:网络连接','管理连接','outline')}</div>`
      $('data').innerHTML=`<div id="network" class="pathPage">${data?.routing?routeView(data.routing,action,error||note):esc(error||'正在识别网络出口…')}</div>`
      return
    }
    if(page!=='网络连接'){
      $('sync').title='立即更新当前页面的设备'
      $('head').innerHTML=''
      $('data').innerHTML=`<div id="network">${data?hardwareView.view(page,page==='NPU'?data.containers:data.gpus,action,error||note):esc(error||'正在读取设备…')}</div>`
      return
    }
    $('head').innerHTML = `<div class="head netHeading"><h1>网络连接</h1>
      <small>${updated?'状态更新于 '+updated:''}</small>
      ${action('page:网络出口',ic('flow',15)+'网络出口','outline')}
      ${action('test',ic('play',14)+(pending==='test'?'检测中…':'检测外网'),'outline',!data)}</div>`
    const feedback = error || note || (!data ? '正在读取本机网络…' : '')
    $('data').innerHTML = `<div id="network">
      ${feedback?`<div class="netNote" role="status">${esc(feedback)}</div>`:''}
      ${data ? externalCards()+`
        <div class="netSub"><b>服务器专线</b><small>UniVPN Desktop 2</small>
          ${action('add','＋ 新增专线','primary')}</div>
        <div class="netServers">${serverRows()}</div>
        <div class="netHint">${ic('time',15)}${tested?'上次检测 '+tested+' · ':''}专线只检查本机路由。检测外网时才通过代理和外网 VPN 访问 Google。</div>` : ''}
      </div>`
  }
  return {connect, navigation, handle, render:draw, get active(){return active}}
})()
