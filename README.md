# Montpret Catalog App

A Python WhatsApp catalogue and quotation assistant previously operated for Montpret S.R.L., a Bolivian concrete-pipe business. It receives Twilio webhooks, guides customers through a Spanish-language menu and quotation, calculates prices, and hands enquiries to sales. This repository preserves the running application and its supporting components for adaptation to another business. The service is currently offline and requires renewed integrations and configuration before use.

## What is included

- Flask webhook with Twilio signature validation and WhatsApp message delivery.
- Menu, product selection, quotation, sales handoff and a text catalogue.
- An in-memory session manager with expiry, duplicate handling and rate limiting.
- SendGrid error alerts and a static price table.
- Historical Raspberry Pi service and Cloudflare tunnel scripts in `deployment/`.
- A separate local Qwen-based sales assistant in `local-model/qwen-tubes-sales/`. The available files do not establish whether it was connected to the WhatsApp application.

## How it fits together

Twilio sends a WhatsApp webhook to `/webhook` → `app.py` validates the request → `orchestrator.py` validates and routes it using `router.py` and `state_manager.py` → pricing and response modules produce actions → `twilio_sender.py` sends messages and templates. `alert_service.py` uses SendGrid for operational alerts. Prices are in `pricing_repository.py`; the customer-facing catalogue is `catalogue.txt`.

Sessions and quotes are held in process memory, so restarts lose them and multiple workers do not share state. This matters when adapting the application. `app.py` initializes the Twilio configuration and starts a cleanup thread on import, so importing it is not an offline test.

## Recovering and adapting

1. Create a Python 3.12 or 3.13 virtual environment and install `pip install -r requirements.txt`.
2. Copy `.env.example` to `.env` and fill in new credentials and settings. Never commit the populated file.
3. Provision a Twilio WhatsApp sender and the menu, diameter, length, sales prompt and sales handoff content templates. `config.py` lists required variables and menu IDs; template list item IDs must match the validation, routing and pricing logic. Startup fetches diameter and length template IDs from Twilio and fails if it cannot reach them or extract IDs.
4. Configure SendGrid and both sales handoff numbers. Review `twilio_sender.py` for the required handoff template variables and `response_builder.py` for customer-facing messages.
5. Replace company details, catalogue, prices, currency, timezone, delivery rules and text with verified details for the new business. Historical prices are examples, not current offers. The Qwen-based assistant contains a different historical product list and must not be treated as the app's price source.
6. Before reconnecting, review signature validation behind your chosen proxy, webhook URL, WhatsApp template approvals and opt-in rules, privacy of customer data in logs, session persistence, concurrency, and error handling. The included Flask development server and old tunnel scripts are historical examples and need review for any new deployment.

The original app listened on port 5000 and Twilio posted to `/webhook` through a Cloudflare quick tunnel. Those service files contain paths specific to the old Pi; adapt them before use. No service is started by this repository.

## Files and provenance

The root Python files and catalogue were recovered from `/home/jmos0905/montpret_app` on the Raspberry Pi. The source had no Git history in that directory. Historical launch files were recovered from `/home/jmos0905/services` and `/etc/systemd/system`. The Qwen-based assistant was recovered from `/home/jmos0905/ai`; its 1.1 GB Qwen 2.5 1.5B Instruct Q4_K_M model and llama.cpp runtime are not included. Its runner expects the original `~/ai` layout. The recovered system prompt ends mid-sentence and is preserved as found.

Original environment files, logs, virtual environment, model weights, and tunnel URL are excluded: they can contain credentials or customer information, are machine-specific, or are large third-party artifacts. Twilio template definitions live in the original Twilio account and were not recovered locally; IDs alone are insufficient to recreate them. Shell history suggests the app had earlier been copied from an Ubuntu server, but that server was not inspected.

## Verification and limitations

The source has been syntax-checked offline. The integration has not been run or tested against Twilio, WhatsApp, SendGrid or a public tunnel during recovery. Historical logs show successful WhatsApp activity and later failures fetching Twilio content templates. Review dependencies and security before reuse. No license has been selected; confirm rights to the business content and choose a license before distributing or reusing it publicly.
