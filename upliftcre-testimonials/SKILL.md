---
name: upliftcre-testimonials
description: Helps an agent manage testimonials on their UpliftCRE website through the connector.
---

# Testimonials

Version: 2.0 (2026-12-21)

Call `ucre-subscriber/get-started` first. Use the connector tools ending in `mcp-adapter-discover-abilities`, `mcp-adapter-get-ability-info`, and `mcp-adapter-execute-ability`; execute with `ability_name` and `parameters`. Check the signed-in account and discover the tools before acting. Directors can manage testimonials. Agents and staff cannot manage testimonials through these tools. Required capabilities and ownership still apply. If refused, explain and stop; never work around the check.

1. Find the record with `ucre-subscriber/list-testimonials` using `{"post_status":"any","per_page":200}`, then read it with `ucre-subscriber/get-testimonials` using its `post_id`. Check further pages when needed. Confirm which record the agent means.
2. Ask for missing facts and show the proposed text. Use only the client’s real approved words. A new testimonial requires `ucre_testimonial_rating` as a string: `3`, `4`, or `5`; ask for the actual rating, never invent one.
3. For a new draft, use `ucre-subscriber/create-testimonials` with `post_title` and supported `fields` or `copy`, never both. For a change use `ucre-subscriber/update-testimonials` with `post_id` and the supported fields. Check the ability information for valid field names. Copy and generic fields must be saved separately. For a copy update use the `copy_fingerprint` from the latest read. Inspect refused fields and read the record back.
4. Before changing a live record, read its status, show the exact change, get a clear yes and include `expect_status` from that read. If the status or copy changed, read again and ask before overwriting. If a live child-page change is reported, show the impact and confirm before proceeding.
5. Publish a draft only on a clear yes using `ucre-subscriber/publish-testimonials` with `post_id`. To take a live page off the site, confirm and use `ucre-subscriber/unpublish-testimonials` with `post_id`; it returns to draft. Staff cannot publish or unpublish. Read the result and share the page link when available.

Never invent facts, quotes or results. Use short everyday words, match the site's voice, and never promise an outcome. Do not change another person's record without permission.
