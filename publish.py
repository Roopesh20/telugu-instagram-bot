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
cid=call("POST",ig+"/media",json={"media_type":"REELS","upload_type":"resumable","caption":caption,"share_to_feed":True})["id"]
p=Path("output/reel.mp4")
with p.open("rb") as f:
    r=requests.post("https://rupload.facebook.com/ig-api-upload/v27.0/"+cid,headers={"Authorization":"OAuth "+token,"offset":"0","file_size":str(p.stat().st_size)},data=f,timeout=180)
if not r.ok: raise SystemExit(f"Video transfer failed: HTTP {r.status_code}")
for _ in range(30):
    status=call("GET",cid,params={"fields":"status_code"}).get("status_code")
    if status=="FINISHED": break
    if status in ("ERROR","EXPIRED"): raise SystemExit("Meta processing failed: "+status)
    if status=="PUBLISHED": raise SystemExit("Already published.")
    time.sleep(10)
else: raise SystemExit("Meta processing timed out.")
media=call("POST",ig+"/media_publish",json={"creation_id":cid})["id"]
print("Published successfully: "+media)
