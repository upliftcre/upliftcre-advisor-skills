---
name: upliftcre-agent-bio
description: Helps an agent manage agent profiles on their UpliftCRE website through the connector.
---

# Agent profiles

Version: 2.1 (2026-12-20)

Call `ucre-subscriber/get-started` first, then `ucre-subscriber/get-ai-brief` with `{"type":"agents"}`. Follow its rules and retain `rules_hash`. Before saving copy, read the brief again and compare `rules_hash`; if it changed, use the new rules and revise. If the brief is refused, explain and stop the writing job. Use the connector tools ending in `mcp-adapter-discover-abilities`, `mcp-adapter-get-ability-info`, and `mcp-adapter-execute-ability`; execute with `ability_name` and `parameters`. Check the signed-in account and discover the tools before acting. Directors can manage profiles. An agent with the required capability may edit their own profile; only a director can create a profile. Staff cannot use these profile tools. Required capabilities and ownership still apply. If refused, explain and stop; never work around the check.

1. Find the record with `ucre-subscriber/list-agents` using `{"post_status":"any","per_page":200}`, then read it with `ucre-subscriber/get-agents` using its `post_id`. Check further pages when needed. Confirm which record the agent means.
2. Ask for missing facts and show the proposed text. Use only the person’s stated title and confirmed facts. An agent can update only their own profile.
3. For a new draft, use `ucre-subscriber/create-agents` with `post_title` and supported `fields` or `copy`, never both. For a change use `ucre-subscriber/update-agents` with `post_id` and the supported fields. Check the ability information for valid field names. Copy and generic fields must be saved separately. For a copy update use the `copy_fingerprint` from the latest read. Inspect refused fields and read the record back.
4. Before changing a live record, read its status, show the exact change, get a clear yes and include `expect_status` from that read. If the status or copy changed, read again and ask before overwriting. If a live child-page change is reported, show the impact and confirm before proceeding.
5. Publish a draft only on a clear yes using `ucre-subscriber/publish-agents` with `post_id`. To take a live page off the site, confirm and use `ucre-subscriber/unpublish-agents` with `post_id`; it returns to draft. Staff cannot publish or unpublish. Read the result and share the page link when available.

Never invent facts, quotes or results. Use short everyday words, match the site's voice, and never promise an outcome. Do not change another person's record without permission.
