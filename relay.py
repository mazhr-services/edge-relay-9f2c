import json, subprocess, time, os
seen=""
end=time.time()+3500
def run_items(items):
    res=[]
    for it in items:
        args=["curl","-sS","-m",str(it.get("max_time",25)),"-o","resp.body","-w","%{http_code}","-X",it.get("method","POST"),it["url"]]
        for k,v in (it.get("headers") or {}).items():
            args+=["-H","%s: %s"%(k,v)]
        if it.get("body") is not None:
            args+=["--data-binary",it["body"]]
        r=subprocess.run(args,capture_output=True,text=True)
        try: body=open("resp.body","rb").read()[:200000].decode("utf-8","replace")
        except Exception: body=""
        res.append({"code":r.stdout.strip(),"err":r.stderr[-300:],"body":body})
    return res
def emit(cid,res):
    open("resp.json","w").write(json.dumps({"id":cid,"ts":int(time.time()),"results":res}))
    subprocess.run(["git","add","-f","resp.json"])
    subprocess.run(["git","-c","user.email=r@x","-c","user.name=r","commit","-q","-m","r "+cid])
    p=subprocess.run(["git","push","-q","origin","HEAD:main"])
    if p.returncode!=0:
        subprocess.run(["git","pull","-q","--rebase","origin","main"])
        subprocess.run(["git","push","-q","origin","HEAD:main"])
if os.path.exists("cmd.json"):
    try: c=json.load(open("cmd.json"))
    except Exception: c={}
    seen=str(c.get("id",""))
    if seen:
        emit(seen,run_items(c.get("items") or [c]))
while time.time()<end:
    subprocess.run(["git","fetch","-q","origin"])
    subprocess.run(["git","reset","-q","--hard","origin/main"])
    if os.path.exists("cmd.json"):
        try: c=json.load(open("cmd.json"))
        except Exception: c={}
        cid=str(c.get("id",""))
        if cid and cid!=seen:
            seen=cid
            emit(cid,run_items(c.get("items") or [c]))
    time.sleep(3)
