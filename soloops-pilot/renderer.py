"""SoloOps editorial cut renderer. No claim of AI vision, voice, or auto publishing."""
import subprocess
from pathlib import Path

W,H,FPS=720,1280,24
FONT="/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
def call(cmd, timeout=180):
    try:
        return subprocess.run(cmd,check=True,capture_output=True,text=True,timeout=timeout)
    except subprocess.CalledProcessError as e:
        raise RuntimeError((e.stderr or "FFmpeg failed")[-900:]) from e

def textfile(dest, name, value):
    p=dest/(name+".txt")
    p.write_text(str(value).strip(),encoding="utf-8")
    return p

def probe_duration(src):
    r=call(["ffprobe","-v","error","-show_entries","format=duration","-of","default=nokey=1:noprint_wrappers=1",str(src)],15)
    try:return max(0.1,float(r.stdout.strip()))
    except ValueError:return 3.0

def clip(src, out, index, seconds, style):
    ext=src.suffix.lower()
    cmd=["ffmpeg","-hide_banner","-loglevel","error","-y"]
    if ext in {".jpg",".jpeg",".png",".webp"}:
        cmd+=["-loop","1","-framerate",str(FPS),"-t",str(seconds),"-i",str(src)]
    else:
        cmd+=["-ss","0","-t",str(seconds),"-i",str(src)]
    if style=="dynamic":
        image="scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,setsar=1"
    else:
        image=("split=2[bgsrc][fgsrc];"
               "[bgsrc]scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,"
               "boxblur=14:2,eq=brightness=-0.10[bg];"
               "[fgsrc]scale=700:1170:force_original_aspect_ratio=decrease,setsar=1[fg];"
               "[bg][fg]overlay=(W-w)/2:(H-h)/2")
    fading=max(seconds-0.19,0.6)
    vf=(image+",format=yuv420p,eq=contrast=1.06:saturation=1.07,"
        "fade=t=in:st=0:d=0.12,"
        f"fade=t=out:st={fading:.2f}:d=0.18,"
        "setsar=1")
    cmd+=["-vf",vf,"-an","-r",str(FPS),"-c:v","libx264","-preset","ultrafast","-crf","23",
          "-pix_fmt","yuv420p","-t",str(seconds),"-movflags","+faststart",str(out)]
    call(cmd,150)

def slate(out, dest, key, title, detail, accent, duration=1.35):
    titlefile=textfile(dest,key+"_title",title[:65])
    detailfile=textfile(dest,key+"_detail",detail[:110])
    brandfile=textfile(dest,key+"_brand","JING / DRIVES")
    accent_colors={"luxury":"0xe4c48c","clean":"0xc1d6e8","dynamic":"0xef7756"}
    col=accent_colors.get(accent,"0xe4c48c")
    vf=(
      "drawbox=x=52:y=450:w=90:h=6:color="+col+":t=fill,"
      f"drawtext=fontfile={FONT}:textfile={brandfile}:fontsize=28:fontcolor={col}:x=52:y=90,"
      f"drawtext=fontfile={FONT}:textfile={titlefile}:fontsize=51:fontcolor=white:x=52:y=540:line_spacing=14,"
      f"drawtext=fontfile={FONT}:textfile={detailfile}:fontsize=27:fontcolor=0xced5dd:x=52:y=790:line_spacing=14,"
      "fade=t=in:st=0:d=0.22,"
      f"fade=t=out:st={duration-0.25:.2f}:d=0.25,format=yuv420p"
    )
    cmd=["ffmpeg","-hide_banner","-loglevel","error","-y","-f","lavfi","-i",
         f"color=c=0x101824:s={W}x{H}:r={FPS}:d={duration}",
         "-vf",vf,"-an","-r",str(FPS),"-c:v","libx264","-preset","ultrafast","-crf","23",
         "-pix_fmt","yuv420p","-t",str(duration),str(out)]
    call(cmd,120)

def render(sources, dest, options, music=None):
    """Create 2 review-only vertical reels with verified user-written copy."""
    dest=Path(dest);dest.mkdir(parents=True,exist_ok=True)
    style=options.get("style","luxury")
    secs={"luxury":3.25,"clean":3.0,"dynamic":2.2}.get(style,3)
    base=[]
    for idx,src in enumerate(sources):
        sec=secs if src.suffix.lower() in {".jpg",".jpeg",".png",".webp"} else min(secs,probe_duration(src))
        out=dest/f"shot_{idx:02d}.mp4"
        clip(src,out,idx,sec,style)
        base.append((out,sec))
    paths={}
    for lang in ("en","zh"):
        head=options.get("headline_"+lang) or options.get("vehicle") or "Vehicle spotlight"
        cta=options.get("cta_"+lang) or ("預約看車" if lang=="zh" else "Arrange a viewing")
        subtitle="JING DRIVES / VANCOUVER" if lang=="en" else "JING DRIVES / 溫哥華"
        opening=dest/f"opening_{lang}.mp4"
        ending=dest/f"ending_{lang}.mp4"
        slate(opening,dest,"opening_"+lang,head,subtitle,style,1.45)
        slate(ending,dest,"ending_"+lang,cta,subtitle+"  /  MESSAGE TO ENQUIRE",style,1.75)
        parts=[opening]+[p for p,_ in base]+[ending]
        listing=dest/f"files_{lang}.txt"
        listing.write_text("".join("file '"+str(p)+"'\n" for p in parts))
        out=dest/f"{lang}.mp4"
        total=1.45+sum(sec for _,sec in base)+1.75
        cmd=["ffmpeg","-hide_banner","-loglevel","error","-y","-f","concat","-safe","0","-i",str(listing)]
        if music:
            cmd+=["-stream_loop","-1","-i",str(music),"-map","0:v:0","-map","1:a:0",
                  "-af",f"volume=0.45,afade=t=in:st=0:d=0.5,afade=t=out:st={max(0,total-1.3):.2f}:d=1.2",
                  "-c:a","aac","-b:a","128k","-shortest"]
        else:
            cmd+=["-an"]
        cmd+=["-c:v","libx264","-preset","ultrafast","-crf","23",
              "-pix_fmt","yuv420p","-r",str(FPS),"-movflags","+faststart",str(out)]
        call(cmd,240)
        paths[lang]=out
    return paths
