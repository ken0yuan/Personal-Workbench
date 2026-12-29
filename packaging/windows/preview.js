const $=s=>document.getElementById(s);
(function previewOnly(){
  const $=s=>document.getElementById(s)
  const fresh=()=>({state:'signedOut',origin:'local',version:'0.19.0',login:'',partial:false,interrupted:false})
  const fake={mode:'active',step:0,home:'',accounts:{GitCode:fresh(),GitHub:fresh()},
    network:{company:{count:0,engine:true},server:{count:0,engine:true},clash:false,monitor:true,vault:true,helper:true}}
  fake.accounts.GitHub={...fresh(),state:'missing',version:'',downloadVersion:'2.108.0',mb:14.7,reason:'missing'}
  let notify,timer
  const show=fn=>fn(JSON.stringify(fake))
  const overlay=$('demo-panel')
  function confirmSample(title,content,cta,fn){
    overlay.innerHTML=`<h2>${title}</h2><p>这是离线演示，所有资料均为示例。</p>${content}
      <div class="demo-actions"><button value="cancel">取消</button><button class="accept" value="ok">${cta}</button></div>`
    overlay.returnValue='cancel'
    overlay.onclose=()=>fn(overlay.returnValue==='ok')
    overlay.onclick=e=>{if(e.target.tagName==='BUTTON')overlay.close(e.target.value)}
    overlay.showModal()
  }
  const field=(name,value)=>`<div class="mock-field"><span>${name}</span><b>${value}</b></div>`
  const information=msg=>confirmSample('试用说明',`<p>${msg}</p>`,'知道了',()=>{})
  function stop(){
    clearInterval(timer)
    for(const a of Object.values(fake.accounts))if(a.state==='downloading'){
      Object.assign(a,{state:'missing',reason:'cancelled',percent:0})
    }
  }
  function previewClash(f){
    const n=fake.network
    let selected=n.clashFound
    overlay.innerHTML=`<h2>选择 FlClash 程序</h2>
      <p>离线演示。点“模拟浏览”选择示例程序，也可以直接跳过。</p>
      <div class="mock-field"><span>本机程序</span><b id="sample-path"></b></div>
      <p>只演示保存路径，实际不会运行 FlClash 或修改系统代理。</p>
      <div class="demo-actions"><button id="demo-browse">模拟浏览…</button><button value="skip">这次跳过</button>
      <button value="cancel">取消</button><button class="accept" value="ok">使用此程序</button></div>`
    const update=()=>{
      $('sample-path').textContent=selected?'D:\\Apps\\FlClash\\FlClash.exe':'未检测到程序'
      overlay.querySelector('.accept').disabled=!selected
    }
    update()
    overlay.returnValue='cancel'
    overlay.onclick=e=>{
      if(e.target.id==='demo-browse'){selected=true;update()}
      else if(e.target.tagName==='BUTTON')overlay.close(e.target.value)
    }
    overlay.onclose=()=>{
      if(overlay.returnValue==='skip'){n.clash=false;n.clashSkipped=true;f('skipped')}
      else if(overlay.returnValue==='ok'&&selected){n.clashFound=n.clash=true;n.clashSkipped=false;f('clash')}
      else f('cancel')
    }
    overlay.showModal()
  }
  const guide={
    demo:true,
    changed:{connect(f){notify=f}},
    start:f=>show(f),
    go(i,f){if(i!==fake.step)stop();fake.step=i;fake.mode='active';show(f)},
    leave(p,f){stop();fake.mode=p?'done':'paused';fake.home=p;show(f)},
    official:()=>information('正式版可以打开官方发布页。这里不会访问网络。'),
    download(p){
      const a=fake.accounts[p]
      Object.assign(a,{state:'downloading',percent:0});show(notify)
      timer=setInterval(()=>{
        a.percent+=10
        if(a.percent>100){
          clearInterval(timer)
          Object.assign(a,{state:'signedOut',origin:'managed',version:a.downloadVersion,reason:''})
        }
        show(notify)
      },170)
    },
    cancelDownload(){stop();show(notify)},
    configure(k,f){
      if(k==='clash')return previewClash(f)
      if(k==='skipClash'){fake.network.clash=false;fake.network.clashSkipped=true;f('skipped');return}
      const external=k==='company', server=k==='server'
      const t=external?'公司外网':server?'服务器专线':'FlClash'
      const fields=external||server?
        field('连接别名',external?'公司办公网':'研发专线')+field('VPN 网关','vpn.example.com:443')+
        field('VPN 账号','demo')+field('VPN 密码','••••••••')+(server?field('服务器 IP','192.0.2.18')+field('SSH 账号','可选，示例 developer'):''):
        field('本机程序','FlClash.exe')
      confirmSample('示例设置 · '+t,fields,'使用示例配置',ok=>{
        if(ok){
          if(k==='clash')fake.network.clash=true
          else fake.network[k].count++
        }
        f(ok?k:'cancel')
      })
    }
  }
  const actions={
    login(p){
      const a=fake.accounts[p]
      a.state='authorizing';show(notify)
      confirmSample('示例登录 · '+p,field('示例账号',p==='GitCode'?'demo-gc':'demo-gh')+
        '<p>正式使用时，官方客户端会打开浏览器进行授权。这里可模拟成功或取消。</p>','模拟授权成功',ok=>{
        if(ok)Object.assign(a,{state:'verified',interrupted:false,login:p==='GitCode'?'demo-gc':'demo-gh'})
        else Object.assign(a,{state:a.login?'verified':'signedOut',interrupted:true})
        show(notify)
      })
    },
    choose:p=>confirmSample('选择本机程序',field('示例文件',p==='GitHub'?'gh.exe':'gc.exe'),'使用示例程序',ok=>{
      if(ok){Object.assign(fake.accounts[p],{state:'signedOut',origin:'saved',version:p==='GitHub'?'2.97.0':'0.19.0',reason:''});show(notify)}
    }),
    refresh(p){
      const a=fake.accounts[p],state=a.state
      a.state='checking';show(notify)
      setTimeout(()=>{a.state=state;show(notify)},400)
    }
  }
  const wizard=mountSetup()
  wizard.connect(guide,actions,(where)=>{
    $('demo-end').hidden=false
    $('demo-title').textContent=!where?'设置已暂停':where==='network'?'下一步，选择已保存的连接':'准备进入 '+where+' 工作台'
    $('demo-body').textContent=!where?'点“继续设置”返回刚才那一步。本演示关闭后重置。':
      where==='network'?'正式使用时，你会看到网络连接页。选择连接后，再在本机窗口完成验证。':
        '你已走完新手设置。实际工作台会在这里显示你的 PR、Issue 和 @我的消息。'
  })
  $('restart').onclick=()=>location.reload()
})();
