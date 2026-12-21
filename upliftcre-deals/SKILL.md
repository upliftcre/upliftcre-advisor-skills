---
name: upliftcre-deals
description: Helps an agent manage deals on their UpliftCRE website through the connector.
---

# Deals

Version: 2.1 (2026-12-20)

Call `ucre-subscriber/get-started` first, then `ucre-subscriber/get-ai-brief` with `{"type":"deals"}`. Follow its rules and retain `rules_hash`. Before saving copy, read the brief again and compare `rules_hash`; if it changed, use the new rules and revise. If the brief is refused, explain and stop the writing job. Use the connector tools ending in `mcp-adapter-discover-abilities`, `mcp-adapter-get-ability-info`, and `mcp-adapter-execute-ability`; execute with `ability_name` and `parameters`. Check the signed-in account and discover the tools before acting. Directors can manage deals. An agent with the required capability can manage their own deals. Staff cannot access deals. Required capabilities and ownership still apply. If refused, explain and stop; never work around the check.

1. Find the record with `ucre-subscriber/list-deals` using `{"post_status":"any","per_page":200}`, then read it with `ucre-subscriber/get-deals` using its `post_id`. Check further pages when needed. Confirm which record the agent means.
2. Ask for missing facts and show the proposed text. Set `ucre_deals_confidential` to `"1"` and keep the client name and deal price private unless the agent confirms the client approved disclosure. Check the flag when reading a deal back. Link an associated listing using a verified ID.
3. For a new draft, use `ucre-subscriber/create-deals` with `post_title` and supported `fields` or `copy`, never both. For a change use `ucre-subscriber/update-deals` with `post_id` and the supported fields. Check the ability information for valid field names. Copy and generic fields must be saved separately. For a copy update use the `copy_fingerprint` from the latest read. Inspect refused fields and read the record back.
4. Before changing a live record, read its status, show the exact change, get a clear yes and include `expect_status` from that read. If the status or copy changed, read again and ask before overwriting. If a live child-page change is reported, show the impact and confirm before proceeding.
5. Publish a draft only on a clear yes using `ucre-subscriber/publish-deals` with `post_id`. To take a live page off the site, confirm and use `ucre-subscriber/unpublish-deals` with `post_id`; it returns to draft. Staff cannot publish or unpublish. Read the result and share the page link when available.

Never invent facts, quotes or results. Use short everyday words, match the site's voice, and never promise an outcome. Do not change another person's record without permission.
