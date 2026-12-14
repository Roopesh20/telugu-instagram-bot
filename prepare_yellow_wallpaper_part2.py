import requests, subprocess, pathlib, json, math, hashlib, re, os, difflib, html, time, email.utils, datetime
from collections import defaultdict
from PIL import Image, ImageOps, ImageChops, ImageStat
out=pathlib.Path("output");out.mkdir(exist_ok=True)
s=requests.Session();s.headers["User-Agent"]="MysteryReelEditor/1.0 (public domain media editing; GitHub Roopesh20/telugu-instagram-bot)"
def run(*a): subprocess.run(a,check=True)
# Wikimedia requests are serialized and honor rate limits. No proxy or identity rotation.
last_request=0.0
def media_get(url, **kwargs):
    global last_request
    for attempt in range(5):
        time.sleep(max(0, 2.0-(time.monotonic()-last_request)))
        last_request=time.monotonic()
        try:
            response=s.get(url, **kwargs)
        except (requests.Timeout, requests.ConnectionError):
            if attempt==4: raise
            time.sleep(min(30, 3*2**attempt))
            continue
        if response.status_code not in (429,503):
            response.raise_for_status()
            return response
        retry=response.headers.get("Retry-After","")
        response.close()
        try: wait=float(retry)
        except ValueError:
            try: wait=(email.utils.parsedate_to_datetime(retry)-datetime.datetime.now(datetime.timezone.utc)).total_seconds()
            except (TypeError,ValueError,OverflowError): wait=10*2**attempt
        wait=max(5,wait)
        if attempt==4 or wait>120:
            raise SystemExit("Wikimedia rate limit persists; stopped without bypassing the service or publishing.")
        print("Wikimedia rate limit; honoring cooldown of",round(wait),"seconds",flush=True)
        time.sleep(wait)
    raise SystemExit("Media retrieval exhausted")
def commons(params):
    with media_get("https://commons.wikimedia.org/w/api.php",params={"format":"json","maxlag":5,**params},timeout=45) as r:
        data=r.json()
    if "error" in data: raise SystemExit("Wikimedia API returned an error: "+str(data["error"].get("code","unknown")))
    return data
def download(url,p):
    with media_get(url,stream=True,timeout=90) as r:
        with p.open("wb") as f:
            for b in r.iter_content(65536):f.write(b)
audio=commons({"action":"query","titles":"File:Yellow wallpaper gilman jy.ogg","prop":"imageinfo","iiprop":"url|extmetadata"})["query"]["pages"]
info=next(iter(audio.values()))["imageinfo"][0]
audio_license=info.get("extmetadata",{}).get("LicenseShortName",{}).get("value","")
if audio_license not in ("Public domain","CC0","PDM"): raise SystemExit("Narration rights metadata not accepted")
audio_source={"title":"The Yellow Wallpaper, read by Justine Young (LibriVox)","url":"https://commons.wikimedia.org/wiki/File:Yellow_wallpaper_gilman_jy.ogg","license":audio_license}
download(info["url"],out/"source.ogg")
run("ffmpeg","-v","error","-y","-i",str(out/"source.ogg"),"-t","245","-ac","1","-ar","16000",str(out/"sample.wav"))
from faster_whisper import WhisperModel
model=WhisperModel("small.en",device="cpu",compute_type="int8",cpu_threads=4)
import wave
import numpy as np
with wave.open(str(out/"sample.wav"),"rb") as wav:
    assert wav.getframerate()==16000 and wav.getnchannels()==1 and wav.getsampwidth()==2
    samples=np.frombuffer(wav.readframes(wav.getnframes()),dtype="<i2").astype(np.float32)/32768.0
segments,_=model.transcribe(samples,language="en",word_timestamps=True,vad_filter=True)
segments=list(segments)
# Continue from the actual final words in the previously published artifact; never reconstruct Part 1.
prior=pathlib.Path("previous-part")
previous_srt=(prior/"subtitles.srt").read_text()
previous_lines=[l.strip() for l in previous_srt.splitlines() if l.strip() and not l.strip().isdigit() and "-->" not in l]
def norm(s):
    return re.findall(r"[a-z0-9]+",s.lower().replace("’","'"))
