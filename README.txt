MAHAKAL 11 JERSEY REGISTRATION

Features
- Member form: full name, jersey size, favourite number, photo upload.
- Gemini image edit generates a private AI jersey portrait.
- Poster composition uses exact jersey front/back mockup and computer-rendered member details in a 4:5 JPEG.
- Members only receive a submission confirmation. Posters are not displayed publicly.
- Coordinator-only /admin dashboard uses HTTP Basic authentication and downloads posters.

Render settings
Build: pip install -r requirements.txt
Start: uvicorn main:app --host 0.0.0.0 --port $PORT
Environment variables: GEMINI_API_KEY, ADMIN_PASSWORD (strong password), ADMIN_USER (optional), GEMINI_IMAGE_MODEL (optional; default gemini-nano-banana-3).

IMPORTANT STORAGE NOTE
Render Free web services have ephemeral filesystem storage. For reliable retention of registrations and poster downloads, configure durable storage (a persistent disk or external database/object storage) before collecting real member registrations. The app uses local storage by default. Render Free has an ephemeral filesystem: uploaded/generated posters and the SQLite registration list can be lost when the service spins down, restarts, or redeploys. Do not collect real registrations until a durable database and image storage (for example Supabase) are configured, or use a paid Render service with a persistent disk.

AI NOTE
Gemini image generation is billed/limited separately from consumer Gemini subscriptions. API key must be kept in Render Environment Variables only; never place it in source code or GitHub.
