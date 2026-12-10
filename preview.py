import asyncio, subprocess, pathlib, json, math, random
from PIL import Image, ImageDraw, ImageFont
import edge_tts

OUT=pathlib.Path("output")
OUT.mkdir(exist_ok=True)
FONT="/usr/share/fonts/truetype/noto/NotoSansTelugu-Regular.ttf"
scenes=[
("ఆకాశం నీలంగా ఎందుకు కనిపిస్తుంది?", "రోజూ ఆకాశాన్ని చూస్తాం. కానీ అది నీలంగా ఎందుకు కనిపిస్తుందో తెలుసా?", "sky"),
("సూర్యకాంతిలో ఎన్నో రంగులు", "సూర్యుడి నుంచి వచ్చే తెల్లని కాంతిలో ఎన్నో రంగులు ఉంటాయి.", "sun"),
("గాలిలో కాంతి చెదరడం", "వాతావరణంలోని చిన్న అణువులు కాంతిని అన్ని దిశల్లో చెదరగొడతాయి.", "scatter"),
("నీలి కాంతి ఎక్కువగా చెదురుతుంది", "ఎరుపు కాంతి కంటే నీలి కాంతి ఎక్కువగా చెదురుతుంది. అందుకే ఆకాశం నీలంగా కనిపిస్తుంది.", "blue"),
("సాయంత్రం ఎరుపు రంగు ఎందుకు?", "సూర్యాస్తమయం సమయంలో కాంతి ఎక్కువ దూరం ప్రయాణిస్తుంది. నీలి కాంతి ఎక్కువగా చెదిరిపోయి, ఎరుపు రంగు మనకు కనిపిస్తుంది.", "sunset"),
("ప్రకృతిలో ప్రతిదీ ఒక అద్భుతం", "ఇంత చిన్న ప్రశ్న వెనుక ఎంత ఆసక్తికరమైన విజ్ఞానం ఉందో చూశారా?", "night"),
]
def run(*args):
    subprocess.run(args,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
def art(i, title, kind):
    w,h=1080,1920
    img=Image.new("RGB",(w,h))
    d=ImageDraw.Draw(img)
    palettes={"sky":((13,45,104),(94,193,232)),"sun":((31,27,68),(149,82,43)),"scatter":((10,24,52),(22,100,135)),"blue":((9,35,95),(43,128,228)),"sunset":((54,35,97),(244,128,64)),"night":((7,15,40),(45,55,105))}
    a,b=palettes[kind]
    for y in range(h):
        t=y/h
        d.line((0,y,w,y),fill=tuple(int(x+(z-x)*t) for x,z in zip(a,b)))
    rng=random.Random(i)
    if kind in ("sun","sunset"):
        cy=680 if kind=="sun" else 1100
        d.ellipse((330,cy-210,750,cy+210),fill=(255,208,101))
        if kind=="sun":
            for j in range(7):
                col=[(255,90,90),(255,160,70),(255,220,80),(90,220,120),(100,180,255),(120,110,240),(200,130,255)][j]
                d.line((540,cy,1050,cy-270+j*90),fill=col,width=15)
    elif kind in ("scatter","blue"):
        for j in range(32):
            x,y=rng.randint(60,1020),rng.randint(430,1250)
            d.ellipse((x-9,y-9,x+9,y+9),fill=(170,230,255))
            for angle in (0.3,2.2,4.3):
                d.line((x,y,x+65*math.cos(angle),y+65*math.sin(angle)),fill=(95,175,255),width=4)
    elif kind=="night":
        for j in range(100):
            x,y=rng.randrange(w),rng.randrange(1400)
            d.ellipse((x,y,x+4,y+4),fill=(230,235,255))
    else:
        for j in range(12):
            x,y=rng.randint(-100,900),rng.randint(500,1150)
            d.ellipse((x,y,x+290,y+95),fill=(196,231,247))
    d.rounded_rectangle((55,1400,1025,1690),radius=36,fill=(12,25,48))
    font=ImageFont.truetype(FONT,64)
    words=title.split()
    lines=[]; line=""
    for word in words:
        s=(line+" "+word).strip()
        if d.textlength(s,font=font)>900 and line:
            lines.append(line); line=word
        else: line=s
    lines.append(line)
    for j,line in enumerate(lines):
        d.text((540,1450+j*88),line,font=font,anchor="mt",fill="white")
    img.save(OUT/f"{i}.png")
async def main():
    clips=[]
    for i,(title,narration,kind) in enumerate(scenes):
        art(i,title,kind)
        voice=OUT/f"{i}.mp3"
        await edge_tts.Communicate(narration,"te-IN-MohanNeural",rate="+0%").save(str(voice))
        duration=float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",str(voice)]))
        clip=OUT/f"{i}.mp4"
        run("ffmpeg","-y","-loop","1","-i",str(OUT/f"{i}.png"),"-i",str(voice),"-t",str(duration),"-r","30","-c:v","libx264","-preset","veryfast","-pix_fmt","yuv420p","-c:a","aac","-ar","48000",str(clip))
        clips.append(clip)
    manifest=OUT/"concat.txt"
    manifest.write_text("".join("file '"+p.name+"'\n" for p in clips))
    run("ffmpeg","-y","-f","concat","-safe","0","-i",str(manifest),"-c","copy","-movflags","+faststart",str(OUT/"reel.mp4"))
    duration=float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",str(OUT/"reel.mp4")]))
    if not 0<duration<=120: raise SystemExit("Duration check failed")
    print(f"Preview duration: {duration:.1f}s. No publishing.")
asyncio.run(main())
