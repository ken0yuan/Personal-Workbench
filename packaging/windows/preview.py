from pathlib import Path
import base64
w=Path(__file__).resolve().parent
import sys
p=w.parents[1]/'plugins/personal-workbench/skills/personal-workbench'
data='data:image/svg+xml;base64,'+base64.b64encode((p/'logo.svg').read_bytes()).decode()
html="""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; form-action 'none'; base-uri 'none'">
<title>Personal Workbench · 体验新手引导</title>
<style>body{margin:0;background:#f1f6fc;color:#142942;font:15px/1.6 'Segoe UI','Microsoft YaHei UI',sans-serif}
[hidden]{display:none!important}
#demo-end,#demo-panel{box-sizing:border-box;background:white;width:min(92vw,480px);padding:28px;border:1px solid #d9e6f5;color:#142942;border-radius:18px;box-shadow:0 15px 60px #112f5919}
#demo-end{margin:15vh auto}
#demo-panel::backdrop{background:#172d4b55}
h2{font-size:22px;margin:0}p{color:#57708e;margin:10px 0 20px}
.mock-field{display:flex;gap:12px;align-items:center;padding:6px 0;color:#536e8e}
.mock-field span{min-width:80px}
.mock-field b{font-size:14px;background:#f1f6fc;border:1px solid #dfe8f3;padding:7px 12px;border-radius:7px;font-weight:500;flex:1;overflow-wrap:anywhere}
.demo-actions{display:flex;justify-content:flex-end;gap:10px;margin-top:22px}
.demo-actions button{font:inherit;background:#eff4fd;color:#1e4e91;cursor:pointer;border-radius:8px;border:none;display:inline-flex;align-items:center;gap:7px;padding:9px 15px}
.demo-actions button.accept,.demo-actions #guide-entry{color:#fff;background:#1664dc;margin:0}
"""+(p/'setup.css').read_text('utf8')+"""
.demo-actions{flex-wrap:wrap}.demo-actions button{font-size:14px;padding:8px 11px}.demo-actions button:disabled{opacity:.45;cursor:not-allowed}
</style></head><body>
<div id="demo-end" hidden><h2 id="demo-title"></h2><p id="demo-body"></p>
<div class="demo-actions"><button id="restart">重新体验</button><button id="guide-entry" hidden></button></div></div>
<dialog id="setup" aria-labelledby="setup-title"></dialog><dialog id="demo-panel"></dialog>
<script>"""+(p/'icons.js').read_text('utf8')+"\n"+(p/'setup.js').read_text('utf8').replace('src="logo.svg"',f'src="{data}"').replace('进度保存在本机<br>可随时从侧栏继续设置','离线演示，不用真实账号<br>刷新页面即可重来')+"\n"+(w/'preview.js').read_text('utf8')+'</script></body></html>'
Path(sys.argv[1]).write_bytes(html.replace('\n','\r\n').encode('utf8'))
