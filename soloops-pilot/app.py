import base64, hmac, os, subprocess, threading, uuid, shutil, time
from pathlib import Path
from fastapi import FastAPI, Request, UploadFile, File, Form, BackgroundTasks, HTTPException
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse
from renderer import render

USER = os.environ.get("SOLOOPS_PILOT_USER", "pilot-admin")
PASSWORD = os.environ.get("SOLOOPS_PILOT_PASSWORD", "")
if len(PASSWORD) < 16:
    raise RuntimeError("SOLOOPS_PILOT_PASSWORD must be at least 16 characters")
ROOT = Path("/tmp/soloops-pilot")
ROOT.mkdir(exist_ok=True)
JOBS = {}
LOCK = threading.Lock()
MAX_FILES = 8
MAX_BYTES = 150 * 1024 * 1024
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

PAGE = "<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"/>\n<title>SoloOps Studio · Jing Drives</title>\n<style>\n@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Manrope:wght@400;600;700;800&display=swap');\n:root{--bg:#0b1018;--panel:#151d29;--panel2:#1d2937;--border:#2b3949;--muted:#98a8b8;--text:#edf2f7;--gold:#e9be7e;--green:#6cd3b2;--danger:#e88b86;color-scheme:dark}\n*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px 'DM Sans',system-ui,sans-serif}\n.wrapper{display:grid;grid-template-columns:235px minmax(0,1fr);min-height:100vh}\naside{background:#111a26;border-right:1px solid var(--border);padding:30px 23px;display:flex;flex-direction:column;gap:25px}\n.brand{display:flex;align-items:center;gap:13px;font-family:Manrope;font-weight:800;font-size:18px;letter-spacing:.2px}.logo{display:grid;place-items:center;border:1px solid #f1c88b;border-radius:12px;width:39px;height:39px;color:#f1c88b;font-weight:800}\n.sidehead{color:var(--muted);font-size:10px;text-transform:uppercase;letter-spacing:2px;margin:18px 0 3px}\n.nav{padding:13px 14px;border-radius:10px;color:#ced7e1}.nav.active{background:#283747;color:var(--gold);font-weight:700}.sidebarfooter{margin-top:auto;font-size:12px;color:var(--muted);line-height:1.7}\nmain{padding:35px clamp(18px,4vw,65px);max-width:1450px;width:100%;margin:auto}\n.crumb{font-size:12px;color:var(--muted);margin-bottom:24px}.crumb span{color:var(--gold)}\n.header{display:flex;justify-content:space-between;align-items:center;gap:20px;margin-bottom:28px}.header h1{font:800 clamp(24px,3vw,38px) Manrope,sans-serif;letter-spacing:-1.3px;margin:0 0 9px}.header p{color:var(--muted);margin:0;max-width:700px;line-height:1.6}\n.pill{font-size:11px;font-weight:700;background:#1b3836;color:#9de1c5;padding:8px 12px;border-radius:100px;white-space:nowrap}\n.layout{display:grid;grid-template-columns:minmax(0,1.2fr) minmax(270px,.8fr);gap:24px}\n.panel{background:var(--panel);border:1px solid var(--border);border-radius:16px;padding:25px;margin-bottom:20px}\n.panel h2{font:700 19px Manrope,sans-serif;margin:0 0 7px}.panel .sub{color:var(--muted);font-size:13px;margin:0 0 19px;line-height:1.6}\nlabel{font-size:12px;font-weight:700;color:#c4cfdb;display:block;margin:17px 0 9px}\ninput[type=text],textarea,select{width:100%;border:1px solid #405267;background:#0c1520;padding:12px 13px;border-radius:9px;font:14px 'DM Sans',sans-serif;color:var(--text);outline:none}\ninput:focus,textarea:focus,select:focus{border-color:var(--gold)}textarea{min-height:74px;resize:vertical}\n.columns{display:grid;grid-template-columns:1fr 1fr;gap:13px}\n.drop{border:1.5px dashed #657487;border-radius:13px;background:#101b29;min-height:140px;display:grid;place-items:center;text-align:center;cursor:pointer;padding:21px;transition:.2s}\n.drop:hover,.drop.over{border-color:var(--gold);background:#1b2836}.drop input{display:none}.drop strong{font-size:14px}.drop small{display:block;color:var(--muted);margin-top:8px;font-size:12px}\n.uploadIcon{font-size:30px;color:var(--gold);line-height:1.5}\n.chips{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}.chip{border:1px solid #435467;padding:7px 11px;border-radius:9px;font-size:11px;color:#d8e1eb}\n.choice{display:flex;gap:9px;flex-wrap:wrap}.choice label{cursor:pointer;flex:1;margin:0}.choice input{position:absolute;opacity:0}.choice span{display:block;text-align:center;border:1px solid #405267;border-radius:9px;padding:12px 9px;color:#bbc9d8;font-size:13px}.choice input:checked+span{border-color:var(--gold);background:#392f28;color:#f5c987;font-weight:700}\n.primary{display:block;width:100%;background:var(--gold);color:#191c23;border:0;border-radius:10px;font:800 14px Manrope;padding:15px 20px;cursor:pointer;margin-top:23px}.primary:disabled{opacity:.55;cursor:wait}\n.secondary{background:#283747;border:1px solid #4c5f74;color:#dfebf5;border-radius:9px;padding:10px 13px;cursor:pointer}\n.note{background:#1d2933;border-left:3px solid var(--gold);padding:14px;border-radius:6px;font-size:12px;line-height:1.7;color:#b9c9d5}\n.preview{aspect-ratio:9/16;max-height:370px;width:auto;max-width:100%;margin:18px auto;border-radius:15px;overflow:hidden;background:linear-gradient(160deg,#344051,#111a28 70%);display:flex;align-items:center;justify-content:center;text-align:center;position:relative;border:1px solid #45546a}\n.preview .inside{padding:30px}.preview .brandtxt{font:800 13px Manrope;letter-spacing:3px;color:var(--gold);margin-bottom:48px}.preview .headline{font:800 24px Manrope;line-height:1.3}.preview .cta{font-size:11px;color:var(--muted);margin-top:12px;letter-spacing:1px}\n.preview .lower{position:absolute;bottom:15px;left:0;width:100%;font-size:10px;color:#7f90a5;letter-spacing:1px}\n.job{padding:14px 0;border-top:1px solid var(--border);font-size:13px}.jobhead{display:flex;justify-content:space-between;align-items:center;gap:8px}.status{font-size:11px;color:var(--muted)}.downloads{display:flex;gap:8px;margin-top:10px;flex-wrap:wrap}.downloads a{background:#2c3c4d;color:#f8d39a;text-decoration:none;padding:8px 11px;border-radius:7px;font-size:12px}\n.video{width:100%;max-height:400px;background:#060b10;border-radius:8px;margin-top:12px}\n#feedback{font-size:13px;line-height:1.5;margin-top:12px;color:#b2e1c8}\n@media(max-width:1050px){.wrapper{grid-template-columns:1fr}aside{flex-direction:row;align-items:center;flex-wrap:wrap;padding:15px 22px}.sidehead,.nav,.sidebarfooter{display:none}main{padding:26px 18px}.layout{grid-template-columns:1fr}.preview{max-height:350px}}@media(max-width:560px){.columns{grid-template-columns:1fr}.header{align-items:flex-start;flex-direction:column}.panel{padding:17px}.choice span{font-size:12px}}\n</style></head>\n<body><div class=\"wrapper\"><aside><div class=\"brand\"><div class=\"logo\">S</div><div>SOLOOPS<span style=\"color:var(--gold)\">.</span></div></div><div class=\"sidehead\">WORKSPACE</div><div class=\"nav active\">▣　Video Studio</div><div class=\"nav\">▤　Content Library · Soon</div><div class=\"nav\">◎　CRM · Soon</div><div class=\"sidebarfooter\">PILOT 001 · JING DRIVES<br>Single-operator prototype<br>Not a production SaaS</div></aside>\n<main><div class=\"crumb\">Workspace / Jing Drives / <span>Video Studio</span></div>\n<header class=\"header\"><div><h1>Make every vehicle stand out.</h1><p>Create polished vertical video drafts with your footage, bilingual messaging and cinematic pacing. Review every edit before you publish.</p></div><div class=\"pill\">● PILOT STUDIO</div></header>\n<div class=\"layout\"><section>\n<div class=\"panel\"><h2>01 / Your footage</h2><p class=\"sub\">Add up to 8 authorized photos or video clips. Select them in the order you want viewers to see. Maximum 150 MB total.</p>\n<form id=\"form\" method=\"post\" enctype=\"multipart/form-data\"><label for=\"files\" class=\"drop\" id=\"drop\"><span><div class=\"uploadIcon\">⇧</div><strong>Choose photos and video</strong><small>JPG, PNG, MP4 or MOV · Drag and drop supported</small></span></label><input id=\"files\" name=\"files\" type=\"file\" accept=\".jpg,.jpeg,.png,.mp4,.mov\" multiple required style=\"display:none\"><div class=\"chips\" id=\"selection\"></div>\n<h2 style=\"margin-top:29px\">02 / Creative direction</h2><p class=\"sub\">Give each video a distinct rhythm and look. These presets control layout and pacing, not AI scene selection.</p>\n<label>Editing style</label><div class=\"choice\"><label><input type=\"radio\" name=\"style\" value=\"luxury\" checked><span>✧ Elegant</span></label><label><input type=\"radio\" name=\"style\" value=\"dynamic\"><span>ϟ Dynamic</span></label><label><input type=\"radio\" name=\"style\" value=\"clean\"><span>□ Minimal</span></label></div>\n<div class=\"columns\"><div><label>Vehicle label</label><input type=\"text\" name=\"vehicle\" value=\"2016 Audi A8\" maxlength=\"65\" required></div><div><label>Aspect ratio</label><select disabled><option>9:16 · Reels / 小紅書</option></select></div></div>\n<div class=\"columns\"><div><label>English headline</label><input type=\"text\" name=\"headline_en\" value=\"A refined driving experience\" maxlength=\"65\"></div><div><label>中文主標題</label><input type=\"text\" name=\"headline_zh\" value=\"探索駕馭質感\" maxlength=\"65\"></div></div>\n<div class=\"columns\"><div><label>English call to action</label><input type=\"text\" name=\"cta_en\" value=\"Message Jing to arrange a viewing\" maxlength=\"90\"></div><div><label>中文行動呼籲</label><input type=\"text\" name=\"cta_zh\" value=\"私訊 Jing 預約看車\" maxlength=\"90\"></div></div>\n<label>Optional licensed soundtrack</label><input type=\"file\" id=\"music\" name=\"music\" accept=\".mp3,.m4a,.wav,.aac\"><p class=\"sub\" style=\"margin-top:9px\">Only upload audio you own or have permission to use. Without music the export is silent.</p>\n<button class=\"primary\" id=\"generate\" type=\"submit\">✦ Generate English + 中文 drafts</button><p id=\"feedback\" aria-live=\"polite\"></p></form></div>\n<div class=\"note\">All output is a draft, never automatically published. Verify inventory, price, condition and required dealership disclosures. Uploads and exports are temporary on this free-tier service. Do not upload personal customer data.</div>\n</section>\n<section><div class=\"panel\"><h2>Live creative preview</h2><p class=\"sub\">This is a layout mockup. Final MP4 preview appears below after export.</p><div class=\"preview\"><div class=\"inside\"><div class=\"brandtxt\">JING / DRIVES</div><div id=\"previewHeadline\" class=\"headline\">A refined driving experience</div><div id=\"previewCta\" class=\"cta\">Message Jing to arrange a viewing</div></div><div class=\"lower\">VANCOUVER · VEHICLE SPOTLIGHT</div></div><p class=\"sub\">Elegant preset · 720 × 1280 · 24 FPS · 2 language versions</p></div>\n<div class=\"panel\"><h2>Recent exports</h2><p class=\"sub\">Each generated draft requires your review.</p><div id=\"jobs\">Loading…</div><button class=\"secondary\" type=\"button\" onclick=\"refresh()\">↻ Refresh exports</button></div></section></div>\n</main></div><script>\nconst form=document.getElementById('form'),feedback=document.getElementById('feedback'),selection=document.getElementById('selection'),drop=document.getElementById('drop');\nfunction fileView(){const files=[...document.getElementById('files').files];selection.replaceChildren();for(const f of files){let c=document.createElement('span');c.className='chip';c.textContent=f.name+' · '+(f.size/1048576).toFixed(1)+' MB';selection.append(c)}}\ndocument.getElementById('files').onchange=fileView;drop.ondragover=e=>{e.preventDefault();drop.classList.add('over')};drop.ondragleave=()=>drop.classList.remove('over');drop.ondrop=e=>{e.preventDefault();drop.classList.remove('over');document.getElementById('files').files=e.dataTransfer.files;fileView()};\nform.headline_en.oninput=e=>document.getElementById('previewHeadline').textContent=e.target.value||'Vehicle spotlight';\nform.cta_en.oninput=e=>document.getElementById('previewCta').textContent=e.target.value||'Arrange a viewing';\nfunction el(tag,cls,txt){let n=document.createElement(tag);if(cls)n.className=cls;if(txt)n.textContent=txt;return n}\nasync function refresh(){try{let r=await fetch('/jobs',{cache:'no-store'});if(!r.ok)throw Error('Could not load exports');let jobs=await r.json();let root=document.getElementById('jobs');root.replaceChildren();if(!jobs.length)root.append(el('p','sub','No exports yet. Start with a few vehicle shots.'));for(let j of jobs){let row=el('div','job');let top=el('div','jobhead');top.append(el('strong','',j.vehicle||('Video #'+j.id.slice(0,6))));top.append(el('span','status',j.status.replaceAll('_',' ')));row.append(top);if(j.status==='review_required'){let links=el('div','downloads');for(let lang of ['en','zh']){let a=el('a','',lang==='en'?'↓ English MP4':'↓ 中文 MP4');a.href='/jobs/'+j.id+'/'+lang+'.mp4';a.setAttribute('download','');links.append(a)}row.append(links);let v=el('video','video');v.controls=true;v.preload='none';v.src='/jobs/'+j.id+'/en.mp4';row.append(v)}else if(j.error){row.append(el('p','sub',j.error))}root.append(row)}}catch(e){feedback.textContent=e.message}}\nform.onsubmit=async e=>{e.preventDefault();let btn=document.getElementById('generate');btn.disabled=true;feedback.textContent='Uploading footage. The render may take a few minutes on the free cloud instance…';try{const data=new FormData(form);let r=await fetch('/jobs',{method:'POST',headers:{'X-SoloOps-Request':'1'},body:data});let result=await r.json();if(!r.ok)throw Error(result.detail||result.error||'Upload failed');feedback.textContent='Project queued. You can leave this tab open and watch Recent exports.';refresh()}catch(e){feedback.textContent='Error: '+e.message}finally{btn.disabled=false}};\nrefresh();setInterval(refresh,8000);\n</script></body></html>"

