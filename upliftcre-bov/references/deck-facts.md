# The facts file for the slides

Use one file, `bov.json`. Start with the same facts as the math in part 4, and add these. Leave out a line that you do
not have. The script prints a mark for a fact that the pages need, and leaves out a page that has no facts.

```json
{
  "state": "Texas", "deal": "sale", "use": "listing", "broker": "Brokerage name", "agent": "Agent name",
  "brand": "kw",
  "owner": "Pat Lowe", "address": "1200 Main St", "city": "Kyle, Texas", "summary": "18,600 SF warehouse, built 1998",
  "date": "December 24, 2026", "phone": "512-555-0142", "email": "dana@example.com",
  "size": 18600, "unit": "SF",
  "comps": [{"name": "12 Example Rd, Kyle", "date": "2026-08-14", "price": 2100000, "size": 17500, "why": "Close in size, recent"}],
  "agent_low": 2100000, "agent_high": 2300000, "agent_asking": 2350000,
  "reasons": ["Three short reasons, one sentence each."],
  "property": [["Type", "Warehouse"], ["Size", "18,600 SF"], ["Year built", "1998"]],
  "helps": ["What helps the price"], "push_on": ["What a buyer or tenant will push on"],
  "uses": [{"use": "Split it into two bays", "who": "Two smaller businesses", "needs": "Check with the city on zoning"}],
  "range_note": "One or two sentences on why this range fits the comps.",
  "plan": [{"when": "This week", "what": "Put up a listing page", "you_see": "A link to the page"}],
  "next_step": "Call me at 512-555-0142 to agree on the asking price.",
  "bio": "Two sentences about the agent.",
  "deals": [{"deal": "9 Depot Ln: 22,000 SF industrial", "side": "Seller", "closed": "May 2026"}],
  "reviews": [{"text": "The exact words from the public page", "who": "Seller, Kyle"}],
  "rests_on": ["Rent and costs from the owner", "We did not inspect the roof"], "changes": ["What would change the range"],
  "state_parts": {"Purpose of this opinion": "Text for this state part"},
  "photos": {"cover": "front.jpg", "property": "side.jpg", "map": "map.png", "headshot": "agent.jpg"}
}
```

- **`brand`:** `kw` (KW Commercial), `exp` (eXp Commercial), `cbc` (Coldwell Banker Commercial), `svn` (SVN) or `nai`
  (NAI Global). Use one only when the agent works there.
- **Any other firm:** leave out `brand`. Ask the agent for a logo and a color code. Then add `"logo": "logo.png"`, `"color": "1D5EFF"`
  and, if they have them, `"logo_for_dark_pages": "white-logo.png"` and `"dark_color": "0F1732"`. With no logo, the slides use a plain look. Never use
  another firm's logo. Use PNG or JPG files.
- **Photos:** use the agent's own photos, or photos they say they may use. A saved map must be one they may share. Never use an AI
  picture of the property. Use photos if you can get them, because the file looks much better. Put them beside `bov.json`.
- **`state_parts`:** use each name exactly as the state script printed it in `must_include`. For a fee, also add
  `"fee": true` and the parts in `must_include_if_a_fee_is_charged`. North Carolina always needs `"fee": true` or `"fee": false`. The script fills in the date, the firm name and the signature lines.
- **`no_ownership_interest`:** add `true` only after the agent said that they, and people close to them, own no part of the property.
  The script then prints the fixed line. If they do own a part, put their words in `state_parts`.
- **Some states want more in the agent line:** `"license_number"` (California), `"broker_phone"` and `"license_type"` (New York),
  `"broker_phone"` (Pennsylvania).
- **A broker checked the state rule:** add `"broker_checked": "Name"`, `"title"` if the broker gave one, and the broker's answer about the
  statement: `"statement_file": "words.txt"`, or `"broker_chose": "state-statement"` or `"plain-line"`. A name alone is not enough.
- **`rests_on`:** where the facts came from, and what the agent did **not** check. Ask the agent. Do not guess it.
- **A lease:** give each comp `rent` and `lease_type`, and give the property a `lease_type`.
- **A comp with an adjustment:** add `"adjustment": "Older roof"`.
- Keep each line short. The script tells you when a line is too long for its place.
