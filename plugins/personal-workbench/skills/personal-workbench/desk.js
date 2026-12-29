'use strict'
const $=s=>document.getElementById(s)
Object.assign(paths,{pr:'M6 8v8M6 4a2 2 0 1 1-.01 4A2 2 0 0 1 6 4M6 16a2 2 0 1 1-.01 4A2 2 0 0 1 6 16M18 4a2 2 0 1 1-.01 4A2 2 0 0 1 18 4M18 8c0 8-12 1-12 8',issue:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M14 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0',mail:'M3 5h18v14H3zM3 6l9 7 9-7'})
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const states={merged:'已合入',open:'开放中',closed:'已关闭',draft:'草稿',locked:'已锁定',unknown:'待确认',mention:'@我',team_mention:'@团队',review_requested:'邀请评审',author:'我的动态',comment:'评论',assign:'指派给我',ci_activity:'CI 动态',subscribed:'订阅',state_change:'状态变化',pull_request:'PR 动态',issue:'Issue 动态',pipeline_alert:'流水线'}
const names={pr:'我的 PR',issue:'我的 Issue',assigned:'指派给我',review:'待我评审',inbox:'全部通知',mention:'@我'}
const platforms=['GitCode','GitHub']
const views=new Map()
let backend,model={info:{},paths:{},busy:[],rows:[]},tab='pr',repo='',site='',status='',settings=false,unread=false
function btn(k,v,label,active=false,cls=''){
 return `<button data-${k}="${esc(v)}" class="${active?'on ':''}${cls}">${label}</button>`
}
function select(id,all,values,value){
 return `<select id="${id}" aria-label="${all}"><option value="">${all}</option>${values.map(s=>`<option value="${esc(s)}" ${s===value?'selected':''}>${esc(states[s]||s)}</option>`).join('')}</select>`
}
const dot=(cls='')=>`<i class="${cls}"></i>`
const badge=n=>`<em>${n}</em>`
const tone=(s,k)=>s==='open'&&k==='pr'?'review':(['open','draft','merged','mention','team_mention','review_requested'].includes(s)?s:'closed')
function panel(k,rows){
 const group=rows.filter(r=>r.kind===k),total=group.length
 const counts=['open','draft','merged','closed','locked','unknown'].map(s=>[s,group.filter(r=>r.state===s).length]).filter(a=>a[1])
 return `<div class="ticketPanel ${tab===k?'selected':''}" data-tab="${k}"><div class="totals"><span class="ticketIcon ${k}">${ic(k,20)}</span>${k==='pr'?'PR':'Issue'}<strong>${total}</strong><span class="push muted">${ic('right',14)}</span></div>
 <div class="stripe">${counts.map(([s,n])=>`<a class="${tone(s,k)}" data-pick="${k}.${s}" style="flex:${n}" title="${states[s]} ${n}"></a>`).join('')}</div>
 <div class="counts">${counts.map(([s,n])=>`<a class="${tone(s,k)} ${tab===k&&status===s?'marked':''}" data-pick="${k}.${s}">${dot()}${states[s]} <b>${n}</b></a>`).join('')||'<small>暂无记录</small>'}</div></div>`
}
const date=s=>{let d=new Date(s);return isNaN(d)?'—':d.toLocaleDateString('sv-SE')}
function line(r){
 const note=r.kind==='inbox',t=esc(r.title),who=esc(r.actor),num=r.num?(r.site==='GitCode'&&r.kind==='pr'?'!':'#')+esc(r.num):''
 return `<tr ${r.url?'data-url="'+esc(r.url)+'" tabindex="0"':''} title="${t}"><td><div class="row1">${note&&r.unread?dot('blue'):''}${num?'<span class="number">'+num+'</span>':''}<span class="clip">${t}</span></div>${note?`<small>${who?'@'+who+' · ':''}${r.unread?'未读':'已读'}</small>`:''}</td>
 <td><span class="ticketStatus ${tone(r.state,r.kind)}">${dot()}${esc(states[r.state]||'动态')}</span></td><td><div class="clip" title="${esc(r.repo)}">${esc(r.repo)}</div><small>${r.site}</small></td><td>${date(r.stamp)}</td><td><button data-digest="${esc(r.uid)}" data-kind="${esc(r.kind)}" class="ask" title="用 ${engine} 总结选中记录，将可读正文、评论与文件名交给该 AI 处理"><span>✦</span> AI 总结</button></td></tr>`
}
function render(){
 const {rows,info,paths:files,busy}=model
 const waiting=busy.includes(site), data=rows.filter(r=>r.site===site)
 $('sites').innerHTML=platforms.map(p=>btn('site',p,p,p===site)).join('')
 $('repoTitle').textContent=site+' 仓库'
 const repos=[...new Set(data.map(r=>r.repo))].sort()
 if(repo&&!repos.includes(repo)&&!waiting)repo=''
 const scoped=data.filter(r=>!repo||repo===r.repo)
 const list=k=>scoped.filter(r=>k==='mention'?r.kind==='inbox'&&r.state==='mention':r.kind===k)
 const n=k=>list(k).length
 const general=['pr','issue','assigned','review'].includes(tab)
 $('nav').innerHTML=btn('tab','pr',ic('grid')+'PR / Issue 控制台',!settings&&general)+btn('tab','mention',ic('user')+'@我'+badge(list('mention').filter(r=>r.unread).length),!settings&&tab==='mention')+btn('tab','inbox',ic('mail')+'消息中心'+badge(list('inbox').filter(r=>r.unread).length),!settings&&tab==='inbox')+btn('config','open',ic('settings')+'账号与 CLI',settings)
 $('repos').innerHTML=btn('repo','',ic('input')+'全部 '+site+' 仓库',!repo)+repos.map(v=>btn('repo',v,ic('folder',15)+`<span class="clip" title="${esc(v)}">${esc(v)}</span>`,repo===v)).join('')
 const label=p=>info[p]?.login|| (busy.includes(p)?'连接中':files[p]?'未连接':'未配置')
 $('conn').innerHTML=btn('config',site,dot(info[site]?.login?'good':waiting?'':'bad')+site+`<small class="clip push">${esc(label(site))}</small>`)
 networkView.navigation()
 if(networkView.active) return networkView.render()
 $('sync').style.marginLeft=''
 $('sync').title='检查账号并刷新数据。通知遵循 60 秒轮询间隔。'
 const title=settings?'账号与 CLI':general?'PR / Issue 控制台':tab==='mention'?'@我的消息':'消息中心'
 $('crumb').innerHTML='Personal Workbench '+ic('right',13)+site+ic('right',13)+' <b>'+title+'</b>'
 $('sync').innerHTML=ic('reset',15)+(waiting?'同步中':'刷新')
 $('cards').hidden=$('tabs').hidden=$('search').hidden=settings
 const all=[site],connected=all.filter(p=>info[p]?.login)
 const warning=all.filter(p=>!info[p]?.login&&!busy.includes(p))
 const issues=all.flatMap(p=>Object.values(info[p]?.errors||{}).filter(s=>info[p]?.login).map(s=>p+' '+s))
 const limited=Object.entries(info[site]?.limited||{}).filter(([k,v])=>v).map(([k])=>k==='inbox'?'通知仅统计最近 '+data.filter(r=>r.kind==='inbox').length+' 条':names[k]+' 仅统计已加载项').join(' · ')
 const synced=connected.map(p=>info[p]?.time).filter(Boolean).sort().at(-1)
 $('head').innerHTML=`<div class="head"><h1>${title}</h1></div><div class="summary">${settings?'复用本机 CLI 登录，工作台不保存访问令牌。':esc(repo||site+' 全部仓库')+' · '+(synced?'最近同步 '+synced:waiting?'正在同步':'等待连接')+(warning.length?btn('config','open',warning.join('、')+' 未连接 '+ic('right',12),false,'link'):'')+(limited?'<span>'+esc(limited)+'</span>':'')}</div>`
 if(settings){
  $('data').innerHTML=all.map(p=>`<div class="acct box">${dot(info[p]?.login?'good':'bad')}<strong>${p}</strong> ${esc(label(p))}<span class="push"></span>${btn('choose',p,'选择 CLI',false,'outline')}${files[p]?btn('login',p,info[p]?.login?'重新登录':'网页登录',false,'outline'):btn('guide',p,'获取 CLI',false,'outline')}${btn('refresh',p,'检测连接',false,'primary')}<code>${esc(files[p]||'未找到工具，可选择本机程序或通过设置向导按需下载')}</code><div class="note">${esc(Object.values(info[p]?.errors||{}).join(' · '))}</div></div>`).join('')+'<p class="muted">网页登录后会自动检测，也可手动点击「检测连接」。切换账号时先在对应 CLI 中选择账号。</p><p class="muted">窗口开启期间每分钟检查通知，每 3 分钟同步工作项。最小化后继续监控，关闭窗口后停止。</p>'
  $('data').insertAdjacentHTML('beforeend','<div class="box acct"><strong>AI 总结</strong><select id="defaultAI" aria-label="默认 AI"><option>Codex</option><option>Claude Code</option></select><div class="muted">仅点击总结按钮时，将所选条目的正文、评论和文件名交给所选 AI 服务，使用对应账号额度。</div></div>')
  $('defaultAI').value=engine
  $('defaultAI').onchange=e=>{engine=e.target.value;localStorage.setItem('gitpulse.engine',engine)}
  return
 }
 if(!connected.length){
  $('cards').hidden=$('tabs').hidden=true
  $('data').innerHTML='<div class="box welcome"><h2>'+site+(waiting?' 连接中':' 尚未登录')+'</h2><div class="muted">'+(waiting?'正在获取账号信息…':'打开设置向导，按提示连接 '+site+' 后即可查看 PR 和 Issue。')+'</div>'+(waiting?'':btn('guide',site,'设置 '+site,false,'primary'))+'</div>'
  return
 }
 $('cards').innerHTML=panel('pr',scoped)+panel('issue',scoped)
 const group=list(tab)
 const choices=[...new Set(group.map(r=>r.state))]
 if(!choices.includes(status)&&!waiting)status=''
 $('tabs').innerHTML='<div class="tabs">'+(general?['pr','issue','assigned','review']:['inbox','mention']).map(k=>btn('tab',k,names[k]+badge(n(k)),k===tab)).join('')+'</div><div class="platform">'+(!general?btn('unread','1',unread?'✓ 仅未读':'仅未读',unread):'')+select('state',general?'全部状态':'全部类型',choices,status)+'</div>'
 const term=$('q').value.trim().toLowerCase()
 let shown=group.filter(r=>(!status||r.state===status)&&(general||!unread||r.unread)&&[r.title,r.repo,r.num,r.actor,'#'+r.num,'!'+r.num].join(' ').toLowerCase().includes(term))
 const rank=r=>general?Number(!['open','draft'].includes(r.state)):Number(!r.unread)
 shown.sort((a,b)=>rank(a)-rank(b)||(Date.parse(b.stamp)||0)-(Date.parse(a.stamp)||0))
 let empty=waiting?'正在同步…':!connected.length?'请在「账号与 CLI」连接平台':issues.length?'部分数据未能加载':term||status?'没有匹配的记录':'暂无'+names[tab]
 $('data').innerHTML=(issues.length?`<p class="note">${esc(issues.join(' · '))}，已有数据可能过期</p>`:'')+`<div class="box"><table><colgroup><col><col style="width:113px"><col style="width:20%"><col style="width:103px"><col style="width:112px"></colgroup><thead><tr><th>${names[tab]}</th><th>${general?'状态':'类型'}</th><th>仓库</th><th>更新时间</th><th>操作</th></tr></thead><tbody>${shown.map(line).join('')}</tbody></table>${shown.length?'':`<div class="zero">${ic(general?'folder':'mail',26)}<b>${empty}</b></div>`}</div>`+
 `<p class="muted">${shown.length} 项　·　${tab==='review'?'等待我评审的开放 PR':tab==='mention'?(site==='GitHub'?'直接提及，按讨论串合并':'仅显示直接提及我的消息'):general?'开放项优先，点击标题查看原文':'蓝点表示未读，点击查看原文'}</p>`
}
function reset(){status='';$('q').value='';document.querySelector('section').scrollTop=0}
document.addEventListener('click',e=>{
 let el=e.target.closest('button,[data-tab],[data-pick],[data-url]')
 if(!el)return
 let d=el.dataset
 if(d.guide)return setup.open(platforms.indexOf(d.guide))
 if(networkView.handle(el))return
 if(d.digest)return showDigest(d.kind,d.digest)
 if(d.url)return backend.visit(d.url)
 for(let k of ['refresh','choose','login'])if(d[k])return backend[k](d[k])
 if(el.id==='sync')return backend.refresh(site)
 if(d.site)return backend.switchSite(d.site)
 if(d.config)settings=true
 if(d.tab||d.pick){settings=false;reset();[tab,status='']=(d.pick||d.tab).split('.')}
 if('repo' in d){settings=false;repo=d.repo;reset()}
 if(d.unread)unread=!unread
 render()
})
document.addEventListener('change',e=>{if(e.target.id==='state')status=e.target.value;render()})
document.addEventListener('keydown',e=>{if(dialog.open||$('setup').open)return;if(e.ctrlKey&&e.key==='k')$('q').focus();if(e.key==='Enter'&&e.target.dataset.url)e.target.click()})
$('q').oninput=render
$('search').insertAdjacentHTML('afterbegin',ic('search',15))
const setup=mountSetup()
connectPersonalWorkbench(objects=>{
 backend=objects.bridge
 networkView.connect(objects.networkPanel)
 backend.summary.connect(receiveDigest)
 backend.update.connect(msg=>{
  const next=JSON.parse(msg)
  if(!platforms.includes(next.site))return
  if(dialog.open&&(site!==next.site||model.info[site]?.login!==next.info[next.site]?.login))dialog.close()
  if(next.site!==site){
   if(site)views.set(site,{tab,repo,status,unread,query:$('q').value})
   site=next.site
   const view=views.get(site)||{}
   tab=view.tab||'pr'
   repo=view.repo||''
   status=view.status||''
   unread=!!view.unread
   $('q').value=view.query||''
   document.querySelector('section').scrollTop=0
   $('repos').scrollTop=0
  }
  model=next
  render()
 })
 backend.start()
 setup.connect(objects.setupGuide,backend,afterSetup)
})
function afterSetup(target){
 if(!target)return
 if(target==='network'){
  document.querySelector('[data-network="open"]')?.click()
  document.querySelector('[data-network="page:网络连接"]')?.click()
 }else{
  document.querySelector('[data-tab="pr"]')?.click()
  if(platforms.includes(target)&&target!==site)backend.switchSite(target)
 }
}


