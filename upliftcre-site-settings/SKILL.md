---
name: upliftcre-site-settings
description: Helps an agent review and update supported website settings through the connector.
---

# Site settings

Version: 2.0 (2026-12-21)

Call `ucre-subscriber/get-started` first. Use the connector tools ending in `mcp-adapter-discover-abilities`, `mcp-adapter-get-ability-info`, and `mcp-adapter-execute-ability`; execute with `ability_name` and `parameters`. Discover access before acting. Directors, agents and staff can read brand options. Only a director with site settings access can change the allowed options. Do not work around a refusal.

Call `ucre-subscriber/get-site-options` with `{"keys": []}` to read the current options. Ask which setting the agent wants changed, show the current and proposed value, and get a clear yes. Check the information for `ucre-subscriber/update-site-options` for the supported keys, then send `{"options": {"<supported key>": "<value>"}}`. The tool refuses unsupported keys; do not substitute another field. Read the options back and report what changed. Never request or expose a secret.
