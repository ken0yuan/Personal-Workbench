"""Read container resources via a previously verified SSH entry. No remote files."""
import csv
import re
import subprocess
import threading
from datetime import datetime

import container_access as access
import existing_ssh
from lines import require

# Fixed read-only probe. Stop before process listings, which can contain private data.
_BODY = r"""export LC_ALL=C
echo GP_ID
hostname
pwd
id -un
echo GP_RAM
grep -E '^(MemTotal|MemAvailable):' /proc/meminfo
cg=/sys/fs/cgroup
if test -r "$cg/memory.current"; then
  echo current $(cat "$cg/memory.current")
  echo limit $(cat "$cg/memory.max")
elif test -r "$cg/memory/memory.usage_in_bytes"; then
  echo current $(cat "$cg/memory/memory.usage_in_bytes")
  echo limit $(cat "$cg/memory/memory.limit_in_bytes")
fi
for target in . / /dev/shm %EXTRA%; do
  test -d "$target" || continue
  echo GP_DISK "$target"
  df -Pk "$target" 2>/dev/null | tail -1
done
echo GP_CARDS
for device in /dev/davinci[0-9]* /dev/nvidia[0-9]*; do
  if test -c "$device"; then echo "$device"; fi
done
if command -v nvidia-smi >/dev/null; then
  echo GP_GPU
  timeout 8 nvidia-smi --query-gpu=index,name,memory.used,memory.total,memory.free,utilization.gpu,temperature.gpu --format=csv,noheader,nounits 2>&1 | head -128
fi
if command -v npu-smi >/dev/null; then
  echo GP_NPU
  timeout 18 npu-smi info 2>&1 | awk '/Process id|Process ID|Process name|Process Name/{exit} NR<=512 {print}'
fi
echo GP_END"""

PROBE = "test -f /.dockerenv || exit 42\n"+_BODY.replace("%EXTRA%","")
AUTODL_PROBE = _BODY.replace("%EXTRA%","/root/autodl-tmp /autodl-fs/data")
HOST_PROBE = ("if test -f /.dockerenv || test -f /run/.containerenv; then exit 42; fi\n"
              + _BODY.replace("%EXTRA%",""))


def target(marker):
    if marker.startswith("existing-"):
        host,meta=existing_ssh.resolve(marker)
        ref=meta["containerRefs"][marker]
        require(ref["state"]=="已验证","请先复检此入口。")
        _,args=existing_ssh.checked_target(host,ref["container"],ref)
        return args,ref
    item=access.records().get(marker)
    require(item and item["state"]=="已验证","请先验证容器入口。")
    config=access.SSH/"config"
    access.verify_config(item,config)
    access.verify_login(item,config)
    return ["ssh.exe","-F",str(config),"-T",*existing_ssh.FLAGS,item["alias"]],None


def number(v):
    return int(v) if re.fullmatch(r"\d{1,16}",v.strip()) else None


def system_info(text,ref):
    identity,sep,stats=text.rpartition("\nGP_RAM\n")
    header=identity.rpartition("GP_ID\n")[2].splitlines()
    require(sep and len(header)==3,"无法确认容器身份，请检查 SSH 授权。")
    if ref:
        require(header==[ref["cid"],ref["directory"],ref["user"]],"当前容器与入口记录不符，请先复检。")
    parts=stats.split("GP_DISK ")
    ram=dict(re.findall(r"^(\w+):?\s+(\d+|max)",parts[0],re.M))
    limit=ram.get("limit","")
    memory=dict(current=number(ram.get("current","")),limit=number(limit),
                unlimited=limit=="max" or (limit.isdigit() and int(limit)>=2**60))
    for field,key in (("MemTotal","total"),("MemAvailable","available")):
        n=number(ram.get(field,""))
        memory[key]=n*1024 if n is not None else None
    disks=[]
    for part in parts[1:]:
        path,_,row=part.partition("\n")
        match=re.match(r".+?\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)%\s+(.+)",row)
        if not match or path not in (".","/","/dev/shm","/root/autodl-tmp","/autodl-fs/data"):
            continue
        total,used,free,percent=map(int,match.groups()[:4])
        disks.append(dict(path=header[1] if path=="." else path,total=total*1024,
                          used=used*1024,free=free*1024,percent=percent,work=path=="."))
    return dict(memory=memory,disks=disks,time=datetime.now().strftime("%H:%M:%S"))


