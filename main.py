
import os
import io
import re
import hmac
import base64
import sqlite3
import uuid
import html

from pathlib import Path
from datetime import datetime

import requests
from PIL import Image, ImageOps, ImageDraw, ImageFont

from fastapi import (
    FastAPI, UploadFile, File, Form,
    HTTPException, Depends
)
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles


# ==========================================
# 1. APPLICATION CONFIGURATION
# ==========================================

BASE = Path(__file__).parent

import assets_data

DATA = Path(os.getenv("DATA_DIR", str(BASE / "data")))
POSTERS = DATA / "posters"
STATIC = BASE / "static"

for folder in (DATA, POSTERS):
    folder.mkdir(parents=True, exist_ok=True)

DB = DATA / "registrations.sqlite3"

ACCOUNT_ID = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
API_TOKEN = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()

ADMIN_USER = os.getenv("ADMIN_USER", "mahakaladmin").strip()
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "").strip()

MODEL = "@cf/black-forest-labs/flux-2-klein-4b"

API_URL = (
    "https://api.cloudflare.com/client/v4/accounts/"
    + ACCOUNT_ID
    + "/ai/run/"
    + MODEL
)

security = HTTPBasic()

app = FastAPI(
    title="Mahakal 11 Jersey Poster Registration",
    version="2.0"
)

app.mount(
    "/static",
    StaticFiles(directory=str(STATIC)),
    name="static"
)


# ==========================================
# 2. DATABASE
# ==========================================

