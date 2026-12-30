import os, io, re, hmac, base64, sqlite3, uuid
from pathlib import Path
from datetime import datetime
import requests
from PIL import Image, ImageOps, ImageDraw, ImageFont
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Depends
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles

BASE=Path(__file__).parent
import assets_data  # writes the supplied logo and jersey assets on first startup
DATA=Path(os.getenv("DATA_DIR",str(BASE/"data")))
POSTERS=DATA/"posters"
for p in (DATA,POSTERS): p.mkdir(parents=True,exist_ok=True)
DB=DATA/"registrations.sqlite3"
API_KEY=os.getenv("GEMINI_API_KEY","").strip()
MODEL=os.getenv("GEMINI_IMAGE_MODEL","gemini-nano-banana-3").strip()
ADMIN_USER=os.getenv("ADMIN_USER","mahakaladmin")
ADMIN_PASSWORD=os.getenv("ADMIN_PASSWORD","").strip()
security=HTTPBasic()
app=FastAPI(title="Mahakal 11 Jersey Poster Registration")
app.mount("/static",StaticFiles(directory=BASE/"static"),name="static")

def db():
 c=sqlite3.connect(DB); c.row_factory=sqlite3.Row
 c.execute('''CREATE TABLE IF NOT EXISTS registrations(id INTEGER PRIMARY KEY AUTOINCREMENT,full_name TEXT NOT NULL,size TEXT NOT NULL,number TEXT NOT NULL,poster_file TEXT NOT NULL,created_at TEXT NOT NULL)'''); c.commit(); return c

def admin_auth(creds:HTTPBasicCredentials=Depends(security)):
 if not ADMIN_PASSWORD: raise HTTPException(503,"Admin password is not configured")
 if not (hmac.compare_digest(creds.username,ADMIN_USER) and hmac.compare_digest(creds.password,ADMIN_PASSWORD)):
  raise HTTPException(401,"Incorrect admin login",headers={"WWW-Authenticate":"Basic"})
 return creds.username

def font(size,bold=False):
 paths=["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf","/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"]
 for p in paths:
  if os.path.exists(p): return ImageFont.truetype(p,size)
 return ImageFont.load_default()

def normalize_photo(raw):
 try:
  im=Image.open(io.BytesIO(raw)).convert("RGB")
  if im.width<300 or im.height<300: raise ValueError()
  im.thumbnail((2800,2800)); b=io.BytesIO(); im.save(b,"PNG"); return b.getvalue()
 except Exception as e: raise HTTPException(400,"Clear JPG, PNG or WEBP photo upload karein.") from e

def call_gemini(person_png):
 if not API_KEY: raise HTTPException(503,"AI service configured nahi hai. Coordinator se contact karein.")
 jersey=Image.open(BASE/"static"/"jersey.webp").convert("RGB"); jb=io.BytesIO(); jersey.save(jb,"PNG")
 prompt='''Create a photorealistic sports portrait of the SAME person in reference image 1. Preserve their recognizable face, identity, hairstyle, skin tone, body proportions and pose. Change only their upper-body clothing so they are wearing the Mahakal 11 cricket polo shown in reference image 2. The jersey reference has FRONT view on the LEFT and BACK view on the RIGHT. Match the navy shoulders and sleeves, white body, cyan accents, collar, geometric pattern and chest emblem as closely as possible. Do not invent a different jersey, change the colours, add sponsors, or redesign the garment. Keep the person's face and hands natural. Premium cricket team portrait with realistic fabric folds and stadium-style lighting. Vertical portrait 4:5 composition, waist-up or three-quarter framing, one person only. No text, captions, numbers, watermarks, extra people or collage. Output image only.'''
 payload={"model":MODEL,"input":[{"type":"text","text":prompt},{"type":"image","mime_type":"image/png","data":base64.b64encode(person_png).decode()},{"type":"image","mime_type":"image/png","data":base64.b64encode(jb.getvalue()).decode()}],"response_format":{"type":"image","mime_type":"image/png","aspect_ratio":"4:5","image_size":"2K"}}
 try:
  r=requests.post("https://generativelanguage.googleapis.com/v1beta/interactions",headers={"x-goog-api-key":API_KEY,"Content-Type":"application/json","Api-Revision":"2026-05-20"},json=payload,timeout=240)
  if r.status_code>=400: raise HTTPException(502,f"Gemini API error {r.status_code}. Check API key, model access and billing.")
  data=r.json(); image=(data.get("output_image") or {}).get("data")
  if not image:
   for step in data.get("steps",[]):
    if step.get("type")=="model_output":
     for item in step.get("content",[]):
      if item.get("type")=="image" and item.get("data"): image=item["data"]; break
  if not image: raise HTTPException(502,"Gemini ne image return nahi ki. Clear photo ke saath dobara try karein.")
  return base64.b64decode(image)
 except requests.Timeout as e: raise HTTPException(504,"AI generation timeout. Please try again.") from e
 except requests.RequestException as e: raise HTTPException(502,"Gemini service se connection nahi ho paya.") from e

