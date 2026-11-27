import base64, hmac, os, secrets, subprocess, tempfile, threading, uuid
from pathlib import Path
from fastapi import FastAPI, Request, UploadFile, File, BackgroundTasks, HTTPException
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

USER = os.environ.get("SOLOOPS_PILOT_USER", "pilot-admin")
PASSWORD = os.environ.get("SOLOOPS_PILOT_PASSWORD", "")
if len(PASSWORD) < 16:
    raise RuntimeError("SOLOOPS_PILOT_PASSWORD must be at least 16 characters")
ROOT = Path("/tmp/soloops-pilot")
ROOT.mkdir(exist_ok=True)
JOBS = {}
LOCK = threading.Lock()
MAX_FILES = 4
MAX_BYTES = 25 * 1024 * 1024
app = FastAPI(title="SoloOps Video Pilot", docs_url=None, redoc_url=None, openapi_url=None)

@app.middleware("http")
async def require_login(request: Request, call_next):
    if request.url.path == "/healthz":
        return await call_next(request)
    value = request.headers.get("authorization", "")
    u, p = "", ""
    if value.startswith("Basic "):
        try:
            u, p = base64.b64decode(value[6:].strip(), validate=True).decode().split(":", 1)
        except Exception:
            pass
    if not (hmac.compare_digest(u, USER) and hmac.compare_digest(p, PASSWORD)):
        return JSONResponse({"error":"Sign in required"}, status_code=401, headers={"WWW-Authenticate":"Basic realm=\"SoloOps Pilot\"", "Cache-Control":"no-store"})
    if request.method not in ("GET", "HEAD"):
        if request.headers.get("x-soloops-request") != "1":
            return JSONResponse({"error":"Missing verification header"}, status_code=403)
        origin = request.headers.get("origin")
        host = request.headers.get("host","")
        if origin and origin != "https://" + host and origin != "http://" + host:
            return JSONResponse({"error":"Cross-site request blocked"}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response

@app.get("/healthz")
def health():
    return {"ok": True, "mode": "isolated-test", "auto_publish": False}

PAGE = """<!DOCTYPE html><html lang="en"><head><meta name="viewport" content="width=device-width,initial-scale=1"><meta charset="utf-8"><title>SoloOps | Jing Drives</title><style>
:root{font-family:system-ui,sans-serif;background:#0e1520;color:#e8edf5}body{max-width:850px;margin:36px auto;padding:0 18px}h1{font-size:36px}.eyebrow{color:#dfbb7d;font-weight:bold;letter-spacing:2px}.panel{padding:24px;border:1px solid #3a485a;border-radius:16px;background:#172330;margin:18px 0}label{display:block;margin:18px 0 8px}input{display:block;color:#e8edf5;background:#0f1823;border:1px solid #52647b;border-radius:8px;padding:12px;width:100%;box-sizing:border-box}button{padding:13px 22px;background:#e1bc7e;color:#15191e;border:none;border-radius:8px;font-weight:bold;cursor:pointer}a{color:#edcc8f}.muted{color:#a7b8c7}.job{padding:13px;border-bottom:1px solid #3c4a58}.note{padding:13px;border-left:3px solid #e1bc7e;background:#252b2e}
</style></head><body><div class="eyebrow">SOLOOPS AI · PILOT 001</div><h1>JING DRIVES — Video Studio</h1><p class="muted">Upload authorized footage and get two bilingual draft reels. This is a limited cloud proof of concept, not the full AI operations platform.</p><div class="note">Video drafts are never posted automatically. Verify vehicle condition, pricing and compliance before publication. Do not upload sensitive personal information. Storage is temporary; files may be erased on restart.</div><div class="panel"><h2>Create video</h2><form id="form"><label>Up to four photos / video clips (25 MB total)</label><input name="files" type="file" accept=".jpg,.jpeg,.png,.mp4,.mov" multiple required><button type="submit">Generate bilingual reels</button><p id="feedback" class="muted"></p></form></div><div class="panel"><h2>Recent jobs</h2><div id="jobs">Loading...</div><button onclick="refresh()">Refresh</button></div>
<script>
const feedback=document.getElementById('feedback');
async function refresh(){try{let r=await fetch('/jobs',{cache:'no-store'});if(!r.ok)throw Error('Access error');let jobs=await r.json();let root=document.getElementById('jobs');root.replaceChildren();for(let j of jobs){let el=document.createElement('div');el.className='job';el.textContent=j.id.slice(0,8)+' · '+j.status+' ';if(j.status==='review_required'){for(let lang of ['en','zh']){let a=document.createElement('a');a.href='/jobs/'+j.id+'/'+lang+'.mp4';a.textContent=lang==='en'?' English MP4':' 中文 MP4';a.style.marginLeft='12px';el.append(a)}}else if(j.error){el.append(document.createTextNode(j.error))}root.append(el)}if(!jobs.length)root.textContent='No jobs yet.'}catch(e){feedback.textContent=e.message}}
document.getElementById('form').addEventListener('submit',async function(ev){ev.preventDefault();feedback.textContent='Uploading...';let body=new FormData(this);try{let r=await fetch('/jobs',{method:'POST',headers:{'X-SoloOps-Request':'1'},body});let data=await r.json();if(!r.ok)throw Error(data.detail||data.error||'Upload failed');feedback.textContent='Job '+data.id.slice(0,8)+' queued. Refresh for results.';this.reset();refresh()}catch(e){feedback.textContent=e.message}});
refresh();setInterval(refresh,9000)
</script></body></html>"""

@app.get("/", response_class=HTMLResponse)
def home():
    return PAGE

@app.get("/jobs")
def list_jobs():
    return [{"id":i, "status":v["status"], "error":v.get("error","")} for i,v in list(JOBS.items())[-12:][::-1]]

def run_job(job_id, sources):
    with LOCK:
        record = JOBS[job_id]
        record["status"] = "rendering"
        dest = ROOT / job_id
        try:
            pieces = []
            for index, src in enumerate(sources):
                piece = dest / ("part%02d.mp4" % index)
                is_photo = src.suffix.lower() in (".jpg",".jpeg",".png")
                cmd = ["ffmpeg", "-v","error","-y"]
                if is_photo:
                    cmd += ["-loop","1","-framerate","24","-t","3","-i",str(src)]
                else:
                    cmd += ["-ss","0","-t","3","-i",str(src)]
                cmd += ["-vf","scale=720:1280:force_original_aspect_ratio=decrease,pad=720:1280:(ow-iw)/2:(oh-ih)/2:color=0x111820,setsar=1,fps=24","-an","-c:v","libx264","-preset","ultrafast","-crf","27","-pix_fmt","yuv420p","-t","3",str(piece)]
                subprocess.run(cmd,check=True,timeout=90,capture_output=True)
                pieces.append(piece)
            listing = dest / "segments.txt"
            listing.write_text("".join("file '"+str(p)+"'\n" for p in pieces))
            for lang,title in [("en","JING DRIVES | Used Cars Vancouver"),("zh","JING DRIVES | Vancouver Auto")]:
                out = dest / (lang+".mp4")
                cmd=["ffmpeg","-v","error","-y","-f","concat","-safe","0","-i",str(listing),"-vf","drawtext=text='"+title+"':fontcolor=white:fontsize=28:x=(w-text_w)/2:y=90:box=1:boxcolor=black@0.55:boxborderw=16","-c:v","libx264","-preset","ultrafast","-crf","26","-pix_fmt","yuv420p","-movflags","+faststart",str(out)]
                subprocess.run(cmd,check=True,timeout=120,capture_output=True)
            record["status"]="review_required"
        except Exception as exc:
            record["status"]="failed"
            record["error"]=str(exc)[:200]

@app.post("/jobs")
async def submit(background: BackgroundTasks, files: list[UploadFile] = File(...)):
    if not files or len(files) > MAX_FILES:
        raise HTTPException(400, "Choose 1-4 files")
    job_id=uuid.uuid4().hex
    folder=ROOT/job_id
    folder.mkdir(parents=True, exist_ok=True)
    paths=[]
    total=0
    for item in files:
        suffix=Path(item.filename or "").suffix.lower()
        if suffix not in (".jpg",".jpeg",".png",".mp4",".mov"):
            raise HTTPException(400,"Only JPG PNG MP4 MOV supported")
        dest=folder/(str(len(paths))+suffix)
        with dest.open("wb") as handle:
            while True:
                chunk=await item.read(1024*1024)
                if not chunk:break
                total+=len(chunk)
                if total>MAX_BYTES:
                    raise HTTPException(413,"Upload exceeds 25MB limit")
                handle.write(chunk)
        probe=subprocess.run(["ffprobe","-v","error","-show_entries","stream=codec_type","-of","default=noprint_wrappers=1",str(dest)],capture_output=True,text=True,timeout=12)
        if probe.returncode or "video" not in probe.stdout:
            raise HTTPException(400,"Media could not be validated")
        paths.append(dest)
    JOBS[job_id]={"status":"queued"}
    background.add_task(run_job,job_id,paths)
    return {"id":job_id,"status":"queued"}

@app.get("/jobs/{job_id}/{lang}.mp4")
def download(job_id:str,lang:str):
    if lang not in ("en","zh") or job_id not in JOBS or JOBS[job_id]["status"]!="review_required":
        raise HTTPException(404)
    file=ROOT/job_id/(lang+".mp4")
    if not file.is_file():raise HTTPException(404)
    return FileResponse(file,media_type="video/mp4",filename="soloops_"+lang+".mp4")