def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row

    con.execute("""
        CREATE TABLE IF NOT EXISTS registrations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            size TEXT NOT NULL,
            number TEXT NOT NULL,
            poster_file TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)

    con.commit()
    return con


# ==========================================
# 3. ADMIN AUTHENTICATION
# ==========================================

def admin_auth(
    creds: HTTPBasicCredentials = Depends(security)
):
    if not ADMIN_PASSWORD:
        raise HTTPException(
            503,
            "Admin password is not configured."
        )

    if not (
        hmac.compare_digest(creds.username, ADMIN_USER)
        and hmac.compare_digest(
            creds.password, ADMIN_PASSWORD
        )
    ):
        raise HTTPException(
            401,
            "Incorrect admin login",
            headers={"WWW-Authenticate": "Basic"}
        )

    return creds.username


# ==========================================
# 4. FONT SYSTEM
# ==========================================

def font(size, bold=False):

    paths = [
        "/usr/share/fonts/truetype/dejavu/"
        + (
            "DejaVuSans-Bold.ttf"
            if bold else "DejaVuSans.ttf"
        ),

        "/usr/share/fonts/truetype/liberation2/"
        + (
            "LiberationSans-Bold.ttf"
            if bold else "LiberationSans-Regular.ttf"
        )
    ]

    for path in paths:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)

    return ImageFont.load_default()


# ==========================================
# 5. PHOTO VALIDATION
# ==========================================

def normalize_photo(raw):

    try:
        im = Image.open(
            io.BytesIO(raw)
        ).convert("RGB")

        if im.width < 300 or im.height < 300:
            raise ValueError("Photo resolution too small")

        im.thumbnail((2800, 2800))

        output = io.BytesIO()

        im.save(output, format="PNG")

        return output.getvalue()

    except Exception as e:

        raise HTTPException(
            400,
            "Clear JPG, PNG or WEBP photo upload karein."
        ) from e


# ==========================================
# 6. CLOUDFLARE AI IMAGE GENERATION
# ==========================================

def call_cloudflare(person_png):

    if not ACCOUNT_ID or not API_TOKEN:
        raise HTTPException(
            503,
            "Cloudflare AI credentials configured nahi hain."
        )

    try:

        person_image = Image.open(
            io.BytesIO(person_png)
        ).convert("RGB")

        jersey_image = Image.open(
            STATIC / "jersey.webp"
        ).convert("RGB")

        # Both reference images must be below 512x512

        def prepare_image(im):

            im.thumbnail((480, 480))

            output = io.BytesIO()

            im.save(output, format="PNG")

            return output.getvalue()

        person_bytes = prepare_image(person_image)
        jersey_bytes = prepare_image(jersey_image)

        prompt = """
Create a photorealistic professional cricket team portrait.

REFERENCE IMAGE 0:
This is the EXACT Mahakal 11 cricket jersey.

REFERENCE IMAGE 1:
This is the REAL PERSON who must wear that jersey.

IMPORTANT INSTRUCTIONS:

Preserve the person's recognizable face, identity,
skin tone, hairstyle, facial features and body proportions.

Do not replace the person with another individual.

Change ONLY the upper-body clothing.

Reproduce the exact Mahakal 11 jersey from reference image 0.

Match:
- Navy blue shoulders and sleeves.
- White jersey body.
- Cyan blue accents.
- Exact collar style.
- Geometric jersey pattern.
- Original chest emblem and logo placement.

Do not invent a new jersey.
Do not redesign the jersey.
Do not change its colours.
Do not add sponsors or extra logos.

Keep the person's face and hands natural.

Professional cricket team photography.
Premium stadium-style lighting.
Realistic fabric texture and folds.

One person only.
Vertical 4:5 portrait composition.
Waist-up or three-quarter framing.

No text, captions, watermark or collage.

The final result must look like a real photograph
of the same person wearing the Mahakal 11 jersey.
"""

        url = (
            "https://api.cloudflare.com/client/v4/accounts/"
            + ACCOUNT_ID
            + "/ai/run/"
            + MODEL
        )

        headers = {
            "Authorization": "Bearer " + API_TOKEN
        }

        files = {

            "input_image_0": (
                "jersey.png",
                jersey_bytes,
                "image/png"
            ),

            "input_image_1": (
                "person.png",
                person_bytes,
                "image/png"
            )
        }

        data = {
            "prompt": prompt,
            "width": "1024",
            "height": "1280"
        }

        response = requests.post(
            url,
            headers=headers,
            files=files,
            data=data,
            timeout=180
        )

        if not response.ok:

            raise HTTPException(
                502,
                "Cloudflare AI Error: "
                + response.text[:400]
            )

        result = response.json()

        image_data = (
            result.get("result", {}).get("image")
        )

        if not image_data:

            raise HTTPException(
                502,
                "Cloudflare ne image return nahi ki."
            )

        return base64.b64decode(image_data)

    except HTTPException:
        raise

    except requests.RequestException as e:

        raise HTTPException(
            502,
            "Cloudflare connection failed: " + str(e)[:250]
        ) from e

    except Exception as e:

        raise HTTPException(
            502,
            "AI image generation failed: " + str(e)[:300]
        ) from e


# ==========================================
# 7. PROFESSIONAL POSTER GENERATION
# ==========================================

def create_poster(ai_bytes, name, size, number):

    W, H = 1200, 1500

    navy = (5, 24, 52)
    cyan = (23, 190, 224)
    gold = (239, 179, 42)
    white = (255, 255, 255)

    poster = Image.new(
        "RGB",
        (W, H),
        navy
    )

    d = ImageDraw.Draw(poster)

    # TEAM LOGO

    logo = Image.open(
        STATIC / "logo.webp"
    ).convert("RGBA")

    logo.thumbnail((140, 140))

    poster.paste(
        logo,
        (40, 18),
        logo
    )

    # HEADER

    d.text(
        (205, 43),
        "MAHAKAL 11",
        font=font(62, True),
        fill=white
    )

    d.text(
        (210, 119),
        "OFFICIAL TEAM JERSEY",
        font=font(26, True),
        fill=cyan
    )

    # AI GENERATED PLAYER IMAGE

    person = Image.open(
        io.BytesIO(ai_bytes)
    ).convert("RGB")

    person = ImageOps.fit(
        person,
        (1120, 790),
        method=Image.Resampling.LANCZOS,
        centering=(0.5, 0.40)
    )

    poster.paste(
        person,
        (40, 195)
    )

    # ORIGINAL JERSEY REFERENCE PANEL

    jersey = Image.open(
        STATIC / "jersey.webp"
    ).convert("RGB")

    jersey = ImageOps.contain(
        jersey,
        (1100, 300),
        method=Image.Resampling.LANCZOS
    )

    panel = Image.new(
        "RGB",
        (1120, 320),
        (248, 250, 253)
    )

    panel.paste(
        jersey,
        (
            (1120 - jersey.width) // 2,
            (320 - jersey.height) // 2
        )
    )

    poster.paste(
        panel,
        (40, 1000)
    )

    d = ImageDraw.Draw(poster)

    # DESIGN LINES

    d.rectangle(
        (0, 178, W, 185),
        fill=cyan
    )

    d.rectangle(
        (0, 1343, W, 1350),
        fill=cyan
    )

    d.rectangle(
        (0, 1350, W, H),
        fill=(3, 15, 34)
    )

    # PLAYER NAME

    name = name.upper()

    fs = 56

    while fs > 28:

        bbox = d.textbbox(
            (0, 0),
            name,
            font=font(fs, True)
        )

        if bbox[2] <= 1080:
            break

        fs -= 2

    d.text(
        (60, 1362),
        name,
        font=font(fs, True),
        fill=white
    )

    # PLAYER DETAILS

    d.text(
        (60, 1430),
        f"SIZE: {size}     FAVOURITE NUMBER: {number}",
        font=font(29, True),
        fill=gold
    )

    output = io.BytesIO()

    poster.save(
        output,
        "JPEG",
        quality=94,
        optimize=True
    )

    return output.getvalue()


# ==========================================
# 8. HOME PAGE
# ==========================================

@app.get("/", response_class=HTMLResponse)
def home():

    return (
        BASE / "index.html"
    ).read_text(encoding="utf-8")


# ==========================================
# 9. PLAYER REGISTRATION
# ==========================================

@app.post("/api/register")
async def register(

    full_name: str = Form(...),
    size: str = Form(...),
    number: str = Form(...),
    photo: UploadFile = File(...)

):

    name = re.sub(
        r"\s+",
        " ",
        full_name.strip()
    )

    if not name or len(name) > 80:

        raise HTTPException(
            400,
            "Full name 1-80 characters hona chahiye."
        )

    if size not in [
        "S", "M", "L", "XL", "XXL", "XXXL"
    ]:

        raise HTTPException(
            400,
            "Valid T-shirt size select karein."
        )

    if (
        not number.isdigit()
        or not 0 <= int(number) <= 999
    ):

        raise HTTPException(
            400,
            "Favourite number 0-999 hona chahiye."
        )

    if photo.content_type not in [
        "image/jpeg",
        "image/png",
        "image/webp"
    ]:

        raise HTTPException(
            400,
            "Only JPG, PNG or WEBP photos allowed."
        )

    raw = await photo.read()

    if len(raw) > 8 * 1024 * 1024:

        raise HTTPException(
            413,
            "Photo 8 MB se chhoti honi chahiye."
        )

    person = normalize_photo(raw)

    ai = call_cloudflare(person)

    poster = create_poster(
        ai,
        name,
        size,
        str(int(number))
    )

    ref = uuid.uuid4().hex[:10].upper()

    filename = ref + ".jpg"

    (POSTERS / filename).write_bytes(poster)

    con = db()

    try:

        # Maximum 15 registrations

        total = con.execute(
            "SELECT COUNT(*) FROM registrations"
        ).fetchone()[0]

        if total >= 15:

            (POSTERS / filename).unlink(
                missing_ok=True
            )

            raise HTTPException(
                409,
                "All 15 registration slots are full."
            )

        con.execute(
            """
            INSERT INTO registrations
            (full_name, size, number, poster_file, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                name,
                size,
                str(int(number)),
                filename,
                datetime.utcnow().strftime(
                    "%Y-%m-%d %H:%M UTC"
                )
            )
        )

        con.commit()

    finally:
        con.close()

    return {
        "ok": True,
        "message": "Registration successfully submit ho gayi. Thank you!",
        "reference": ref
    }


