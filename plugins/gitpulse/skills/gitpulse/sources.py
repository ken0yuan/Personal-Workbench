"""Read-only CLI adapters. Ignore untrusted titles/URL fields when constructing commands."""
import subprocess, json, html, re, os, shutil
from pathlib import Path
from urllib.parse import urlsplit, urlencode

ROOT = Path(__file__).resolve().parents[2]
PLATFORMS = ('GitHub','GitCode')
def detect():
    bundled = ROOT/'tools'/'gc.exe'
    return {'GitHub':shutil.which('gh.exe') or '', 'GitCode':shutil.which('gitcode.exe') or shutil.which('gc.exe') or (str(bundled) if bundled.exists() else '')}

class Failure(Exception): pass

def api(path, platform, endpoint):
    if not path or not Path(path).is_absolute() or Path(path).suffix.lower()!='.exe' or not Path(path).is_file():
        raise Failure('请选择 CLI 的 .exe 文件')
    env = dict(os.environ,GH_PROMPT_DISABLED='1',GH_NO_UPDATE_NOTIFIER='1',NO_COLOR='1')
    cmd=[path,'api']
    if platform=='GitHub': cmd+=['--hostname','github.com']
    try:
        proc=subprocess.run(cmd+[endpoint],stdout=subprocess.PIPE,stderr=subprocess.PIPE,stdin=subprocess.DEVNULL,
                            timeout=28,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),env=env,cwd=str(ROOT))
    except subprocess.TimeoutExpired: raise Failure('请求超时，请检查网络')
    except OSError: raise Failure('无法启动，请检查 CLI 路径')
    if proc.returncode:
        error=proc.stderr.decode('utf8','ignore').lower()
        if '403' in error: raise Failure('本机 CLI 请求被拒绝 (403)')
        if '429' in error: raise Failure('请求受限 (429)')
        if any(x in error for x in ['401','login','unauthorized','not authenticated','token','登录','认证']): raise Failure('请先登录 CLI')
        raise Failure('请求失败，请检查 CLI 登录和网络')
    try: return json.loads(proc.stdout)
    except ValueError: raise Failure('CLI 没有返回 JSON')

def safe(url, platform):
    try:
        u=urlsplit(url or '')
        if u.scheme=='https' and u.netloc.lower() in (('github.com',) if platform=='GitHub' else ('gitcode.com','atomgit.com')) and '\\' not in url:
            return url
    except (ValueError,TypeError): pass
    return ''

def normalize(p,section,x):
    gh=p=='GitHub'
    note=section=='inbox'
    sub=x.get('subject') or {}
    repo=(x.get('repository') or {}).get('full_name') or ((x.get('base') or {}).get('repo') or {}).get('full_name') or ''
    url=safe(x.get('html_url'),p)
    if gh and note:
        parts=urlsplit(sub.get('url') or '').path.strip('/').split('/')
        if len(parts)==5 and parts[0]=='repos' and parts[3] in ['issues','pulls'] and parts[4].isdigit():
            url='https://github.com/'+repo+('/pull/' if parts[3]=='pulls' else '/issues/')+parts[4]
        else: url='https://github.com/notifications'
    if not repo and url: repo='/'.join(urlsplit(url).path.strip('/').split('/')[:2])
    reason=x.get('reason' if gh else 'type','')
    title=sub.get('title') or x.get('title') or html.unescape(re.sub('<[^>]*>',' ',x.get('content') or ''))
    state=str(x.get('state','')).lower()
    if note:
        state=reason
    elif x.get('merged_at') or x.get('merged') is True or (x.get('pull_request') or {}).get('merged_at') or state=='merged': state='merged'
    elif state=='locked':state='locked'
    elif state in ('closed','rejected','finished'): state='closed'
    elif x.get('draft') or x.get('is_draft'): state='draft'
    elif state in ('open','opened','progressing'): state='open'
    else: state='unknown'
    return dict(site=p,kind=section,repo=repo or '其他',url=safe(url,p),state=state,
        title=' '.join(str(title).split())[:360] or '查看通知',num=str(x.get('number') or x.get('iid') or ''),
        actor=(x.get('actor') or x.get('user') or {}).get('login',''),unread=bool(x.get('unread')),
        stamp=x.get('updated_at') or x.get('created_at') or x.get('update_at') or '',
        uid=p+':'+str(x.get('id') or url),_body=str(x.get('body') or '')[:14000],
        _latest=str(sub.get('latest_comment_url') or ''),_count=x.get('notes',x.get('comments')))

def collect(path,p,kind):
    gh=p=='GitHub'
    query={'pr':'is:pr author:@me','issue':'is:issue author:@me','assigned':'is:issue assignee:@me is:open','review':'is:pr review-requested:@me is:open'}
    rows=[]
    for page in range(1,6):
        opts={'per_page':50 if kind=='inbox' or not gh else 100,'page':page}
        if kind=='inbox':
            route='notifications'
            if gh: opts['all']='true'
            else: opts['state']='all'
        elif gh:
            route='search/issues'
            opts.update(q=query[kind],sort='updated',order='desc')
        elif kind in ('pr','review'):
            route='user/pulls'
            opts.update(state='all' if kind=='pr' else 'open',scope='created_by_me' if kind=='pr' else 'need_my_review',sort='updated')
        else:
            route='issues'
            opts.update(state='all' if kind=='issue' else 'open',filter='created' if kind=='issue' else 'assigned')
        response=api(path,p,route+'?'+urlencode(opts))
        batch=response if isinstance(response,list) else response.get('items',response.get('list'))
        if not isinstance(batch,list): raise Failure('无法识别接口结果')
        rows.extend(normalize(p,kind,x) for x in batch)
        if isinstance(response,dict) and response.get('incomplete_results'): return rows,True
        total=response.get('total_count',response.get('total')) if isinstance(response,dict) else None
        if not batch or (len(rows)>=int(total) if total is not None else len(batch)<opts['per_page']): return rows,False
    return rows,True

