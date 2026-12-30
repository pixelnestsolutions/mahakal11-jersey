
def call_gemini(person_png):
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    api_token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()

    if not account_id or not api_token:
        raise HTTPException(
            503, "Cloudflare AI credentials configured nahi hain."
        )

    try:
        person_image = Image.open(
            io.BytesIO(person_png)
        ).convert("RGB")

        jersey_image = Image.open(
            BASE / "static" / "jersey.webp"
        ).convert("RGB")

        # Cloudflare reference images must be smaller than 512x512
        def prepare_image(im):
            im.thumbnail((480, 480))
            output = io.BytesIO()
            im.save(output, format="PNG")
            return output.getvalue()

        person_bytes = prepare_image(person_image)
        jersey_bytes = prepare_image(jersey_image)

        prompt = """
Create a photorealistic cricket team portrait.

IMAGE 0 IS THE EXACT MAHAKAL 11 JERSEY REFERENCE.
IMAGE 1 IS THE PERSON WHO MUST WEAR THAT JERSEY.

Preserve the person's recognizable face, identity,
skin tone, hairstyle and natural appearance.

Change only the upper-body clothing.

Reproduce the jersey from IMAGE 0 as accurately
as possible, including its navy shoulders, white
body, cyan accents, collar, geometric pattern
and chest emblem.

Do not invent a different jersey.
Do not change the jersey design or colours.
Do not add extra logos or sponsors.

Professional cricket team photography.
Natural body proportions, realistic fabric folds.
One person only. Vertical 4:5 composition.
No text, watermark or collage.
"""

        url = (
            "https://api.cloudflare.com/client/v4/accounts/"
            + account_id
            + "/ai/run/@cf/black-forest-labs/flux-2-klein-4b"
        )

        headers = {
            "Authorization": "Bearer " + api_token
        }

        files = {
            "input_image_0": (
                "jersey.png", jersey_bytes, "image/png"
            ),
            "input_image_1": (
                "person.png", person_bytes, "image/png"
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
                "Cloudflare AI error: "
                + response.text[:350]
            )

        result = response.json()
        image_data = result.get("result", {}).get("image")

        if not image_data:
            raise HTTPException(
                502, "AI ne image return nahi ki."
            )

        return base64.b64decode(image_data)

    except HTTPException:
        raise

    except Exception as e:
        raise HTTPException(
            502,
            "Cloudflare image generation failed: "
            + str(e)[:300]
        ) from e