def npu_rows(raw):
    # A card header can span several chip lines. HBM is the last capacity pair.
    card=None
    for line in raw.splitlines():
        cells=[cell.strip() for cell in line.split("|")[1:4]]
        if len(cells)!=3:
            continue
        left,middle,right=cells
        head=re.fullmatch(r"(\d+)\s+([\w.+ -]+)",left)
        if head:
            values=right.split()
            card=dict(kind="NPU",id=head[1],model=head[2],health=middle[:24],
                      temp=number(values[1]) if len(values)>1 else None)
        elif card and left.isdigit() and (":" in middle or middle in ("N/A","-","NA")):
            pairs=re.findall(r"(\d+|N/A|-)\s*/\s*(\d+|N/A|-)(?=\s|$)",right)
            used,total=map(number,pairs[-1]) if pairs else (None,None)
            if not total:
                used=total=None
            yield dict(card,chip=left,used=used,total=total,
                       free=total-used if total and used is not None and used<=total else None,
                       util=number(right.split()[0]) if right else None)


def gpu_rows(raw):
    for row in csv.reader(raw.splitlines(),skipinitialspace=True):
        if len(row)!=7 or not row[0].isdigit():
            continue
        used,total,free,util,temp=map(number,row[2:])
        yield dict(kind="GPU",id=row[0],model=row[1][:90],used=used,total=total,
                   free=free,util=util,temp=temp,health="",chip="")


def accelerator_info(raw):
    cards=[]
    notices=[]
    for kind,device,reader in (("NPU","davinci",npu_rows),("GPU","nvidia",gpu_rows)):
        nodes=set(re.findall(r"^/dev/"+device+r"(\d+)$",raw,re.M))
        _,found,block=raw.partition("GP_"+kind+"\n")
        if not found and not nodes:
            continue
        block=block.partition("\nGP_")[0]
        rows=list(reader(block))
        # NVIDIA exposes logical indices which can differ from /dev/nvidia minor numbers.
        if kind=="GPU" and rows:
            nodes=set()
        if nodes:
            rows=[c for c in rows if c["id"] in nodes]
        if not rows:
            code=re.search(r"ret\s*(?:is|=|:)\s*(-?\d+)",block)
            detail="，错误码 "+code[1] if code else ""
            notices.append(kind+" 查询失败"+detail+("，仅显示设备节点。" if nodes else "，未发现设备节点，卡数未知。"))
        for i in sorted(nodes-{c["id"] for c in rows}, key=int):
            rows.append(dict(kind=kind,id=i,model="型号未知",chip="",health="",used=None,total=None,free=None,temp=None,util=None))
        cards.extend(rows)
    if not cards and not notices:
        notices.append("未检测到 NVIDIA GPU 或昇腾 NPU，请检查设备映射及管理工具。")
    return dict(cards=cards,notices=notices)


def collect(marker,progress):
    args,ref=target(marker)
    cmd=[str(access.BIN/args[0]),*args[1:],PROBE]
    with subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          creationflags=subprocess.CREATE_NO_WINDOW) as proc:
        timer=threading.Timer(36,proc.kill)
        timer.start()
        try:
            buf=bytearray()
            base=None
            for line in iter(lambda:proc.stdout.readline(8192),b""):
                if line.strip()==b"GP_CARDS":
                    base=system_info(buf.decode("utf8","replace").replace("\r",""),ref)
                    progress(base)
                    buf.clear()
                else:
                    buf.extend(line)
                require(len(buf)<256*1024,"容器返回的数据过长。")
            require(timer.is_alive(),"查询超时，请检查专线或设备驱动。")
            require(proc.wait(timeout=2)==0 and base and b"GP_END" in buf,
                    "未能读取容器资源，请检查专线、容器状态或复检入口。")
            return dict(base,**accelerator_info(buf.decode("utf8","replace").replace("\r","")))
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()