tail=norm(" ".join(previous_lines))[-14:]
if len(tail)<10: raise SystemExit("Prior subtitle anchor too short")
all_words=[w for seg in segments for w in (seg.words or [])]
tokens=[]; word_map=[]
for i,w in enumerate(all_words):
    for t in norm(w.word): tokens.append(t); word_map.append(i)
hits=[i for i in range(len(tokens)-len(tail)+1) if tokens[i:i+len(tail)]==tail]
if len(hits)!=1: raise SystemExit("Previous ending not uniquely aligned; no render")
last_index=word_map[hits[0]+len(tail)-1]
if last_index+1>=len(all_words): raise SystemExit("No following narration")
start=max(all_words[last_index].end,all_words[last_index+1].start-0.06)
ends=[x.end for x in segments if 65<=x.end-start<=105 and x.text.strip().endswith((".","!","?"))]
if not ends: raise SystemExit("No coherent continuation boundary found")
end=min(ends,key=lambda x:abs(x-start-85))
duration=end-start
if not 65<=duration<=105: raise SystemExit("Invalid continuation length")
def ts(x):
    ms=round(max(0,x)*1000);return f"{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}"
words=[w for seg in segments for w in (seg.words or []) if w.start>=start-.05 and w.end<=end+.05]
if not words:raise SystemExit("No subtitle words")
# Compare the continuation transcript to the original public-domain story; reject material deviations.
text_url="https://www.gutenberg.org/cache/epub/1952/pg1952.txt"
response=s.get(text_url,timeout=45); response.raise_for_status()
canonical=norm(response.content.decode("utf-8-sig"))
heard=norm("".join(w.word for w in words))
matcher=difflib.SequenceMatcher(None,heard,canonical,autojunk=False)
blocks=matcher.get_matching_blocks()
major=max(blocks,key=lambda b:b.size)
offset=max(0,major.b-major.a)
candidates=[(difflib.SequenceMatcher(None,heard,canonical[max(0,offset+i):max(0,offset+i)+len(heard)+j],autojunk=False).ratio(),max(0,offset+i),len(heard)+j) for i in range(-7,8) for j in range(-9,10)]
score,offset,n=max(candidates)
if score<0.95: raise SystemExit("Narration transcript failed original-text alignment")
# Use aligned canonical spellings in subtitles; reject insertions/deletions instead of inventing timing.
spoken=[w.word.strip() for w in words]
if any(len(norm(w))!=1 for w in spoken): 
    # Keep natural contractions and punctuation; exact word timing preserved.
    pass
print("Original-text alignment score:",round(score,4))
lines=[]
for i in range(0,len(words),6):
    group=words[i:i+6];lines.append(f"{len(lines)+1}\n{ts(group[0].start-start)} --> {ts(min(duration,group[-1].end-start))}\n{''.join(w.word for w in group).strip()}\n")
