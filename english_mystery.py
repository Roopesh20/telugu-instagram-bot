import requests, subprocess, pathlib, json, math, hashlib, re, os
from PIL import Image, ImageOps
out=pathlib.Path("output");out.mkdir(exist_ok=True)
s=requests.Session();s.headers["User-Agent"]="MysteryReelEditor/1.0 (public domain media editing; GitHub Roopesh20/telugu-instagram-bot)"
def run(*a): subprocess.run(a,check=True)
def commons(params):
    r=s.get("https://commons.wikimedia.org/w/api.php",params={"format":"json",**params},timeout=45);r.raise_for_status();return r.json()
def download(url,p):
    with s.get(url,stream=True,timeout=90) as r:
        r.raise_for_status()
        with p.open("wb") as f:
            for b in r.iter_content(65536):f.write(b)
audio=commons({"action":"query","titles":"File:Yellow wallpaper gilman jy.ogg","prop":"imageinfo","iiprop":"url|extmetadata"})["query"]["pages"]
info=next(iter(audio.values()))["imageinfo"][0]
download(info["url"],out/"source.ogg")
run("ffmpeg","-v","error","-y","-i",str(out/"source.ogg"),"-t","115","-ac","1","-ar","16000",str(out/"sample.wav"))
from faster_whisper import WhisperModel
model=WhisperModel("small.en",device="cpu",compute_type="int8",cpu_threads=4)
import wave
import numpy as np
with wave.open(str(out/"sample.wav"),"rb") as wav:
    assert wav.getframerate()==16000 and wav.getnchannels()==1 and wav.getsampwidth()==2
    samples=np.frombuffer(wav.readframes(wav.getnframes()),dtype="<i2").astype(np.float32)/32768.0
segments,_=model.transcribe(samples,language="en",word_timestamps=True,vad_filter=True)
segments=list(segments)
# Select a coherent opening, end on a complete sentence near 60–90 seconds.
start=next((x.start for x in segments if "very seldom" in x.text.lower()),None)
if start is None: raise SystemExit("Opening passage not recognized; review audio.")
ends=[x.end for x in segments if 60<=x.end-start<=100 and x.text.strip().endswith((".","!","?"))]
if not ends: raise SystemExit("No verified sentence boundary found")
end=min(ends,key=lambda x:abs(x-start-75))
duration=end-start
def ts(x):
    ms=round(max(0,x)*1000);return f"{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}"
words=[w for seg in segments for w in (seg.words or []) if w.start>=start-.05 and w.end<=end+.05]
if not words:raise SystemExit("No subtitle words")
lines=[]
for i in range(0,len(words),6):
    group=words[i:i+6];lines.append(f"{len(lines)+1}\n{ts(group[0].start-start)} --> {ts(min(duration,group[-1].end-start))}\n{''.join(w.word for w in group).strip()}\n")
(out/"subtitles.srt").write_text("\n".join(lines))
run("ffmpeg","-v","error","-y","-ss",str(start),"-i",str(out/"source.ogg"),"-t",str(duration),"-af","highpass=f=75,loudnorm=I=-16:TP=-2:LRA=12,afade=t=in:d=0.1",str(out/"voice.wav"))
# Use actual public-domain historical photographs, not generated pictures.
queries=["Victorian country house photograph","Victorian garden photograph","Victorian bedroom photograph","Victorian interior photograph","Victorian wallpaper photograph","Victorian window photograph"]
need=math.ceil(duration/2.8); assets=[]; seen=set()
for q in queries:
    result=commons({"action":"query","generator":"search","gsrsearch":q+" filetype:bitmap","gsrnamespace":6,"gsrlimit":30,"prop":"imageinfo","iiprop":"url|extmetadata","iiurlwidth":1280})
    for page in result.get("query",{}).get("pages",{}).values():
        info=page.get("imageinfo",[{}])[0];meta=info.get("extmetadata",{})
        lic=meta.get("LicenseShortName",{}).get("value","")
        if lic not in ("Public domain","CC0","PDM"):continue
        if page["pageid"] in seen or not info.get("thumburl"):continue
        i=len(assets);p=out/f"photo{i}.jpg"
        try:
            download(info["thumburl"],p)
            with Image.open(p) as im:
                if im.width<500 or im.height<400:continue
                im=ImageOps.fit(im.convert("RGB"),(1080,1920));im.save(p,quality=92)
            seen.add(page["pageid"]);assets.append((p,page["title"],info.get("descriptionurl",""),lic))
        except Exception:continue
        if len(assets)>=need:break
    if len(assets)>=need:break
if len(assets)<need:raise SystemExit(f"Only {len(assets)} eligible photos; need {need}")
if len({hashlib.sha256(p.read_bytes()).hexdigest() for p,*_ in assets})!=need:raise SystemExit("Duplicate photos")
# Original non-melodic suspense sound bed, not another performer's music.
run("ffmpeg","-v","error","-y","-f","lavfi","-i","aevalsrc=0.025*sin(2*PI*55*t)*(0.65+0.35*sin(2*PI*0.15*t))+0.012*sin(2*PI*82.41*t):s=48000","-t",str(duration),str(out/"bed.wav"))
shot=duration/need
for i,(p,*_) in enumerate(assets):
    run("ffmpeg","-v","error","-y","-loop","1","-i",str(p),"-t",str(shot),"-vf","scale=1080:1920,setsar=1,fps=30","-an","-c:v","libx264","-threads","2","-preset","ultrafast","-pix_fmt","yuv420p",str(out/f"shot{i}.mp4"))
(out/"concat.txt").write_text("".join(f"file 'shot{i}.mp4'\n" for i in range(need)))
run("ffmpeg","-v","error","-y","-f","concat","-safe","0","-i",str(out/"concat.txt"),"-i",str(out/"voice.wav"),"-i",str(out/"bed.wav"),"-t",str(duration),"-filter_complex","[0:v]subtitles=output/subtitles.srt:force_style='FontName=DejaVu Sans,FontSize=18,Outline=2,MarginV=40'[v];[1:a]asplit=2[a][key];[2:a][key]sidechaincompress=threshold=0.025:ratio=6:attack=35:release=450[b];[a][b]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.93[aout]","-map","[v]","-map","[aout]","-c:v","libx264","-preset","veryfast","-crf","23","-pix_fmt","yuv420p","-c:a","aac","-ar","48000","-movflags","+faststart",str(out/"reel.mp4"))
(out/"caption.txt").write_text("The Yellow Wallpaper | Part 1 — psychological horror fiction by Charlotte Perkins Gilman, read by Justine Young (LibriVox). Historical photographs are illustrative, not actual scenes. #Mystery #PsychologicalHorror #Storytelling #Part1")
(out/"sources.json").write_text(json.dumps([{"title":t,"url":u,"license":l} for _,t,u,l in assets],indent=2))
print(f"Rendered {duration:.1f}s with {need} distinct real images, each {shot:.2f}s.")
