# SoloOps pilot (public bootstrap only)

Password-protected, single-operator, free-tier video editing proof of concept. Source is generic: no customer media, proprietary V9 application source, credentials, vehicle inventory, or lead data are committed.

This is not a production SaaS or AI sales agent. Uses ffmpeg to assemble up to 4 user-uploaded clips/photos into 2 draft MP4s (English and Chinese lower-third messages), requires human verification, and never posts to social platforms. Render free-tier storage is ephemeral; uploads/results disappear on redeploy or restart. No persistent storage, backups, customer accounts, payments, model API integration, real inventory sync or DM ingestion.

Set SOLOOPS_PILOT_USER and SOLOOPS_PILOT_PASSWORD as private Render env vars (16+ character password). Use Docker context soloops-pilot and Dockerfile soloops-pilot/Dockerfile.

Do not use for sensitive customer or private personal data. Do not deploy without an HTTPS endpoint and login. Production SoloOps code belongs in a private repository.
