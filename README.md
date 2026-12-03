# MediScan AI — Public Website Deployment

A single-service FastAPI website with a responsive healthcare dashboard, user accounts, multimodal PDF/image analysis using the OpenAI Responses API, saved analysis history, report chat, and browser-printable summary.

## Run locally
1. Install Python 3.10+.
2. In this folder:
   ```bash
   python -m venv .venv
   # Windows: .venv\Scripts\activate
   # macOS/Linux: source .venv/bin/activate
   pip install -r requirements.txt
   ```
3. Set environment variables:
   - `OPENAI_API_KEY` = your API key
   - `OPENAI_MODEL` = a vision-capable model enabled for your API project (default `gpt-6.2-astra`)
   - `SECRET_KEY` = long random secret
   - `DATABASE_URL` = `sqlite:///./mediscan.db` for local use
4. Start:
   ```bash
   uvicorn app:app --reload
   ```
5. Visit http://127.0.0.1:8000

## Deploy publicly on Render
1. Create a GitHub repository and upload all files from this folder.
2. Create/login to Render and choose **New → Blueprint**.
3. Connect your GitHub repository; Render detects `render.yaml`.
4. Review the services. The blueprint provisions a web service and PostgreSQL database.
5. In the web service Environment settings, set `OPENAI_API_KEY` to your own key. Confirm `OPENAI_MODEL` is available to your API account; change it if necessary.
6. Apply/deploy. Wait for the build to finish.
7. Open the Render-provided `https://...onrender.com` URL. Check `/api/health`.
8. Register an account and upload a synthetic/sample PDF or image report to test.

Never put the API key in frontend JavaScript, HTML, GitHub, or screenshots. It belongs only in the Render backend environment.

## API
- `GET /api/health`
- `POST /api/auth/register`
- `POST /api/auth/login`
- `GET /api/auth/me`
- `POST /api/analyze`
- `GET /api/reports`
- `GET /api/reports/{id}`
- `DELETE /api/reports/{id}`
- `POST /api/reports/{id}/chat`

## Deployment notes
- Render free web services may sleep when idle and cold-start slowly. Free database availability/retention and plan terms can change; check the current Render dashboard before relying on it for persistent records.
- For production, use a paid managed database, backups, TLS, rate limiting, monitoring, secret rotation, database encryption at rest, audit logs, and a privacy/consent process.
- This educational prototype is not a medical device or clinical decision support system. It does not diagnose or prescribe. AI can misread values. Verify everything with a qualified healthcare professional.
- Do not upload real patient data for a public demo. Use synthetic data unless you have informed consent and have completed legal, privacy, security, and provider data-processing reviews.
- Model access, API billing and rate limits depend on your OpenAI API account.
