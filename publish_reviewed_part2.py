import os, requests, time, json, datetime, hashlib, re
from pathlib import Path
token=os.environ["INSTAGRAM_ACCESS_TOKEN"].strip()
base="https://graph.facebook.com/v27.0/"
def call(method,path,**kwargs):
    r=requests.request(method,base+path,headers={"Authorization":"Bearer "+token},timeout=60,**kwargs)
    if not r.ok:
        e=r.json().get("error",{})
        raise SystemExit(f"Meta request failed: HTTP {r.status_code}, code {e.get('code')}, subcode {e.get('error_subcode')}")
    return r.json()
# This release path accepts only a specifically reviewed artifact and a dated IST slot.
from zoneinfo import ZoneInfo
slot_raw=os.environ["RELEASE_SLOT"]
slot=datetime.datetime.strptime(slot_raw,"%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo("Asia/Kolkata"))
if slot.strftime("%H:%M") not in ("08:00","15:00","21:00"): raise SystemExit("Not an authorized release slot")
def seconds_to_slot(): return (slot-datetime.datetime.now(ZoneInfo("Asia/Kolkata"))).total_seconds()
if not -60<seconds_to_slot()<=300: raise SystemExit("Outside authorized preparation window; no late upload")
p=Path("output/reel.mp4").resolve()
digest=hashlib.sha256(p.read_bytes()).hexdigest()
manifest=json.loads(Path("output/manifest.json").read_text())
review=json.loads(Path("releases/yellow-wallpaper-part2-reviewed.json").read_text())
if manifest.get("story")!="the-yellow-wallpaper" or manifest.get("part")!=2 or manifest.get("revision")!="visual-subtitle-review-fix-1": raise SystemExit("Wrong or uncorrected artifact")
if digest!=manifest.get("sha256") or digest!=review.get("sha256") or review.get("reviewed") is not True: raise SystemExit("Artifact not reviewed or digest mismatch")
if str(review.get("run_id"))!=os.environ["SOURCE_RUN_ID"]: raise SystemExit("Wrong artifact run")
if manifest.get("audio_source",{}).get("license") not in ("Public domain","CC0","PDM"): raise SystemExit("Unverified narration license")
sources=json.loads(Path("output/sources.json").read_text())
if len(sources)!=manifest["shots"] or len({x["sha256"] for x in sources})!=len(sources) or any(x.get("license") not in ("Public domain","CC0","PDM") for x in sources): raise SystemExit("Visual rights or uniqueness verification failed")
accounts=call("GET","me/assigned_instagram_accounts",params={"fields":"id,username"}).get("data",[])
if len(accounts)!=1: raise SystemExit("Expected exactly one authorized Instagram account")
ig=accounts[0]["id"]
caption=Path("output/caption.txt").read_text().strip()+"\n\nContent SHA256: "+digest
def inventory():
    params={"fields":"id,caption,timestamp,permalink","limit":50}
    items=[]; seen=set()
    for _ in range(20):
        page=call("GET",ig+"/media",params=params)
        items.extend(page.get("data",[]))
        paging=page.get("paging",{})
        if not paging.get("next"):return items
        after=paging.get("cursors",{}).get("after")
        if not after or after in seen:raise SystemExit("Incomplete Instagram inventory")
        seen.add(after);params["after"]=after
    raise SystemExit("Incomplete Instagram inventory")
def matches(x):
    c=x.get("caption") or ""
    return digest in c or ("the yellow wallpaper" in c.lower() and re.search(r"\bpart\s*2\b",c,re.I))
def receipt(status,media=None):
    result={"status":status,"slot_ist":slot_raw,"sha256":digest,"source_run_id":os.environ["SOURCE_RUN_ID"]}
    if media:
        result.update({k:media.get(k) for k in ("id","timestamp","permalink")})
    Path("output/release-receipt.json").write_text(json.dumps(result,indent=2))
    print(json.dumps(result),flush=True)
recent=inventory()
existing=[x for x in recent if matches(x)]
if existing:receipt("already_present",existing[0]);raise SystemExit(0)
if not any(x.get("id")=="18120675755585109" for x in recent):raise SystemExit("Previous part not found")
import subprocess, tempfile, shutil, re, secrets, threading
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlsplit
p=Path("output/reel.mp4").resolve()
probe=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-show_format","-of","json",str(p)]))
streams=probe["streams"]
v=next(s for s in streams if s["codec_type"]=="video")
a=next(s for s in streams if s["codec_type"]=="audio")
duration=float(probe["format"]["duration"])
if not 3<=duration<=120 or v["codec_name"]!="h264" or a["codec_name"]!="aac": raise SystemExit("Video preflight failed")
if abs(float(v.get("duration",duration))-float(a.get("duration",duration)))>0.5: raise SystemExit("Audio/video durations differ")
print("Video preflight passed:",round(duration,2),"seconds",p.stat().st_size,"bytes")
# Expose only this intended public Reel, not the repository or credentials.
route="/"+secrets.token_hex(24)+".mp4"
class MediaHandler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_HEAD(self): self.serve(False)
    def do_GET(self): self.serve(True)
    def serve(self,body):
        if self.path!=route: self.send_error(404);return
        size=p.stat().st_size;lo=0;hi=size-1;status=200
        if self.headers.get("Range"):
            m=re.fullmatch(r"bytes=(\d+)-(\d*)",self.headers["Range"])
            if not m: self.send_error(416);return
            lo=int(m[1]);hi=min(int(m[2]) if m[2] else hi,hi)
            if lo>hi:self.send_error(416);return
            status=206
        self.send_response(status);self.send_header("Content-Type","video/mp4");self.send_header("Content-Length",str(hi-lo+1));self.send_header("Accept-Ranges","bytes")
        if status==206:self.send_header("Content-Range",f"bytes {lo}-{hi}/{size}")
        self.end_headers()
        if body:
            with p.open("rb") as src:
                src.seek(lo);remaining=hi-lo+1
                while remaining:
                    chunk=src.read(min(remaining,65536))
                    if not chunk:break
                    self.wfile.write(chunk);remaining-=len(chunk)
server=ThreadingHTTPServer(("127.0.0.1",0),MediaHandler)
threading.Thread(target=server.serve_forever,daemon=True).start()
import atexit
atexit.register(server.server_close)
# Use an independent SSH-based HTTPS tunnel, without exposing anything except the MP4.
log=tempfile.TemporaryFile()
tunnel=subprocess.Popen(["ssh","-T","-p","443","-o","StrictHostKeyChecking=accept-new","-o","UserKnownHostsFile=/tmp/pinggy_known_hosts","-o","ConnectTimeout=20","-o","ServerAliveInterval=15","-o","ExitOnForwardFailure=yes","-R",f"0:127.0.0.1:{server.server_port}","free.pinggy.io"],stdin=subprocess.DEVNULL,stdout=log,stderr=log)
atexit.register(tunnel.terminate)
url=None
for _ in range(45):
    time.sleep(2)
    # pread avoids changing the subprocess's shared log write offset.
    raw=os.pread(log.fileno(),65536,0)
    matches=re.findall(rb"https://[a-zA-Z0-9.-]+\.pinggy-free\.link",raw)
    for m in matches:
        candidate=m.decode()+route
        try:
            with requests.get(candidate,headers={"Range":"bytes=0-15","User-Agent":"facebookexternalhit/1.1"},stream=True,timeout=8) as test:
                print("Hosting probe HTTP",test.status_code,"type",test.headers.get("Content-Type",""))
                if test.status_code==206 and test.headers.get("Content-Type","").startswith("video/mp4") and test.content==p.open("rb").read(16):
                    url=candidate;break
        except requests.RequestException:pass
    if url or tunnel.poll() is not None:break
if not url:raise SystemExit(f"SSH media hosting unavailable; tunnel exit={tunnel.poll()}, discovered URLs={len(matches)}. No publish attempted.")
print("Public video URL verified by range request.")
cid=call("POST",ig+"/media",json={"media_type":"REELS","video_url":url,"caption":caption,"share_to_feed":True})["id"]
for _ in range(60):
    status=call("GET",cid,params={"fields":"status_code"}).get("status_code")
    if status=="FINISHED": break
    if status in ("ERROR","EXPIRED"): raise SystemExit("Meta processing failed: "+status)
    if status=="PUBLISHED":
        matches_now=[x for x in inventory() if matches(x)]
        receipt("already_present" if matches_now else "ambiguous",matches_now[0] if matches_now else None)
        raise SystemExit(0 if matches_now else 1)
    time.sleep(10)
else: raise SystemExit("Meta processing timed out.")
# Recheck the slot and inventory before the single irreversible call.
delay=seconds_to_slot()
if delay>0:
    if delay>300:raise SystemExit("Too early")
    time.sleep(delay)
if not -60<seconds_to_slot()<=0:raise SystemExit("Missed authorized slot; do not publish late")
existing=[x for x in inventory() if matches(x)]
if existing:receipt("already_present",existing[0]);raise SystemExit(0)
if not -60<seconds_to_slot()<=0:raise SystemExit("Missed slot during inventory check")
receipt("submission_started")
try:
    media_id=call("POST",ig+"/media_publish",json={"creation_id":cid})["id"]
except (SystemExit,Exception):
    # Never retry an ambiguous submission. Resolve from inventory if possible.
    found=[x for x in inventory() if matches(x)]
    receipt("published" if found else "ambiguous",found[0] if found else None)
    if not found:raise SystemExit("Ambiguous submission; inventory must be checked before any future attempt")
else:
    receipt("meta_confirmed",{"id":media_id})
    try:
        media=call("GET",media_id,params={"fields":"id,timestamp,permalink"})
        receipt("published",media)
    except (Exception,SystemExit):
        print("Meta confirmed media ID; permalink lookup unavailable.")

