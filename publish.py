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
log=tempfile.TemporaryFile()
tunnel=subprocess.Popen(["cloudflared","tunnel","--no-autoupdate","--protocol","http2","--url",f"http://127.0.0.1:{server.server_port}"],stdout=log,stderr=log)
atexit.register(tunnel.terminate)
url=None
for _ in range(45):
    time.sleep(2);log.seek(0);m=re.search(rb"https://[a-z0-9-]+\.trycloudflare\.com",log.read())
    if m:
        candidate=m[0].decode()+route
        try:
            with requests.get(candidate,headers={"Range":"bytes=0-15"},stream=True,timeout=10) as test:
                if test.status_code==206 and test.headers.get("Content-Type","").startswith("video/mp4") and len(test.content)==16:
                    url=candidate;break
        except requests.RequestException:pass
    if tunnel.poll() is not None:break
if not url:raise SystemExit("Temporary media hosting unavailable; no publish attempted.")
print("Public video URL verified by range request.")
cid=call("POST",ig+"/media",json={"media_type":"REELS","video_url":url,"caption":caption,"share_to_feed":True})["id"]
for _ in range(60):
    status=call("GET",cid,params={"fields":"status_code"}).get("status_code")
    if status=="FINISHED": break
    if status in ("ERROR","EXPIRED"): raise SystemExit("Meta processing failed: "+status)
    if status=="PUBLISHED": raise SystemExit("Already published.")
    time.sleep(10)
else: raise SystemExit("Meta processing timed out.")
media=call("POST",ig+"/media_publish",json={"creation_id":cid})["id"]
print("Published successfully: "+media)