# ==========================================
# 10. ADMIN DASHBOARD
# ==========================================

@app.get("/admin", response_class=HTMLResponse)
def admin(_: str = Depends(admin_auth)):

    con = db()

    rows = con.execute(
        "SELECT * FROM registrations ORDER BY id DESC"
    ).fetchall()

    con.close()

    cards = []

    for row in rows:

        name = html.escape(row["full_name"])

        size = html.escape(row["size"])
        number = html.escape(row["number"])
        created = html.escape(row["created_at"])

        cards.append(
            '<article>'
            '<div>'
            '<b>' + name + '</b>'
            '<small>Size: ' + size
            + ' · Number: ' + number + '</small>'
            '<small>' + created + '</small>'
            '</div>'
            '<a href="/admin/download/'
            + str(row["id"])
            + '">Download 4:5 Poster</a>'
            '</article>'
        )

    listing = "".join(cards) or (
        '<p class="empty">No registrations yet.</p>'
    )

    return HTMLResponse(
        '<!doctype html>'
        '<html>'
        '<head>'
        '<meta name="viewport" '
        'content="width=device-width,initial-scale=1">'
        '<title>Mahakal 11 Admin</title>'
        '<style>'
        'body{font-family:system-ui;background:#07182f;'
        'color:white;margin:0;padding:22px}'
        'main{max-width:850px;margin:auto}'
        'p,small{color:#b5c8dd}'
        'article{background:#102b50;border:1px solid #285079;'
        'border-radius:14px;padding:16px;margin:12px 0;'
        'display:flex;justify-content:space-between;'
        'align-items:center;gap:14px}'
        'small{display:block;margin-top:5px}'
        'a{background:#f0b52d;color:#15233a;'
        'text-decoration:none;padding:11px 14px;'
        'border-radius:9px;font-weight:800;white-space:nowrap}'
        '.empty{padding:20px;background:#102b50;'
        'border-radius:12px}'
        '@media(max-width:560px){'
        'article{display:block}'
        'a{display:inline-block;margin-top:12px}'
        '}'
        '</style>'
        '</head>'
        '<body>'
        '<main>'
        '<h1>🔱 Mahakal 11 – Admin</h1>'
        '<p>Private registration list and poster downloads. '
        'Member page par posters show nahi hote.</p>'
        '<h2>Total registrations: '
        + str(len(rows))
        + ' / 15</h2>'
        + listing
        + '</main>'
        '</body>'
        '</html>'
    )


# ==========================================
# 11. ADMIN POSTER DOWNLOAD
# ==========================================

@app.get("/admin/download/{rid}")
def download(
    rid: int,
    _: str = Depends(admin_auth)
):

    con = db()

    row = con.execute(
        "SELECT poster_file FROM registrations WHERE id=?",
        (rid,)
    ).fetchone()

    con.close()

    if not row:

        raise HTTPException(
            404,
            "Registration not found"
        )

    path = POSTERS / row["poster_file"]

    if not path.exists():

        raise HTTPException(
            404,
            "Poster file missing. Persistent storage check karein."
        )

    return FileResponse(
        path,
        filename="Mahakal11_" + row["poster_file"],
        media_type="image/jpeg"
    )


# ==========================================
# 12. HEALTH CHECK
# ==========================================

@app.get("/api/health")
def health():

    return {
        "status": "ok",
        "ai_provider": "Cloudflare Workers AI",
        "ai_configured": bool(
            ACCOUNT_ID and API_TOKEN
        ),
        "model": MODEL
    }