@app.get("/", response_class=HTMLResponse)
def home():
    return PAGE

@app.get("/jobs")
def list_jobs():
    return [{"id":i, "status":v["status"], "vehicle":v.get("vehicle",""), "error":v.get("error","")} for i,v in list(JOBS.items())[-12:][::-1]]

def run_job(job_id, sources, options, music):
    with LOCK:
        record = JOBS[job_id]
        record["status"] = "rendering"
        try:
            render(sources, ROOT / job_id, options, music)
            record["status"] = "review_required"
        except Exception as exc:
            record["status"] = "failed"
            record["error"] = str(exc)[:350]

@app.post("/jobs")
async def submit(
    background: BackgroundTasks,
    files: list[UploadFile] = File(...),
    vehicle: str = Form("Vehicle spotlight"),
    style: str = Form("luxury"),
    headline_en: str = Form(""),
    headline_zh: str = Form(""),
    cta_en: str = Form(""),
    cta_zh: str = Form(""),
    music: UploadFile | None = File(None)
):
    if not files or len(files) > MAX_FILES:
        raise HTTPException(400, "Select 1 to 8 files")
    if style not in ("luxury", "clean", "dynamic"):
        raise HTTPException(400, "Invalid edit style")
    opts = dict(vehicle=vehicle[:65], style=style,
                headline_en=headline_en[:65], headline_zh=headline_zh[:65],
                cta_en=cta_en[:90], cta_zh=cta_zh[:90])
    job_id = uuid.uuid4().hex
    folder = ROOT / job_id
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    total = 0
    try:
        uploads = [(f, False) for f in files] + ([(music, True)] if music and music.filename else [])
        music_path = None
        for item, is_music in uploads:
            suffix = Path(item.filename or "").suffix.lower()
            allowed = (".mp3", ".m4a", ".wav", ".aac") if is_music else (".jpg", ".jpeg", ".png", ".mp4", ".mov")
            if suffix not in allowed:
                raise HTTPException(400, "Unsupported file extension")
            path = folder / (("music" if is_music else str(len(paths))) + suffix)
            with path.open("wb") as handle:
                while True:
                    chunk = await item.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_BYTES:
                        raise HTTPException(413, "Uploads exceed 150 MB combined")
                    handle.write(chunk)
            probe = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type",
                 "-of", "default=noprint_wrappers=1", str(path)],
                capture_output=True, text=True, timeout=12
            )
            required_type = "audio" if is_music else ("video" if suffix in (".mp4", ".mov") else "video")
            if probe.returncode or required_type not in probe.stdout:
                raise HTTPException(400, "File is not valid media")
            if is_music:
                music_path = path
            else:
                paths.append(path)
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    JOBS[job_id] = {"status": "queued", "vehicle": vehicle[:65]}
    background.add_task(run_job, job_id, paths, opts, music_path)
    return {"id": job_id, "status": "queued"}

@app.get("/jobs/{job_id}/{lang}.mp4")
def download(job_id:str,lang:str):
    if lang not in ("en","zh") or job_id not in JOBS or JOBS[job_id]["status"]!="review_required":
        raise HTTPException(404)
    file=ROOT/job_id/(lang+".mp4")
    if not file.is_file():raise HTTPException(404)
    return FileResponse(file,media_type="video/mp4",filename="soloops_"+lang+".mp4")
