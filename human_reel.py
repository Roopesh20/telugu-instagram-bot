from PIL import Image,ImageDraw,ImageFont
from pathlib import Path
import subprocess,math,random
out=Path("output")
font="/usr/share/fonts/truetype/noto/NotoSansTelugu-Regular.ttf"
def run(*a): subprocess.run(a,check=True)
# An explicitly identified literary excerpt, not a fabricated transcript.
run("ffmpeg","-y","-ss","25","-i",str(out/"source.mp3"),"-t","55","-af","afade=t=in:d=0.4,afade=t=out:st=53:d=2,loudnorm=I=-16:TP=-1.5:LRA=11",str(out/"voice.wav"))
for i in range(11):
    im=Image.new("RGB",(1080,1920)); d=ImageDraw.Draw(im)
    a=(28+i*2,23,46); b=(145,87+i*4,60)
    for y in range(1920):
        t=y/1920
        d.line((0,y,1080,y),fill=tuple(int(x+(z-x)*t) for x,z in zip(a,b)))
    rng=random.Random(i)
    for j in range(45):
        x=rng.randrange(1080);y=rng.randrange(1200);r=rng.randrange(4,16)
        d.ellipse((x,y,x+r,y+r),fill=(211,171,126))
    d.rounded_rectangle((230,400,850,1130),radius=30,fill=(226,198,153))
    d.line((540,440,540,1090),fill=(115,76,62),width=5)
    for j in range(10):
        y=500+j*50
        for x in (275,575): d.line((x,y,x+220,y),fill=(162,130,94),width=3)
    for y,txt,size in [(220,"తెలుగు సాహిత్యం",56),(1250,"విషవాహిని",90),(1390,"సోమరాజు రామానుజరావు",48),(1510,"స్వప్న గళంలో",48),(1650,"LibriVox • Chapter 1 excerpt",36)]:
        d.text((540,y),txt,font=ImageFont.truetype(font,size),anchor="mm",fill=(255,240,210))
    im.save(out/f"frame{i:02}.png")
run("ffmpeg","-y","-framerate","1/5","-i",str(out/"frame%02d.png"),"-i",str(out/"voice.wav"),"-c:v","libx264","-preset","veryfast","-r","30","-pix_fmt","yuv420p","-c:a","aac","-b:a","128k","-shortest","-movflags","+faststart",str(out/"reel.mp4"))
(out/"caption.txt").write_text("విషవాహిని — మొదటి అధ్యాయం నుండి ఒక భాగం. రచయిత: సోమరాజు రామానుజరావు. పఠనం: Swapna (LibriVox, 2015). Source: https://librivox.org/visha-vahini-by-ramanuja-rao-somaraju/ #తెలుగు #తెలుగుసాహిత్యం",encoding="utf-8")