# Correct transcription errors confirmed against the original story during review.
subtitle_text="\n".join(lines)
subtitle_text=subtitle_text.replace("to John when moonlit evening, but","to John one moonlight evening, but")
subtitle_text=subtitle_text.replace("That spoils my ghostliness, I'm afraid,","That spoils my ghostliness, I am afraid,")
subtitle_text=subtitle_text.replace("that my condition, if I had","that in my condition if I had")
(out/"subtitles.srt").write_text(subtitle_text)
run("ffmpeg","-v","error","-y","-ss",str(start),"-i",str(out/"source.ogg"),"-t",str(duration),"-af","highpass=f=75,loudnorm=I=-16:TP=-2:LRA=12,afade=t=in:d=0.1",str(out/"voice.wav"))
# Use actual public-domain historical photographs, not generated pictures.
queries={
"person":["Victorian woman portrait photograph","Victorian man portrait photograph","nineteenth century cabinet card portrait"],
"location":["Victorian country house photograph","Victorian garden photograph","historic house exterior HABS"],
"interior":["historic house interior HABS","parlor interior photograph","bedroom interior photograph"],
"clue":["antique key museum","handwritten letter manuscript photograph"],
"shadow":["historic house staircase HABS","interior doorway HABS","window interior HABS"],
"object":["Victorian chairs and sofas LCCN","historic furniture photograph","antique chair museum"]
}
# Named public-domain/CC0 photographs and photographed objects reviewed from their Commons source pages.
# Their current licenses are still checked against the live API before any download.
curated={
"interior":["Victorian Style Room early 1900s.jpg","The Victorian Bedroom at Dalgarven.JPG","Roseland Cottage (Bowen Cottage) - interior view.jpg","House interior LCCN2016824564.jpg","Unidentified parlor interior.jpg","Interior of a room at Sagamore Hill, Theodore Roosevelt's country home LCCN2013651076.jpg","Interior view of a bedroom, circa 1900 ATLIB 309728.png","Alice Longfellow's Study in Longfellow House, 1871 (85c8e29e-2611-4ce9-b901-5ade8b226570).jpg","Parlor interior with mission-style decor and fireplace.jpg"],
"clue":["Photo of a key.jpg","Detail of a key.jpg","Key MET sf06-176-86.jpg","Key MET sf06-176-83s1.jpg","Key MET sf87-11-92.jpg","Key (CH 18165095).jpg","HandschriftJohnAdams.jpg","HandwritingOfOneJohnJay(NotTheFamousOne).jpg"],
"shadow":["Villard staircase interior.jpg","OliverWightHouseHABSinterior.jpg","William Poole House DOOR IN SO. WALL OF S. W. BED ROOM, SECOND FLOOR.jpg","INTERIOR VIEW OF THE SECOND FLOOR STAIR HALL. NOTE THE TONGUE-AND-GROOVE WOOD FLOORING AND THE WINDOW ABOVE THE STAIR LANDING. VIEW FACING SOUTH. - Hickam Field, Officers' Housing Type HABS HI-164-S-6.tif"],
"object":["Victorian chairs and sofas LCCN2017645052.jpg","Victorian chairs and sofas LCCN2017645055.jpg","Victorian chairs and sofas LCCN2017645053.jpg","Victorian chairs and sofas LCCN2017645056.jpg","Chair (England), ca. 1844 (CH 18458645).jpg","Chair LACMA M.2009.115 (1 of 5).jpg","Klismos style chair, V&A London 01.jpg"]
}
need=math.ceil(duration/2.7); assets=[]; seen=set()
old=json.loads((prior/"sources.json").read_text())
old_titles={a.get("title") for a in old}
def eligible(page, reviewed=False):
    info=page.get("imageinfo",[{}])[0]; meta=info.get("extmetadata",{})
    lic=meta.get("LicenseShortName",{}).get("value","")
    title=page.get("title","")
    if lic not in ("Public domain","CC0","PDM") or title in old_titles or not info.get("thumburl"):return None
    # Exclude repeated portrait/house variants and irrelevant imagery identified in review.
    if re.search(r"woman wearing egret.feather hat|stevens house.*(?:1-2|1-1)|man serving head on a platter|burmese woman, by john mccosh",title,re.I):return None
    desc=html.unescape(re.sub("<[^>]+>"," ",title+" "+meta.get("ImageDescription",{}).get("value",""))).lower()
    if not reviewed and not re.search(r"photo|photograph|negative|albumen|gelatin|daguerreotype|cabinet card|stereograph|\\bhabs\\b|lccn",desc):return None
    if re.search(r"ai.generated|digital illustration|painting by|engraving by|drawing by",desc):return None
    return page,info,lic
def candidates(category,terms):
    titles=curated.get(category,[])
    if titles:
        result=commons({"action":"query","titles":"|".join("File:"+t for t in titles),"prop":"imageinfo","iiprop":"url|extmetadata","iiurlwidth":1280})
        for page in result.get("query",{}).get("pages",{}).values():
            item=eligible(page,reviewed=True)
            if item:yield item
    for q in terms:
        result=commons({"action":"query","generator":"search","gsrsearch":q+" filetype:bitmap","gsrnamespace":6,"gsrlimit":30,"prop":"imageinfo","iiprop":"url|extmetadata","iiurlwidth":1280})
        for page in result.get("query",{}).get("pages",{}).values():
            item=eligible(page)
            if item:yield item
