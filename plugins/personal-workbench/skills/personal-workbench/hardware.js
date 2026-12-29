'use strict'
const hardwareView=(()=>{
  let api,seq=0,live=true,page='',entries={},redraw,suspended=false
  const chosen={},samples=new Map()
  const size=n=>{
    if(n==null)return '—'
    const unit=n>=2**40?4:n>=2**30?3:n>=2**20?2:n>=1024?1:0
    return +(n/1024**unit).toFixed(unit===4?2:1)+' '+['B','KiB','MiB','GiB','TiB'][unit]
  }
  const metric=(n,suffix)=>n==null?'—':Number(n)+suffix
  const ratio=(used,total)=>used==null||!total?null:100*used/total
  const gib=n=>n==null?'—':+(n/1024).toFixed(2)
  function bar(pct,kind=''){
    if(pct==null)return '<span class="track missing"></span>'
    const v=Math.max(0,Math.min(100,pct))
    return `<span class="track ${kind} ${v>=95?'red':v>=85?'amber':''}" role="meter" aria-valuenow="${Math.round(v)}" aria-valuemin="0" aria-valuemax="100"><i style="width:${v}%"></i></span>`
  }
  const sample=k=>samples.get(k)||{}
  function read(k,manual=false){
    const s=sample(k)
    if(s.busy || (s.blocked&&!manual))return
    s.busy=true
    s.token=String(++seq)
    s.start=Date.now()
    samples.set(k,s)
    if(manual)api.hardware(k,s.token)
    else api.monitor(k,s.token)
  }
  function poll(force=false){
    if(!page || suspended || document.hidden || (!force&&!live))return
    for(const k of Object.keys(entries)){
      const s=sample(k)
      if(force || !s.start || Date.now()-s.start>=15000)read(k)
    }
  }
  function connect(channel,draw){
    api=channel
    redraw=draw
    api.hardwareUpdate.connect(msg=>{
      const r=JSON.parse(msg)
      const pair=[...samples.entries()].find(([,s])=>s.token===r.token)
      if(!pair)return
      const [k,s]=pair
      s.busy=!!r.loading
      s.error=r.error||''
      s.blocked=/登录失败|待登录|指纹|已取消/.test(s.error)
      // Keep the last complete reading visible during slower driver queries.
      if(!s.busy || !s.data)s.data=r.data||null
      s.time=new Date().toLocaleTimeString('zh-CN',{hour12:false})
      if(page && entries[k])redraw()
    })
    setInterval(()=>poll(),1000)
    document.addEventListener('visibilitychange',()=>poll())
  }
  function state(s){
    if(s.error)return s.blocked?(/指纹/.test(s.error)?'待核对':'待登录'):/请先连接/.test(s.error)?'未连接':'离线'
    return s.data?'在线':s.busy?'检测中':'待检测'
  }
  function deviceName(cards){
    const groups=new Map()
    for(const c of cards){
      const k=c.model.replace(/^NVIDIA (GeForce )?/,'')
      if(!groups.has(k))groups.set(k,new Set())
      groups.get(k).add(c.id)
    }
    return [...groups].map(([m,ids])=>m+' × '+ids.size).join(' · ')
  }
  function stats(k,c,selected){
    const s=sample(k),d=s.data,cards=d?.cards||[]
    const title=c.direct?c.label:(c.label||c.alias)+' · '+c.host.split('.').slice(-2).join('.')
    const label=deviceName(cards)||(d?.notices?.length?'设备查询失败':d?'读取设备中…':c.model?'上次 '+c.model:'暂无设备数据')
    const low=d?.disks.find(x=>x.percent>=90 && x.path!=='/dev/shm')
    return `<button class="machine ${selected?'selected':''}" data-network="pick:${esc(k)}" aria-pressed="${selected}">
      <span><b>${esc(title)}</b><small class="${d?'up':s.error?'down':''}">${state(s)}</small></span>
      <span class="model">${esc(label)}</span>
      <span class="accessMode">${c.direct?(c.provider?'AutoDL · SSH 密码':'宿主机 · SSH 密码'):'容器免密'}</span>
      <span class="checked">${s.busy?'正在更新…':s.time?'检查于 '+s.time:'等待更新'}${low?`<span class="bad">磁盘 ${low.percent}%</span>`:''}</span></button>`
  }
  function cardsTable(cards){
    if(!cards?.length)return ''
    const gpu=cards.every(c=>c.kind==='GPU')
    const rows=cards.map(c=>{
      const chips=cards.some(o=>o!==c && o.kind===c.kind && o.id===c.id)
      const pct=ratio(c.used,c.total)
      return `<div class="accelerator">
        <b>${esc(c.kind)} ${esc(c.id)}${chips?'.'+esc(c.chip):''}</b>
        <div class="reading" title="${pct==null?'':pct.toFixed(2)+'%'}">${bar(pct)}<span>${c.used>0&&c.used<10?Number(c.used)+' MiB':gib(c.used)} / ${gib(c.total)}</span></div>
        <div class="reading util">${bar(c.util,'green')}<span>${metric(c.util,'%')}</span></div>
        <strong>${gib(c.free)}</strong><span>${metric(c.temp,' °C')}</span>
        ${gpu?`<span>${pct==null?'—':pct>0&&pct<0.1?'&lt;0.1%':pct.toFixed(1)+'%'}</span>`:
          `<span class="${c.health==='OK'?'up':'bad'}">${esc(c.health||'—')}</span>`}</div>`
    }).join('')
    return `<div class="accelerator colheads"><span>卡号</span><span>显存占用 / 总量 (GiB)</span><span>计算利用率</span>
      <span>可用 (GiB)</span><span>温度</span><span>${gpu?'显存占比':'健康'}</span></div>${rows}`
  }
  function resources(d,host){
    const m=d.memory
    const line=(name,info,pc,desc)=>`<div class="capacity"><span>${name}</span><b class="${pc>=90?'bad':''}">${info}</b>${bar(pc)}<small>${desc}</small></div>`
    const memory=(host?'':line('容器内存',size(m.current),ratio(m.current,m.limit),m.unlimited?'未单独限额 · 含缓存':'上限 '+size(m.limit)+' · 含缓存'))+
      line('系统内存',size(m.available)+' 可用',m.available!=null&&m.total?100*(1-m.available/m.total):null,'总量 '+size(m.total))
    const disks=d.disks.map(x=>line(x.work?'工作目录':x.path==='/'?'根目录':x.path==='/dev/shm'?'共享内存':'数据盘',
      size(x.free)+' 可用',x.percent,`<span title="${esc(x.path)}">${x.percent>=90?'空间紧张 · ':''}已用 ${x.percent}% / ${size(x.total)}</span>`)).join('')
    return `<div class="capacities">${memory+disks}</div>
      <div class="meterFoot">条形图表示已用比例 · 工作目录 ${esc(d.disks.find(x=>x.work)?.path||'—')} 与其他路径可能共用空间。${d.cards?.some(c=>c.kind==='GPU')?'显存可用量按驱动报告显示。':''}</div>`
  }
  function view(kind,items,action,feedback){
    page=kind
    entries=items
    poll()
    const ids=Object.keys(entries)
    const selected=entries[chosen[kind]]?chosen[kind]:ids[0]
    const c=entries[selected],s=sample(selected),d=s.data
    const count=ids.filter(k=>sample(k).data).length
    const tabs=ids.map(k=>stats(k,entries[k],k===selected)).join('')
    const top=`<div class="monitorHeading"><h1>${kind} 监控</h1>
      <small>${count} / ${ids.length} 在线</small>
      <button data-network="live" class="live ${live?'on':''}" title="暂停或继续自动刷新">${live?'每 15 秒刷新 · 暂停':'已暂停 · 继续'}</button>
      ${action('ssh:add:'+kind,'＋ 容器免密','outline')}
      ${action('host:'+kind+':','＋ 宿主机 SSH','primary')}</div>
      ${feedback?`<div class="netNote">${esc(feedback)}</div>`:''}`
    if(!c)return top+'<div class="netNote">暂无设备入口。</div>'
    let tools=c.direct?action('ssh:copyHost:'+selected,'复制命令','link')+
        action('host:'+kind+':'+selected,'设置','outline')+action('forgetGpu:'+selected,'清除登录','link')+
        (/待登录|已取消/.test(s.error||'')?action('signin:'+selected,'登录','primary'):''):
      action('ssh:copy:'+selected,'复制命令','link',c.state!=='已验证')+
        (c.existing?action('recheck:'+selected,'复检','outline'):action('ssh:remove:'+selected,'撤销','outline'))
    const title=c.direct?c.container:c.container+' · '+c.host
    const desc=c.direct?c.user+' · '+c.adapter+' · '+(c.provider?'AutoDL SSH 环境':'宿主机密码登录'):'ssh '+c.alias+' · '+(c.user||'默认用户')+' · '+c.cid.slice(0,12)
    const notices=[s.error,...(d?.notices||[])].filter(Boolean)
    return top+`<div class="machineTabs">${tabs}</div>
      <article class="monitorPanel">
        <div class="machineInfo"><div><b>${esc(title)}</b><small>${esc(desc)}</small></div>
          <small>${d?'采样于 '+esc(d.time):state(s)}</small>${tools}</div>
        ${notices.map(t=>`<div class="deviceWarning">${esc(t)}</div>`).join('')}
        ${d?cardsTable(d.cards)+resources(d,c.direct&&!c.provider):''}
        ${s.busy&&!d?.cards?'<div class="hwWait">正在通过 SSH 读取设备状态…</div>':''}
      </article>`
  }
  function handle(key){
    const [op,k]=key.split(':')
    if(op==='pick'){chosen[page]=k;if(!sample(k).busy&&live&&Date.now()-(sample(k).start||0)>8000)read(k)}
    else if(op==='live'){live=!live;if(live)poll(true)}
    else if(op==='signin'){read(k,true)}
    else if(op==='now'){poll(true)}
    else return false
    redraw()
    return true
  }
  function cleared(k){samples.delete(k);if(page&&entries[k])read(k)}
  function changed(kind,old,k){
    samples.delete(old)
    delete entries[old]
    chosen[kind]=k
  }
  return {connect,view,handle,cleared,changed,suspend(value){suspended=value},leave(){page='';entries={}}}
})()

