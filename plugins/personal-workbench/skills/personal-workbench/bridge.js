'use strict'
// A private WebView2 message channel, with no web server or dynamic native objects.
function connectPersonalWorkbench(start) {
  const view = window.chrome.webview
  const listeners = new Map(), responses = new Map()
  let seq=0
  function api(section,methods,signals){
    const result = Object.create(null)
    for (const name of methods.split(' ')) result[name]=(...args)=>{
      const callback=typeof args.at(-1)==='function'?args.pop():null
      const key=callback?++seq:0
      if(callback)responses.set(key,callback)
      view.postMessage(JSON.stringify([key,section,name,args]))
    }
    for(const name of signals.split(' ')){
      const subs=new Set()
      listeners.set(section+'.'+name,subs)
      result[name]={connect:callback=>subs.add(callback)}
    }
    return Object.freeze(result)
  }
  view.addEventListener('message',({data})=>{
    if(!Array.isArray(data))return
    const [key,value,text]=data
    if(typeof key==='number'){
      const cb=responses.get(key)
      responses.delete(key)
      cb?.(value)
    } else {
      listeners.get(key+'.'+value)?.forEach(callback=>callback(text))
    }
  })
  start({
    bridge:api('bridge','start switchSite refresh choose login visit analyze stopSummary','update summary'),
    setupGuide:api('setupGuide','start go leave download cancelDownload official configure','changed'),
    networkPanel:api('networkPanel','hostSetup forgetGpu hardware monitor connectionForm containerAccess chooseClash copyNetworkGuide request','updated hardwareUpdate')
  })
}
