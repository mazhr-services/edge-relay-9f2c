import json, subprocess, time, os, sys
seen=""
end=time.time()+3450
def curl_item(it):
    args=["curl","-sS","-m",str(it.get("max_time",25)),"-o","resp.body","-w","%{http_code}","-X",it.get("method","POST"),it["url"]]
    for k,v in (it.get("headers") or {}).items():
        args+=["-H","%s: %s"%(k,v)]
    if it.get("body") is not None:
        args+=["--data-binary",it["body"]]
    r=subprocess.run(args,capture_output=True,text=True)
    try: body=open("resp.body","rb").read()[:200000].decode("utf-8","replace")
    except Exception: body=""
    return {"code":r.stdout.strip(),"err":r.stderr[-300:],"body":body,"url":it.get("url")}
def run_items(items):
    res=[]
    for it in items:
        if it.get("wait_open"):
            t0=time.time(); to=it.get("timeout",600); iv=it.get("interval",6); n=0; last=None
            while time.time()-t0<to:
                n+=1
                r=curl_item({"method":"GET","url":it["wait_open"],"headers":it.get("headers") or {},"max_time":10})
                last=r["code"]
                if r["code"] not in ("403","000","502","503","504"):
                    res.append({"wait_open_hit":True,"after_s":round(time.time()-t0,1),"probes":n,"code":r["code"],"body":r["body"][:400]})
                    break
                time.sleep(iv)
            else:
                res.append({"wait_open_hit":False,"probes":n,"last":last})
                if it.get("stop_on_timeout",True):
                    res.append({"stopped":True}); break
        elif it.get("siwe"):
            try:
                from eth_account import Account
                from eth_account.messages import encode_defunct
                s=it["siwe"]; host=s.get("host","api.swapuz.com")
                acct=Account.from_key(s["key"]); addr=s.get("address") or acct.address
                H=s.get("headers") or {}
                r=curl_item({"method":"GET","url":"https://%s/api/ClientAuth/GetClientPresync?nc=%d"%(host,int(time.time()*1000)),"headers":H,"max_time":10})
                res.append({"siwe_presync":r["code"],"body":r["body"][:400]})
                if r["code"]!="200": continue
                try:
                    j=json.loads(r["body"]); rr=j.get("result") or {}; om=rr.get("originalMessage"); rid=rr.get("requestID")
                except Exception as e:
                    res.append({"siwe_parse_err":str(e)}); continue
                if not om: res.append({"siwe_no_message":True}); continue
                sig="0x"+acct.sign_message(encode_defunct(text=om)).signature.hex()
                vs=[
                 ("v1",{"walletAddress":addr,"signature":sig,"message":om,"requestId":rid}),
                 ("v2",{"walletAddress":addr,"signature":sig,"originalMessage":om,"requestID":rid}),
                 ("v3",{"walletAddress":addr,"signature":sig,"message":om}),
                 ("v4",{"walletAddress":addr,"signature":sig,"message":om,"requestID":rid}),
                 ("v5",{"walletAddress":addr,"signature":sig,"message":om,"requestId":rid,"originalMessage":om}),
                 ("v6",{"wallet":addr,"signature":sig,"message":om,"requestId":rid}),
                 ("v7",{"walletAddress":addr,"signature":sig,"message":om,"requestId":rid,"chainId":1}),
                ]
                for tag,b in vs:
                    rb=curl_item({"method":"POST","url":"https://%s/api/ClientAuth/Web3Registration"%host,"headers":H,"body":json.dumps(b,separators=(',',':')),"max_time":10})
                    res.append({"variant":tag,"code":rb["code"],"body":rb["body"][:600]})
                    if rb["code"] in ("200","201") and rb["body"].strip() not in ("","{}"):
                        res.append({"siwe_OK":tag}); break
                    if rb["code"]=="403" and len(rb["body"])<40: break
            except Exception as e:
                res.append({"siwe_err":str(e)})
        else:
            res.append(curl_item(it))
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
    if seen: emit(seen,run_items(c.get("items") or [c]))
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
