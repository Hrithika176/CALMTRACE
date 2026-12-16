# CALMTRACE — full-featured hackathon prototype

## Features
- Dashboard with care overview and recent activity
- Multiple care profiles
- Care observation capture and timeline search
- Hindsight retain/recall memory per profile
- Care Circle shared message board (prototype, not real-time encrypted chat)
- Care tasks and caregiver-entered reminders
- Appointments
- Care handover report generation
- Accessibility controls: larger text, high contrast, simplified navigation, keyboard focus, labelled forms and live status areas
- Local SQLite store for app screens and audit trail

## Run
Python 3.10+ recommended.

```bash
pip install -r requirements.txt
cp .env.example .env
# Add secrets as environment variables or hosting-platform Secrets
uvicorn main:app --host 0.0.0.0 --port 8000
```

Open the web preview / port 8000.

## Replit
1. Create a Python Repl.
2. Upload/extract these files.
3. Add HINDSIGHT_API_KEY, HINDSIGHT_API_URL, HINDSIGHT_BANK_ID and optionally GROQ_API_KEY in Secrets.
4. Run `pip install -r requirements.txt`.
5. Set the run command to `uvicorn main:app --host 0.0.0.0 --port 8000`.

## Hindsight
When HINDSIGHT_API_KEY is set, each care profile gets its own bank named
`{HINDSIGHT_BANK_ID}-person-{id}`. Observations are retained and queries use recall.
Without the key, local SQLite search is used as a transparent development fallback.
Local mode does NOT satisfy a Hindsight-required hackathon demo. Verify current SDK
and Cloud endpoint requirements in official Hindsight documentation before deployment.

## Important prototype limits
- The Care Circle is a shared message board, not WhatsApp-grade realtime messaging.
- No authentication, role-based access control, push notifications, encrypted transport setup,
  production backup, audit controls, or regulatory compliance are included.
- For real deployment, add secure login, consent, encryption, access controls, backups,
  retention/deletion workflows, audit logs and clinical governance.
- Use synthetic demo data. Never use real patient data without appropriate consent and safeguards.
- This is not a medical device and does not diagnose, triage, prescribe or replace clinicians.
- 
