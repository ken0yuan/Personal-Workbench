'use strict'
const paths={
flow:'M3 4h6v5H3zM15 15h6v5h-6zM15 4h6v5h-6zM9 6.5h6M12 6.5v9q0 2 3 2',
bot:'M12 3v4m-2-4h2M6 7h12q3 0 3 3v7q0 3-3 3H6q-3 0-3-3v-7q0-3 3-3M1 12v3m22-3v3M9 12v2m6-2v2M10 17h4',
time:'M3 11a9 9 0 1 1 2.4 7M3 5v6h6M12 7v5l4 2',
settings:'M10 2h4l.6 2.7 2.3 1.4 2.7-.7 2 3.4-2 2v2.5l2 1.9-2 3.4-2.7-.7-2.3 1.4L14 22h-4l-.6-2.7-2.3-1.4-2.7.7-2-3.4 2-1.9v-2.5l-2-2 2-3.4 2.7.7 2.3-1.4zM15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0',
book:'M4 5a2 2 0 0 1 2-2h14v18H6a2 2 0 0 1-2-2zM4 19q0-2 2-2h14M8 7h8m-8 4h5',
plus:'M5 12h14M12 5v14',minus:'M5 12h14',x:'M6 6l12 12M6 18L18 6',check:'M4 12l5 5L20 6',down:'M6 9l6 6 6-6',right:'M9 6l6 6-6 6',up:'M6 15l6-6 6 6',
play:'M6 4l13 8-13 8z',stop:'M5 5h14v14H5z',pause:'M6 4h4v16H6zM14 4h4v16h-4z',
save:'M4 3h13l4 4v13a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1zM8 3v6h8V3M7 21v-7h10v7',
more:'M5 12h.2m6.7 0h.2m6.7 0h.2',
undo:'M4 10h10a6 6 0 0 1 6 6v2M9 5l-5 5 5 5',redo:'M20 10H10a6 6 0 0 0-6 6v2M15 5l5 5-5 5',
fit:'M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5',
arrange:'M3 9h6v6H3zM15 3h6v6h-6zM15 15h6v6h-6zM9 12h3V6h3M12 12v6h3',
log:'M4 6l6 6-6 6M12 18h8',code:'M7 6l-6 6 6 6M17 6l6 6-6 6M14 3l-4 18',
input:'M12 3l10 5-10 5L2 8zM2 12l10 5 10-5M2 16l10 5 10-5',
file:'M5 3h10l4 4v14H5zM14 3v5h5M8 12h8m-8 4h6',
test:'M9 3h6m-5 0v7L4 19q-1 2 1 2h14q2 0 1-2l-6-9V3M7 15h10',
chip:'M6 5h12q1 0 1 1v12q0 1-1 1H6q-1 0-1-1V6q0-1 1-1zM9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3',
review:'M12 2l8 3v6q0 7-8 11-8-4-8-11V5zM8 11l3 3 5-5',
precision:'M2 12h5l3-9 4 18 3-9h5',
out:'M4 4h16v16H4zM8 16v-4m4 4V8m4 8v-6',
panel:'M3 4h18v16H3zM9 4v16',search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6',
reset:'M3 11a9 9 0 1 1 2.5 7M3 5v6h6',delete:'M3 6h18M5 6l1 15h12l1-15M9 6V3h6v3M10 10v7m4-7v7',
download:'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5',upload:'M12 15V3m-5 5 5-5 5 5M4 16v5h16v-5',
copy:'M9 8h12v13H9zM5 16H3V3h12v2',folder:'M3 5h7l2 2h9v13H3z',
edit:'M4 16l13-13 4 4-13 13-5 1zM14 6l4 4M13 21h8',
help:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 5 2q-2 1-2 3m0 3h.01',
clock:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2',
arrow:'M4 12h16m-6-6 6 6-6 6',grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
server:'M3 4h18v6H3zM3 14h18v6H3zM7 7h.1M7 17h.1',
flag:'M5 21V4l4-1 6 2 5-1v10l-5 1-6-2-4 1',link:'M9 15l6-6m-2-3 2-2a4.2 4.2 0 0 1 6 6l-4 4q-2 2-5 1M11 18l-2 2a4.2 4.2 0 0 1-6-6l4-4q2-2 5-1',
dots:'M6 9h.1M12 9h.1M18 9h.1M6 15h.1M12 15h.1M18 15h.1',
expand:'M14 4h6v6m0-6-7 7M4 14v6h6m-6 0 7-7',
user:'M12 3a4 4 0 1 0 .01 8A4 4 0 1 0 12 3M4 21v-2q0-5 8-5t8 5v2'
}
function ic(name,size=17){
 return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true" fill="${['play','stop','pause'].includes(name)?'currentColor':'none'}" stroke="currentColor" stroke-width="${name==='more'?3:1.8}" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name]}"/></svg>`
}
const brand=`<svg width="36" height="34" viewBox="0 0 44 38" fill="none"><defs><linearGradient id="logo" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#21bce8"/><stop offset=".49" stop-color="#3566ff"/><stop offset="1" stop-color="#7142eb"/></linearGradient></defs><path d="M5 22 14 8C20-1 32 6 27 15L18 29C12 38 0 31 5 22Z M17 23 26 9C32 0 44 7 39 16L30 30C24 39 12 32 17 23Z" stroke="url(#logo)" stroke-width="5.4"/></svg>`