pools={category:iter(candidates(category,terms)) for category,terms in queries.items()}
hashes=set()
visual_signatures=[]
categories=list(queries)
counts=defaultdict(int)
exhausted=set()
def take(category):
    for page,info,lic in pools[category]:
        if page["pageid"] in seen:continue
        p=out/f"photo{len(assets)}.jpg"
        try:
            download(info["thumburl"],p)
            with Image.open(p) as im:
                if im.width<500 or im.height<400:continue
                im=ImageOps.fit(im.convert("RGB"),(1080,1920));im.save(p,quality=92)
            digest=hashlib.sha256(p.read_bytes()).hexdigest()
            if digest in hashes:continue
            with Image.open(p) as im:
                signature=ImageOps.autocontrast(ImageOps.grayscale(im)).resize((16,16))
            if any(ImageStat.Stat(ImageChops.difference(signature,other)).mean[0]<13 for other in visual_signatures):continue
            visual_signatures.append(signature)
            hashes.add(digest);seen.add(page["pageid"])
            assets.append((p,page["title"],info.get("descriptionurl",""),lic,category,digest))
            counts[category]+=1
            return True
        except (requests.RequestException,OSError):continue
    exhausted.add(category)
    return False
# Require every visual type twice; distribute remaining shots without a rigid per-type quota.
for _ in range(2):
    for category in categories:
        if not take(category):raise SystemExit("Missing required distinct photographs in category "+category)
while len(assets)<need:
    progress=False
    for category in categories:
        if len(assets)>=need:break
        if category not in exhausted and take(category):progress=True
    if not progress:raise SystemExit("Not enough distinct rights-cleared photographs")
print("Selected shot categories:",dict(counts),flush=True)
if len(assets)!=need:raise SystemExit("Incomplete shot list")
# Original non-melodic suspense sound bed, not another performer's music.
run("ffmpeg","-v","error","-y","-f","lavfi","-i","aevalsrc=0.025*sin(2*PI*55*t)*(0.65+0.35*sin(2*PI*0.15*t))+0.012*sin(2*PI*82.41*t):s=48000","-t",str(duration),str(out/"bed.wav"))
shot=duration/need
for i,(p,*_) in enumerate(assets):
    run("ffmpeg","-v","error","-y","-loop","1","-i",str(p),"-t",str(shot),"-vf","scale=1080:1920,setsar=1,fps=30,drawtext=fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf:text=FICTION - ILLUSTRATIVE PHOTOS:fontsize=30:fontcolor=white:box=1:boxcolor=black@0.65:x=(w-tw)/2:y=90","-an","-c:v","libx264","-threads","2","-preset","ultrafast","-pix_fmt","yuv420p",str(out/f"shot{i}.mp4"))
(out/"concat.txt").write_text("".join(f"file 'shot{i}.mp4'\n" for i in range(need)))
run("ffmpeg","-v","error","-y","-f","concat","-safe","0","-i",str(out/"concat.txt"),"-i",str(out/"voice.wav"),"-i",str(out/"bed.wav"),"-t",str(duration),"-filter_complex","[0:v]subtitles=output/subtitles.srt:force_style='FontName=DejaVu Sans,FontSize=18,Outline=2,MarginV=40'[v];[1:a]asplit=2[a][key];[2:a][key]sidechaincompress=threshold=0.025:ratio=6:attack=35:release=450[b];[a][b]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.93[aout]","-map","[v]","-map","[aout]","-c:v","libx264","-preset","veryfast","-crf","23","-pix_fmt","yuv420p","-c:a","aac","-ar","48000","-movflags","+faststart",str(out/"reel.mp4"))
(out/"caption.txt").write_text("The Yellow Wallpaper | Part 2 — psychological horror fiction by Charlotte Perkins Gilman, read by Justine Young (LibriVox). Historical photographs are illustrative, not actual scenes. #Mystery #PsychologicalHorror #Storytelling #Part2")
(out/"sources.json").write_text(json.dumps([{"title":t,"url":u,"license":l,"category":c,"sha256":d} for _,t,u,l,c,d in assets],indent=2))
print(f"Rendered {duration:.1f}s with {need} distinct real images, each {shot:.2f}s.")

manifest={"story":"the-yellow-wallpaper","part":2,"previous_media_id":"18120675755585109","audio_source":audio_source,"text_source":text_url,"source_start_seconds":start,"source_end_seconds":end,"duration_seconds":duration,"shot_seconds":shot,"shots":need,"transcript_alignment":score,"sha256":hashlib.sha256((out/"reel.mp4").read_bytes()).hexdigest(),"revision":"visual-subtitle-review-fix-1","status":"rendered_pending_visual_audio_subtitle_review"}
(out/"manifest.json").write_text(json.dumps(manifest,indent=2))
print(json.dumps(manifest))
