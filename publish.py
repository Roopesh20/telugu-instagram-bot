import os, requests, time, json
from pathlib import Path
token=os.environ["INSTAGRAM_ACCESS_TOKEN"].strip()
base="https://graph.facebook.com/v27.0/"
def call(method,path,**kwargs):
    r=requests.request(method,base+path,headers={"Authorization":"Bearer "+token},timeout=60,**kwargs)
    if not r.ok:
        e=r.json().get("error",{})
        raise SystemExit(f"Meta request failed: HTTP {r.status_code}, code {e.get('code')}, subcode {e.get('error_subcode')}")
    return r.json()
accounts=call("GET","me/assigned_instagram_accounts",params={"fields":"id,username"}).get("data",[])
if len(accounts)!=1:
    raise SystemExit("Expected exactly one authorized Instagram account; stopping to avoid posting to wrong account.")
ig=accounts[0]["id"]
caption=Path("output/caption.txt").read_text().strip()
# Avoid reusing an already published caption.
recent=call("GET",ig+"/media",params={"fields":"caption","limit":50}).get("data",[])
if any(x.get("caption")==caption for x in recent):
    print("Already published; skipping duplicate.")
    raise SystemExit(0)
session=call("POST",ig+"/media",json={"media_type":"REELS","upload_type":"resumable","caption":caption,"share_to_feed":True})
cid=session["id"]
from urllib.parse import urlsplit
uri=session.get("uri") or "https://rupload.facebook.com/ig-api-upload/v27.0/"+cid
u=urlsplit(uri)
if u.scheme!="https" or u.netloc!="rupload.facebook.com": raise SystemExit("Unexpected Meta upload host")
import subprocess
p=Path("output/instagram-ready.mp4")
subprocess.run(["ffmpeg","-v","error","-y","-i","output/reel.mp4","-map","0:v:0","-map","0:a:0","-vf","scale=1080:1920,setsar=1,fps=30","-c:v","libx264","-preset","fast","-crf","26","-maxrate","1200k","-bufsize","2400k","-pix_fmt","yuv420p","-c:a","aac","-b:a","128k","-ar","48000","-ac","2","-movflags","+faststart",str(p)],check=True)
print("Compact MP4 bytes:",p.stat().st_size)
with p.open("rb") as f:
    r=requests.post(uri,headers={"Authorization":"OAuth "+token,"offset":"0","file_size":str(p.stat().st_size),"Content-Type":"application/octet-stream","Content-Length":str(p.stat().st_size)},data=f,timeout=180,allow_redirects=False)
if not r.ok:
    # Report diagnostic codes, never raw response bodies or credentials.
    try:
        payload=r.json(); err=payload.get("error",{}); debug=payload.get("debug_info",{})
        if not isinstance(err,dict): err={}
        if not isinstance(debug,dict): debug={}
        print("Meta upload error codes:",err.get("code"),err.get("error_subcode"),debug.get("type"),debug.get("retriable"))
        try:
            nested=json.loads(debug.get("message","{}")).get("error",{})
            print("Nested error codes:",nested.get("code"),nested.get("error_subcode"))
        except (ValueError,TypeError,AttributeError): pass
    except (ValueError,TypeError,AttributeError): pass
    raise SystemExit(f"Video transfer failed: HTTP {r.status_code}")
for _ in range(30):
    status=call("GET",cid,params={"fields":"status_code"}).get("status_code")
    if status=="FINISHED": break
    if status in ("ERROR","EXPIRED"): raise SystemExit("Meta processing failed: "+status)
    if status=="PUBLISHED": raise SystemExit("Already published.")
    time.sleep(10)
else: raise SystemExit("Meta processing timed out.")
media=call("POST",ig+"/media_publish",json={"creation_id":cid})["id"]
print("Published successfully: "+media)