def create_poster(ai_bytes,name,size,number):
 W,H=1200,1500; navy=(5,24,52); cyan=(23,190,224); gold=(239,179,42); white=(255,255,255)
 poster=Image.new("RGB",(W,H),navy); d=ImageDraw.Draw(poster)
 logo=Image.open(BASE/"static"/"logo.webp").convert("RGBA"); logo.thumbnail((140,140)); poster.paste(logo,(40,18),logo)
 d.text((205,43),"MAHAKAL 11",font=font(62,True),fill=white); d.text((210,119),"OFFICIAL TEAM JERSEY",font=font(26,True),fill=cyan)
 person=Image.open(io.BytesIO(ai_bytes)).convert("RGB"); person=ImageOps.fit(person,(1120,790),method=Image.Resampling.LANCZOS,centering=(.5,.40)); poster.paste(person,(40,195))
 jersey=Image.open(BASE/"static"/"jersey.webp").convert("RGB"); jersey=ImageOps.contain(jersey,(1100,300),method=Image.Resampling.LANCZOS)
 panel=Image.new("RGB",(1120,320),(248,250,253)); panel.paste(jersey,((1120-jersey.width)//2,(320-jersey.height)//2)); poster.paste(panel,(40,1000))
 d=ImageDraw.Draw(poster); d.rectangle((0,178,W,185),fill=cyan); d.rectangle((0,1343,W,1350),fill=cyan); d.rectangle((0,1350,W,H),fill=(3,15,34))
 name=name.upper(); fs=56
 while fs>28 and d.textbbox((0,0),name,font=font(fs,True))[2]>1080: fs-=2
 d.text((60,1362),name,font=font(fs,True),fill=white); d.text((60,1430),f"SIZE: {size}     FAVOURITE NUMBER: {number}",font=font(29,True),fill=gold)
 out=io.BytesIO(); poster.save(out,"JPEG",quality=94,optimize=True); return out.getvalue()

@app.get("/",response_class=HTMLResponse)
def home(): return (BASE/"index.html").read_text(encoding="utf-8")

@app.post("/api/register")
async def register(full_name:str=Form(...),size:str=Form(...),number:str=Form(...),photo:UploadFile=File(...)):
 name=re.sub(r"\s+"," ",full_name.strip())
 if not name or len(name)>80: raise HTTPException(400,"Full name 1–80 characters hona chahiye.")
 if size not in ["S","M","L","XL","XXL","XXXL"]: raise HTTPException(400,"Valid T-shirt size select karein.")
 if not number.isdigit() or not 0<=int(number)<=999: raise HTTPException(400,"Favourite number 0–999 hona chahiye.")
 raw=await photo.read()
 if len(raw)>8*1024*1024: raise HTTPException(413,"Photo 8 MB se chhoti honi chahiye.")
 person=normalize_photo(raw); ai=call_gemini(person); poster=create_poster(ai,name,size,str(int(number)))
 ref=uuid.uuid4().hex[:10].upper(); filename=ref+".jpg"; (POSTERS/filename).write_bytes(poster)
 con=db(); con.execute("INSERT INTO registrations(full_name,size,number,poster_file,created_at) VALUES(?,?,?,?,?)",(name,size,str(int(number)),filename,datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"))); con.commit(); con.close()
 return {"ok":True,"message":"Registration successfully submit ho gayi. Thank you!","reference":ref}

@app.get("/admin",response_class=HTMLResponse)
def admin(_:str=Depends(admin_auth)):
 con=db(); rows=con.execute("SELECT * FROM registrations ORDER BY id DESC").fetchall(); con.close(); cards=[]
 for row in rows:
  name=row["full_name"].replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")
  cards.append('<article><div><b>'+name+'</b><small>Size: '+row["size"]+' · Number: '+row["number"]+'</small><small>'+row["created_at"]+'</small></div><a href="/admin/download/'+str(row["id"] )+'">Download 4:5 Poster</a></article>')
 listing="".join(cards) or '<p class="empty">No registrations yet.</p>'
 return HTMLResponse('<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>Mahakal 11 Admin</title><style>body{font-family:system-ui;background:#07182f;color:white;margin:0;padding:22px}main{max-width:850px;margin:auto}p,small{color:#b5c8dd}article{background:#102b50;border:1px solid #285079;border-radius:14px;padding:16px;margin:12px 0;display:flex;justify-content:space-between;align-items:center;gap:14px}small{display:block;margin-top:5px}a{background:#f0b52d;color:#15233a;text-decoration:none;padding:11px 14px;border-radius:9px;font-weight:800;white-space:nowrap}.empty{padding:20px;background:#102b50;border-radius:12px}@media(max-width:560px){article{display:block}a{display:inline-block;margin-top:12px}}</style></head><body><main><h1>🔱 Mahakal 11 – Admin</h1><p>Private registration list and poster downloads. Member page par posters show nahi hote.</p><h2>Total registrations: '+str(len(rows))+'</h2>'+listing+'</main></body></html>')

@app.get("/admin/download/{rid}")
def download(rid:int,_:str=Depends(admin_auth)):
 con=db(); row=con.execute("SELECT poster_file FROM registrations WHERE id=?",(rid,)).fetchone(); con.close()
 if not row: raise HTTPException(404,"Registration not found")
 path=POSTERS/row["poster_file"]
 if not path.exists(): raise HTTPException(404,"Poster file missing. Persistent storage check karein.")
 return FileResponse(path,filename="Mahakal11_"+row["poster_file"],media_type="image/jpeg")

@app.get("/api/health")
def health(): return {"status":"ok","ai_configured":bool(API_KEY)}
