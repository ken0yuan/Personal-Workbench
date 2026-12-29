'use strict'
let engine='Codex',current=null,seq=0
const dialog=document.getElementById('digest')
try{if(localStorage.getItem('gitpulse.engine')==='Claude Code')engine='Claude Code'}catch{}
function showDigest(kind,uid){
 const row=model.rows.find(r=>r.uid===uid&&r.kind===kind&&r.site===site)
 if(!row)return
 current=row
 $('dProvider').value=engine
 $('dMeta').textContent=[row.site,row.repo,names[row.kind],row.num?(row.site==='GitCode'&&['pr','review'].includes(kind)?'!':'#')+row.num:'',states[row.state]].filter(Boolean).join('  /  ')
 $('digestTitle').textContent=row.title
 $('dLink').hidden=!row.url
 $('dExtra').value=''
 $('dDetails').open=$('dMore').open=false
 dialog.showModal()
 startDigest(false)
}
function startDigest(force){
 const p=$('dProvider').value
 $('dSource').textContent=p
 $('dRetry').disabled=$('dProvider').disabled=true
 $('dDetails').hidden=true
 $('dNotice').textContent=''
 $('dText').textContent=''
 dialog.querySelector('.dBody').scrollTop=0
 $('dAnswer').innerHTML='<div class="pending"><span></span>正在读取正文与讨论…</div>'
 backend.analyze(String(++seq),current.kind,current.uid,site,p,force,$('dExtra').value.trim())
}
function showSources(c){
 $('dNotice').textContent=(c['材料限制']||[]).join('  ·  ')
 const items=c['评论']||[]
 const paragraph=(label,txt)=>txt?'<article><b>'+esc(label)+'</b><p>'+esc(txt)+'</p></article>':''
 $('dDetails').hidden=false
 $('dText').innerHTML=paragraph('通知',c['通知'])+paragraph('正文',c['正文'])+
  (c['我的相关PR']||[]).map(pr=>paragraph('关联 PR · '+pr['标题'],pr['链接']+'\n'+pr['描述节选'])).join('')+
  paragraph('变更文件',(c['变更文件']||[]).join('\n'))+
  items.map((i,n)=>paragraph('['+(n+1)+'] '+(i['作者']?'@'+i['作者']+'  ':'')+[i['来源'],i['讨论串状态'],i['位置'],i['时间']?.slice(0,10)].filter(Boolean).join(' · '),[i['评审状态'],i['意见']].filter(Boolean).join('\n'))+(i['串内回复']||[]).map(r=>paragraph('↳ @'+r['作者']+'  ·  '+(r['时间']||'').slice(0,10),r['正文'])).join('')).join('')+
  paragraph('补充评论',c['我补充的评论'])
 $('dDetails').querySelector('summary').textContent='查看原文与评论（'+items.length+'）'
}
function receiveDigest(raw){
 const msg=JSON.parse(raw)
 if(!dialog.open||msg.request!==String(seq))return
 if(msg.context)showSources(msg.context)
 if(msg.stage==='reading'){
  $('dAnswer').innerHTML='<div class="pending"><span></span>'+esc($('dProvider').value)+' 正在提炼结论、待办和评审意见…</div>'
  return
 }
 $('dRetry').disabled=$('dProvider').disabled=false
 if(msg.error){$('dAnswer').innerHTML='<div class="dError">'+esc(msg.error)+'</div>';return}
 $('dSource').textContent=$('dProvider').value+'  ·  '+(msg.cached?'已缓存  ':'')+msg.at
 $('dAnswer').innerHTML=[['conclusion','结论','file'],['action','我该做什么','check'],['feedback','别人提了哪些意见','mail']].map(([key,name,icon])=>'<article class="'+key+'"><b>'+ic(icon,16)+name+'</b><p>'+esc(msg.answer[key])+'</p></article>').join('')
}
dialog.addEventListener('close',()=>{
 ++seq
 backend.stopSummary()
 current=null
 for(const id of ['dText','dAnswer','dNotice','digestTitle'])$(id).textContent=''
 $('dExtra').value=''
})
dialog.addEventListener('click',event=>{
 event.stopPropagation()
 const id=event.target.closest('button')?.id
 if(id==='dClose')dialog.close()
 if(id==='dRetry')startDigest(true)
 if(id==='dLink'&&current?.url)backend.visit(current.url)
})
