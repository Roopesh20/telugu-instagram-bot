import json, subprocess, pathlib, hashlib, requests, math
from urllib.parse import urlsplit
from PIL import Image
p=pathlib.Path("reel-plan.json")
if not p.exists(): raise SystemExit("Missing approved human recording, timed transcript and licensed real footage manifest. No low-quality upload.")
plan=json.loads(p.read_text())
out=pathlib.Path("output"); out.mkdir(exist_ok=True)
def run(*args): subprocess.run(args,check=True)
def fetch(asset,path):
    if not asset.get("license") or not asset.get("source") or not asset.get("reviewed"): raise SystemExit("Asset requires verified rights and review")
    u=asset["url"]
    if urlsplit(u).scheme!="https": raise SystemExit("HTTPS required")
    with requests.get(u,stream=True,timeout=60) as r:
        r.raise_for_status()
        with path.open("wb") as f:
            for b in r.iter_content(65536): f.write(b)
    return hashlib.sha256(path.read_bytes()).hexdigest()
voice=plan["voice"]
if voice.get("type")!="human" or voice.get("language")!="te" or voice.get("gender")!="female" or not voice.get("complete_passage_reviewed"): raise SystemExit("Reviewed complete human female Telugu narration required")
duration=float(plan["duration"])
if not 20<=duration<=120: raise SystemExit("Duration outside target")
shots=plan["shots"]
if len(shots)<math.ceil(duration/4): raise SystemExit("Insufficient distinct visual shots")
if abs(sum(float(s["duration"]) for s in shots)-duration)>0.1: raise SystemExit("Shot timing mismatch")
if not plan.get("subtitles_reviewed") or not plan.get("subtitles"): raise SystemExit("Reviewed timed subtitles required")
fetch(voice,out/"voice.audio")
fetch(plan["music"],out/"music.audio")
seen=set()
clips=[]
for i,s in enumerate(shots):
    if not 2<=float(s["duration"])<=4 or not s.get("relevance") or s.get("type") not in ("real_photo","real_video"): raise SystemExit("Real relevant 2–4 second shots required")
    source=out/f"source{i}"
    h=fetch(s,source)
    if h in seen: raise SystemExit("Repeated visual")
    seen.add(h)
    clip=out/f"shot{i}.mp4"
    if s["type"]=="real_photo":
        with Image.open(source) as im:
            im.convert("RGB").save(out/f"photo{i}.jpg")
        inp=["-loop","1","-i",str(out/f"photo{i}.jpg")]
    else: inp=["-stream_loop","-1","-i",str(source)]
    run("ffmpeg","-v","error","-y",*inp,"-t",str(s["duration"]),"-vf","scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30","-an","-c:v","libx264","-preset","veryfast","-pix_fmt","yuv420p",str(clip))
    clips.append(clip)
(out/"concat.txt").write_text("".join("file '"+c.name+"'\n" for c in clips))
(out/"subtitles.srt").write_text(plan["subtitles"],encoding="utf-8")
run("ffmpeg","-v","error","-y","-f","concat","-safe","0","-i",str(out/"concat.txt"),"-i",str(out/"voice.audio"),"-stream_loop","-1","-i",str(out/"music.audio"),"-t",str(duration),"-filter_complex","[0:v]subtitles=output/subtitles.srt:force_style='FontName=Noto Sans Telugu,FontSize=18,Outline=2,MarginV=35'[v];[1:a]highpass=f=75,equalizer=f=2800:t=q:w=1:g=1.5,loudnorm=I=-16:TP=-2:LRA=12,afade=t=in:d=0.12,asplit=2[a][key];[2:a]volume=0.13[m];[m][key]sidechaincompress=threshold=0.025:ratio=7:attack=35:release=450[duck];[a][duck]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.93[aout]","-map","[v]","-map","[aout]","-c:v","libx264","-preset","veryfast","-pix_fmt","yuv420p","-c:a","aac","-ar","48000","-movflags","+faststart",str(out/"reel.mp4"))
(out/"caption.txt").write_text(plan["caption"],encoding="utf-8")
