'use strict'
function mountSetup(){
  const dialog=$('setup'), entry=$('guide-entry')
  const sites=['GitCode','GitHub']
  const labels=[...sites,'网络与网关','检查设置']
  const tip=['连接代码平台','连接代码平台','按需添加连接','确认并进入工作台']
  const text=(s)=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
  let api, bridge, after, profile, feedback='', locked=false, advanced=false, preferred=''
  const button=(name,label,cls='',disabled=false)=>
    `<button type="button" data-setup="${name}" class="${cls}" ${disabled?'disabled':''}>${label}</button>`
  const arrow=ic('right',16)
  const check=ic('check',16)
  const next=(name,label)=>button(name,label+arrow,'su-main')
  const heading=(title,desc)=>`<h1 id="setup-title" tabindex="-1">${title}</h1><p class="su-sub">${desc}</p>`
  const logo=(site,size=26)=>site==='GitHub'?
      `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.7"><path d="M9 21v-3c0-1 .2-1.6.8-2.2-4-.4-6.1-2.4-6.1-6 0-1.6.5-2.8 1.4-3.7-.4-1.1-.3-2.4.2-3.7 1.7.1 2.9.8 4.1 1.6a15 15 0 0 1 5.2 0c1.2-.8 2.4-1.5 4.1-1.6.5 1.3.6 2.6.2 3.7.9.9 1.4 2.1 1.4 3.7 0 3.6-2.1 5.6-6.1 6 .6.6.8 1.2.8 2.2v3M9 19c-2.6 1-4.4-.2-5-1.6-.3-.5-.7-1-1.4-1.3"/></svg>`:ic('code',size)
  const tile=(p,s=26)=>`<span class="su-tile ${p}">${sites.includes(p)?logo(p,s):ic(p,s)}</span>`
  const verified=p=>profile.accounts[p]?.state==='verified'
  const home=()=>[preferred,profile.home,...sites].find(p=>sites.includes(p)&&verified(p))
  const stateName=a=>({detecting:'检测程序',downloading:'正在下载',cancelling:'正在取消',checking:'检测登录',verified:'已验证',missing:'可按需下载',authorizing:'等待授权',
                         failed:'待检查',signedOut:'未登录'}[a?.state]||'未设置')
  function netSaved(){
    const n=profile.network
    return n.company?.count||n.server?.count||n.clash
  }
  function sidebar(){
    const {step,accounts}=profile
    return `<div class="su-rail"><div class="su-brand"><img src="logo.svg" alt=""><span>Personal Workbench</span></div>
      <div class="su-intro">设置向导</div>
      <nav aria-label="设置步骤">${labels.map((title,i)=>{
        const done=i<2?verified(title):i===2&&step===3
        const desc=i<2?(done||i===step||accounts[title]?.state==='authorizing'?stateName(accounts[title]):i<step?'稍后设置':tip[i]):
          i===2&&step===3?(netSaved()?'已检查配置':'使用当前网络'):tip[i]
        return `<button type="button" class="su-step ${done?'is-done':''}" data-setup="go-${i}" ${i===step?'aria-current="step"':''}>
          <span class="su-no">${done?check:i+1}</span><span><b>${title}</b><small>${desc}</small></span></button>`
      }).join('')}</nav>
      <div class="su-progress">${ic('save',16)}<span>进度保存在本机<br>可随时从侧栏继续设置</span></div></div>`
  }
  function loginPage(){
    const p=sites[profile.step], a=profile.accounts[p], s=a.state, good=verified(p)
    const preparing=s==='detecting', loading=s==='downloading'||s==='cancelling'
    const wait=['authorizing','checking','detecting'].includes(s)||loading, missing=s==='missing'
    const type=p==='GitCode'?'gc.exe':'gh.exe'
    const name=`${p} CLI${a.version?' '+text(a.version):''}`
    const problem={
      denied:'平台拒绝了请求（403）。请检查账号访问权限，再重新检测。',
      limited:'平台请求过于频繁（429）。稍等片刻，再重新检测。',
      invalid:'无法运行当前程序，请重新选择官方客户端。',
      network:'暂时无法访问平台。检查网络后重试，或先到第 3 步配置网关。'
    }
    const installIssue={
      incompatible:`找到同名文件，但它没有通过 ${p} CLI 版本检查。`,
      network:'下载没有完成。请检查网络后重试，也可以选择本机已有程序。',
      integrity:'文件校验未通过，已停止安装。请重试或选择可信的本机程序。',
      storage:'无法写入个人目录，请检查权限和剩余空间，或选择本机程序。',
      cancelled:'已取消下载。稍后也可以重新检测。',
      error:'暂时无法获取工具。请重试或选择本机已有程序。'
    }
    const percent=Math.min(100,Math.max(0,Number(a.percent)||0))
    const desc={
      verified:`已验证账号 ${text(a.login)}`,
      authorizing:'请在官方窗口完成登录，回来后会自动检测。',
      signedOut:a.interrupted?'上次登录没有完成，可以重新登录。':a.origin==='managed'?
        `已就绪 · ${name}，可直接登录。`:`已在本机找到 ${name}，无需下载。`,
      missing:installIssue[a.reason]||`未检测到 ${p} CLI。电脑上已有程序的话，可以手动选择。`,
      checking:`已检测到 ${name}，正在核对账号…`,
      detecting:`正在查找 ${p} CLI，检查本机版本…`,
      downloading:percent===100?'正在校验下载文件与程序版本…':`正在下载 ${p} CLI ${text(a.downloadVersion)} · ${percent}%`,
      cancelling:'正在停止下载…',
      failed:problem[a.reason]||problem.network
    }[s]
    const badge=`<span class="su-badge ${good?'su-ok':s==='failed'||missing?'su-warn':''}">${good?check:wait?'<span class="su-spinner"></span>':''}${stateName(a)}</span>`
    const intro=p==='GitCode'?'登录后，按仓库查看你的 PR、Issue、评审邀请和 @我的消息。':
      '两个平台的仓库和通知分开显示。只用 GitCode 可以跳过这一步。'
    const two=good?
        [a.partial?'账号已验证，部分内容还未同步。可在工作台刷新重试。':'进入工作台后，可在左上角切换平台。','需要更换账号时，在“账号与 CLI”里重新登录。']:
        missing?[`已有程序就选择 ${type}。刚安装完成可以点“重新检测”。`,
          `没有安装时，点“下载并使用”获取官方版本 ${text(a.downloadVersion)}。`]:
        [p==='GitHub'?'按登录窗口提示打开浏览器。若询问连接方式，可选 HTTPS。':
          '按登录窗口提示打开浏览器，使用你的 GitCode 账号登录。',
          '若窗口显示一次性代码，在官方网站输入。授权后会自动检测。']
    const hint=a.reason==='network'&&s==='failed'?button('go-2','先设置网络 '+arrow,'su-link'):''
    const action=good?next('next',profile.step===0?'下一步，连接 GitHub':'下一步，设置网络'):
      loading?button('stop-fetch',s==='cancelling'?'正在取消…':'取消下载','su-outline',s==='cancelling'):
      missing?button('download',`下载并使用 · ${text(a.mb)} MB`,'su-main'):
      s==='failed'&&a.reason==='invalid'?button('choose','选择 '+type,'su-main'):
      button('login',wait?(s==='authorizing'?'等待登录…':'正在检测…'):`登录 ${p} ↗`,'su-main',wait)
    const tools=loading||preparing?'':`<div class="su-tools">
        ${missing?button('choose','选择本机程序…','su-outline'):button('expand','更多选项 '+ic(advanced?'up':'down',15),'su-subtle')}
        ${missing&&a.reason&&a.reason!=='missing'?button('official','官方发布页 ↗','su-link'):hint}
        ${wait?'':button('check',ic('reset',14)+'重新检测','su-link')}
      </div>`
    const more=advanced&&!missing&&!wait?`<div class="su-extra">
        ${button('choose','选择 '+type,'su-link')}${button('login','重新登录','su-link')}
        ${button('official','官方发布页 ↗','su-link')}</div>`:''
    const note=missing||loading?'下载只保存在当前用户的本地工具目录，不修改系统 PATH。':
      preparing?'只检查本机程序。缺少时会先让你选择是否下载。':'登录由官方客户端处理。请勿在聊天中发送令牌或验证码。'
    const steps=loading||preparing?`<div class="su-progress-area">
        <progress aria-label="检测或下载命令行工具" ${loading?'value="'+percent+'"':''} max="100"></progress>
        <small>${loading?'下载完成后会自动检测账号。离开这一步会停止下载。':'优先使用你已选择或安装的程序。'}</small></div>`:
       `<div class="su-instructions">${two.map((line,i)=>`<div><span>${good?check:i+1}</span>${line}</div>`).join('')}</div>`
    return `${heading(`连接 ${p}`,intro)}
      <div class="su-account">
        <div class="su-identity">${tile(p)}<div class="su-account-info"><strong>${p}</strong><span>${desc}</span></div>${badge}</div>
        ${steps}
      </div>${tools}${more}
      ${good?'':`<div class="su-private">${ic('review',16)}${note}</div>`}
      <div class="su-actions">${profile.step?button('back','上一步','su-back'):''}<span class="push"></span>
        ${!good?button('skip','暂不使用 '+p,'su-subtle'):''}${action}</div>`
  }
  function networkPage(){
    const n=profile.network
    const clashNote=n.clashSkipped?'可随时从“设备与网络”补选程序。':n.clash?'已选择程序。节点仍在 FlClash 中管理。':
      n.clashFound?'已检测到本机程序，可以确认位置或跳过。':'未检测到程序。没有安装可以直接跳过。'
    const clashRow=`<div class="su-line su-clash">${tile('arrange',21)}<div><strong>FlClash</strong>
      <span class="su-option">${n.clashSkipped?'已跳过':n.clash?'已选择':'可选'}</span><small>${clashNote}</small></div>
      ${!n.clashSkipped?button('skipClash','跳过','su-link'):''}
      ${button('clash',n.clash?'重新选择…':n.clashFound&&!n.clashSkipped?'确认程序…':'选择程序…','su-outline')}</div>`
    const row=(kind,icon,title,help,configure)=>{
      const value=n[kind], count=value?.count||0
      const missing=!value?.engine
      const state=count?`已保存 ${count} 条`:''
      const note=missing?(kind==='server'?'可先保存。连接专线还需安装 UniVPN Desktop 2。':'未找到公司外网引擎，请重新解压完整安装包。'):
        value?.invalid?'存在不可读的配置，请到“设备与网络”检查。':help
      return `<div class="su-line">${tile(icon,21)}<div><strong>${title}</strong>
        ${state?`<span class="su-saved">${check}${state}</span>`:''}<small class="${missing||value?.invalid?'su-alert':''}">${note}</small></div>
        ${button(kind,count?'再添一条':configure,'su-outline')}</div>`
    }
    const problem=!n.vault?'缺少 Windows 凭据组件，请使用完整安装包。':!n.monitor||!n.helper?'网络组件不完整，请使用完整安装包。':''
    return `${heading('设置网络与网关','按需要添加，可以选多项。只用当前网络就直接继续。')}
     <div class="su-lines">
     ${row('company','flow','公司外网','填写 VPN 网关、账号和密码。','配置网关')}
     ${row('server','chip','服务器专线','填写 VPN 信息和服务器 IP，可选 SSH 账号。','添加专线')}
     ${clashRow}</div>
     <div class="su-private ${problem?'su-alert':''}">${ic('review',16)}${problem||'保存不会切换网络。连接时再按提示输入短信验证码。'}</div>
     <div class="su-actions">${button('back','上一步','su-back')}<span class="push"></span>
     ${next('next',netSaved()?'检查设置':'使用当前网络，继续')}</div>`
  }
  function review(){
    const n=profile.network, chosen=sites.filter(verified), entries=[]
    if(n.company?.count)entries.push(`公司外网 ${n.company.count} 条`)
    if(n.server?.count)entries.push(`专线 ${n.server.count} 条`)
    if(n.clash)entries.push('FlClash')
    if(n.clashSkipped){
      if(!entries.length)entries.push('沿用当前网络')
      entries.push('FlClash 已跳过')
    }
    const hasVPN=n.company?.count||n.server?.count
    const trouble=n.server?.count&&!n.server?.engine?'专线需安装 UniVPN Desktop 2 才能连接。':
      n.company?.count&&!n.company?.engine?'缺少公司外网引擎，请重新解压完整安装包。':
      hasVPN&&(!n.vault||!n.monitor||!n.helper)?'还需安装完整的网络组件。':''
    const rows=sites.map((site,i)=>{
      let a=profile.accounts[site],good=verified(site)
      const hint=good?`@${text(a.login)}${a.partial?' · 部分内容未同步':''}`:
        a.state==='signedOut'?'可稍后登录':stateName(a)
      const edit=chosen.length===2?button('home-'+i,home()===site?check+'先看此平台':'设为首页',home()===site?'su-selected':'su-link'):
        button('go-'+i,good?'查看':'去设置','su-link')
      return `<div class="su-line">${tile(site,20)}<div><strong>${site}</strong><small>${hint}</small></div>
       ${good?`<span class="su-saved">${check}已验证</span>`:''}${edit}</div>`
    }).join('')
    const title=chosen.length?'检查你的设置':'还没有连接代码平台'
    const sub=chosen.length===2?'选择进入工作台时先看的平台。两个账号会分别同步。':
      chosen.length?'可以先用已登录的平台，其他项目随时能在侧栏继续设置。':'连接任意一个平台，就能查看 PR 和 Issue。也可以稍后再配置。'
    const note=trouble||(hasVPN?'下一步到“设备与网络”选择连接，按提示完成验证。':'引导没有更改系统代理或默认网络。')
    return `${heading(title,sub)}<div class="su-lines">${rows}
      <div class="su-line">${tile('flow',20)}<div><strong>网络与网关</strong><small>${entries.length?entries.join(' · '):'沿用当前网络'}</small></div>
      ${hasVPN?'<span class="su-quiet">已保存，未测试</span>':''}${button('go-2','去设置','su-link')}</div></div>
      <div class="su-private ${trouble?'su-alert':''}">${ic('review',16)}${note}</div>
      <div class="su-actions">${button('back','上一步','su-back')}<span class="push"></span>
      ${hasVPN?button('network','去连接网络','su-link'):!chosen.length?button('later','先进入工作台','su-link'):''}
      ${chosen.length?next('finish','进入 '+home()+' 工作台'):next('go-0','连接账号')}</div>`
  }
  function receive(raw){
    const previous=profile
    profile=JSON.parse(raw)
    document.body.classList.remove('gp-starting')
    entry.hidden=false
    entry.innerHTML=ic('book')+(profile.mode==='paused'?'继续设置':'设置向导')
    entry.classList.toggle('pending',profile.mode==='paused')
    if(profile.mode!=='active'){
      if(dialog.open)dialog.close()
      dialog.replaceChildren()
      return
    }
    const moving=previous?.step!==profile.step||!dialog.open
    const active=document.activeElement?.dataset.setup
    const offset=dialog.querySelector('.su-body')?.scrollTop||0
    if(moving){advanced=false;feedback=''}
    const step=profile.step
    const content=step<2?loginPage():step===2?networkPage():review()
    dialog.innerHTML=`<div class="su-frame">${sidebar()}<div class="su-page">
      <div class="su-top"><span>${api.demo?'演示模式　·　示例数据':'首次设置'}　${step+1} / 4</span>${button('later','稍后设置 '+ic('x',15),'su-subtle')}</div>
      <div class="su-body"><div class="su-content">${content}
      <div id="su-feedback" role="status" aria-live="polite">${text(feedback)}</div></div></div></div></div>`
    if(!dialog.open)dialog.showModal()
    if(moving)$('setup-title').focus({preventScroll:true})
    else{
      if(active)dialog.querySelector(`[data-setup="${active}"]`)?.focus({preventScroll:true})
      dialog.querySelector('.su-body').scrollTop=offset
    }
  }
  function open(step){
    if(locked)return
    locked=true
    api.go(step,raw=>{locked=false;receive(raw)})
  }
  function leave(target){
    if(locked)return
    locked=true
    api.leave(target?(home()||''):'',raw=>{
      locked=false
      receive(raw)
      if(!dialog.open)after(target)
    })
  }
  function click(key){
    if(locked)return
    const s=profile.step, site=sites[s]
    if(key.startsWith('go-'))return open(Number(key.slice(3)))
    if(key==='back')return open(s-1)
    if(key==='next'||key==='skip')return open(s+1)
    if(key.startsWith('home-')){
      preferred=sites[Number(key.slice(5))]
      return receive(JSON.stringify(profile))
    }
    if(key==='later')return leave('')
    if(key==='finish')return leave(home())
    if(key==='network')return leave('network')
    if(key==='expand'){advanced=!advanced;return receive(JSON.stringify(profile))}
    if(key==='download')return api.download(site)
    if(key==='stop-fetch')return api.cancelDownload(site)
    if(key==='official')return api.official(site)
    if(key==='choose')return bridge.choose(site)
    if(key==='check')return bridge.refresh(site)
    if(key==='login')return bridge.login(site)
    if(['company','server','clash','skipClash'].includes(key)){
      locked=true
      api.configure(key,result=>{
        locked=false
        feedback=({company:'公司外网已保存。',server:'服务器专线已保存。',clash:'已选择 FlClash。',skipped:'',busy:'请等当前网络操作结束再试。',cancel:'',
          incomplete:'仅保存了网关，登录信息未保存。请到“设备与网络”打开对应连接的设置并补充账号。'})[result]??'无法打开设置，请检查安装包是否完整。'
        api.start(receive)
      })
    }
  }
  dialog.addEventListener('click',e=>{
    e.stopPropagation()
    const el=e.target.closest('button[data-setup]')
    if(el&&!el.disabled)click(el.dataset.setup)
  })
  dialog.addEventListener('cancel',e=>{e.preventDefault();leave('')})
  entry.onclick=e=>{e.stopPropagation();open(profile?.mode==='paused'?profile.step:0)}
  return {open,connect(channel,backend,done){
    api=channel;bridge=backend;after=done
    if(!api){document.body.classList.remove('gp-starting');return}
    api.changed.connect(receive)
    api.start(raw=>{
      receive(raw)
      if(!api.demo)requestAnimationFrame(()=>window.chrome.webview.postMessage('ready'))
    })
  }}
}
