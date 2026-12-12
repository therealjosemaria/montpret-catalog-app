# Historical deployment files

These files document the recovered Raspberry Pi setup; they are not installed by this repository. `montpret-app.service` launched `app.sh`, which ran the app from its original home directory. `cloudflared-tunnel.service` launched `cloudflared.sh`, which exposed localhost:5000 via a temporary Cloudflare tunnel and recorded its URL. Paths and service settings are specific to the old machine. A quick tunnel URL can change and would need to match the Twilio webhook configuration. Review security and replace these scripts for a new deployment.
