# The facts file (`om.json`)

One file holds every fact of one OM. Save it in the listing folder, next to the pictures. The agent does not need to see it.

## Rules

- Write only what you know. Leave out what you do not know. The page then says TBD, and the question goes on the list of open questions.
- A number is a plain number: `4150000`, not `"$4,150,000"`.
- Do no math. The scripts work out the price per unit, the totals, the averages, the leased share, the lease time and the cap rate.
- A date is `2026-12-31`.
- A picture is the name of a JPG or PNG file. A survey in a PDF: first save the right page as a PNG, and cut it to the drawing.
- Text is plain. Use no bold signs and no bullet signs.

**Needed for every OM:** `om_type`, `brand`, `office` (`legal_name`, `phone`), one agent (`name`, `phone`, `email`), and `property` (`name`, `headline`, `address`, `city`, `state`, `type`). Without these no file is made.

## All facts

| Fact | What goes in |
|---|---|
| `om_type` | `"public"`: anyone may read it. `"private"`: only buyers who signed the confidentiality agreement. |
| `sale_may_be_public` | Only for the sale of a business in a public OM. Write `true` after a clear yes. |
| `brand` | `"kw"`, `"exp"`, `"svn"`, `"cbc"` or `"nai"`. For any other firm, see "Another firm" below. |
| `property` | See the next table. |
| `cover_summary` | Cover: three or four sentences. |
| `stats` | Page 2: up to 4 tiles, each `["2019", "Year built"]`. The price, size, price per unit and zoning are there already. |
| `opportunity` | Page 2: two or three paragraphs, with an empty line between them. |
| `reason_for_sale` | `text`, and `owner_said_yes`. Write `true` only when the agent says that the owner allows it. If not, the reason stays out. |
| `highlights`, `location_highlights` | Up to 10 and up to 6 bullets. One line each. |
| `uses` | Up to 3, each with `title` and `text`: the best use, the second one, and how to add value. |
| `considerations` | Up to 6 things that a buyer must plan for. |
| `pictures` | `cover`, `location_map` (road map), `photos` (up to 12, the best first), `aerial` (with the property line on it), `area_map` (a wide aerial), `survey`. |
| `area_labels` | Names on the area map. Each has `text`, and `x` and `y` from 0 to 100, counted from the left and from the top of the picture. Add `subject`: `true` for the property itself. |
| `rent_roll`, `income`, `buyers_may_see` | See "A property with rent or sales" below. |
| `comps` | `source`, and `rows`: up to 8 sales, the best one first. Each has `name`, `county`, `sold` ("May 2026"), `price`, `size`, `miles` (straight line), and `note` for the first one. Leave out a sale with no price or no size. |
| `people` | The result of the Census script, as it is. For numbers from a report, use the same form: `source`, and `rings` "1", "3" and "5", each with `population`, `households`, `household_size`, `median_age`, `median_income`, `median_home_value`. |
| `market` | `traffic`: up to 3, each with `count`, `road`, `where`. Then `year`, `zip_population`, `zip_population_note`, `zip_growth` ("18.4%"), `zip_growth_label` ("Growth since 2020"), `zip_growth_note`, `daytime_population`, `daytime_note`, and `sources`. |
| `agents` | One to four. Each has `name`, `title`, `license` (as the state writes it), `phone`, `email`, `bio`, `photo`, and `form` (the state form: a PDF or a picture, or a list of them, up to 6 pages). `holds_broker_license` is `true` only when the agent has one. |
| `office` | The brokerage: `legal_name`, `license`, `phone`. They go on every page. |
| `team`, `website` | One small line below the logo. |
| `leave_out` | Pages that the agent does not want: `glance`, `highlights`, `uses`, `photos`, `aerial`, `area_map`, `survey`, `rent_roll`, `income`, `comps`, `people`, `market`, `about`, `disclosure`. |
| `keep_out` | Words that must not be in the file, for example the owner's name. The check also looks in hidden places. |
| `open_questions` | Your own questions from the papers. Each has `who` (Owner, Surveyor, City, Title company, Agent), `question`, and `why`. |

| `property` | What goes in |
|---|---|
| `name` | A short name, for example "Example Crossing". |
| `headline` | The big line on the cover: "111.65 Acres on Interstate 37 in San Antonio, TX". |
| `address`, `city`, `state`, `zip`, `county` | The state has two letters. |
| `type` | `land`, `retail`, `office`, `industrial`, `multifamily`, `storage`, `hospitality`, `mixed use`, `special use`, or `business` (a running business is part of the sale). |
| `size`, `unit` | For a building, use its size and `"SF"`, and put the acres in `stats`. For land use `"acre"`. For apartments, hotels or parks you can use `"unit"`, `"room"` or `"pad"`. |
| `size_label` | Other words for the size on the cover, when "Building SF" or "Acres" is wrong. |
| `price` | A number. Leave it out when it is not set. The cover then says PRICE TBD. |
| `price_words` | Words in place of a price: "Call for offers". The OM then shows no price per unit. |
| `instead_of_price_per_unit` | With no price: another fact for that place, for example `["0.74", "Lot acres"]`. |
| `zoning` | A short name. |

## A property with rent or sales

`rent_roll` has `as_of`, `source`, `rent_basis` (what the rents include, for example "NNN"), and one of these two:

- `tenants` (shops, offices, warehouses). Each has `name`, `type` ("Dentist"), `size`, `rent_a_year`, `lease_end` (a date or "Month-to-month") and `options`. An empty space is a row too, with `vacant`: `true` and its `size`.
- `units` (apartments, storage, homes). Each has `type`, `count`, `size`, `rent_a_month`, `market_rent_a_month` and `occupied`.

A rent that you do not know: leave it out, and the script asks for it. A tenant who pays nothing has the rent `0`.

`income` has `period`, `source`, `lines` and `expenses`. A line is `["Base rent", 404060]`. Add a third number to every line for a forecast, or to none.

- Write expenses as plus numbers.
- Leave out loan payments, depreciation, income tax and big one-time repairs. They are not operating expenses.
- For a business, `lines` are the sales and `expenses` are the costs. Use `result_name` for the name of the last line ("Seller's yearly profit") and `total_name` for the sales line.

`buyers_may_see` is only for a public OM. Write `true` only after a clear yes from the agent.

| Fact | With no yes, a public OM |
|---|---|
| `occupancy` | does not say how full the building is |
| `tenant_names` | shows the kind of tenant ("Dentist"), not the name |
| `rents` | shows no rents and no lease options |
| `income` | has no income page and no cap rate |

A private OM shows all of them. A forecast is only in a private OM, also after a yes.

## Another firm

`"brand": {"name": "Example Realty", "site": "https://www.example.com", "logo": "logo.png", "color": "145A3C"}`

- `logo`: the firm's own file, a large PNG. It is never recolored.
- `color`: the firm's main color, as six letters or numbers. It must be dark enough for white words.
- You can add `logo_for_dark` (the firm's white logo for the dark bar), `dark_color` (for the bar), and `line` (for example "Each office is independently owned and operated.").

## What comes back

| Result | What to do |
|---|---|
| PASS | The file is ready for your own look at each page. |
| FAIL | The file is a draft. It names what is open. Ask the agent, or fix the fact, and run it again. |
| STOP | No file was made. Fix what it names, and run it again. |

To change an OM, change `om.json` and run it again. If a person changed the PowerPoint by hand, the script does not write over it. It makes a second file, and it says so. To check the file that the person changed, add `--check`.

## Example

All names and numbers here are made up. Never copy one into a real OM.

```json
{
  "om_type": "public",
  "brand": "kw",
  "property": {
    "name": "Example Crossing", "headline": "14,820 SF Shopping Center in New Braunfels, TX",
    "address": "1234 Example Parkway", "city": "New Braunfels", "state": "TX", "zip": "78130", "county": "Comal",
    "type": "retail", "size": 14820, "unit": "SF", "price": 4150000, "zoning": "C-1B"
  },
  "stats": [["2019", "Year built"], ["1.62 acres", "Land"], ["72", "Parking spaces"], ["23,514", "Vehicles a day"]],
  "cover_summary": "A shopping center from 2019 on a busy road in New Braunfels. A dentist and a gym pay rent today. One space is open for a new tenant or for the buyer.",
  "opportunity": "Example Crossing is a 14,820 SF shopping center from 2019. It sits on FM 306, where 23,514 vehicles pass each day.\n\nPeople need these shops in person. The leases end in different years, so the rent does not stop all at once.",
  "reason_for_sale": {"text": "The owner is moving to Colorado.", "owner_said_yes": false},
  "highlights": ["Built in 2019", "Leases end in different years", "72 parking spaces"],
  "location_highlights": ["1.2 miles to Interstate 35", "Next to a new hospital"],
  "uses": [
    {"title": "Steady rent", "text": "Two tenants pay rent today."},
    {"title": "Owner-user", "text": "The open space is ready for the buyer's own business."},
    {"title": "Room to grow", "text": "The open space can bring more rent."}
  ],
  "considerations": ["One lease ends in 2030.", "The open space needs a tenant."],
  "pictures": {
    "cover": "cover.jpg", "location_map": "location-map.png", "photos": ["photo-1.jpg", "photo-2.jpg", "photo-3.jpg"],
    "aerial": "aerial.jpg", "area_map": "area.jpg", "survey": "survey.png"
  },
  "area_labels": [{"text": "SUBJECT", "x": 52, "y": 50, "subject": true}, {"text": "Interstate 35", "x": 78, "y": 74}],
  "rent_roll": {
    "as_of": "2026-12-01", "source": "Owner's rent roll, December 1, 2026", "rent_basis": "NNN (tenants also pay taxes, insurance and upkeep)",
    "tenants": [
      {"name": "Sample Fitness", "type": "Gym", "size": 9000, "rent_a_year": 189000, "lease_end": "2031-08-31", "options": "1 x 5 years"},
      {"name": "Example Dental Studio", "type": "Dentist", "size": 4820, "rent_a_year": 137370, "lease_end": "2030-02-28"},
      {"vacant": true, "size": 1000}
    ]
  },
  "income": {
    "period": "12 months to November 30, 2026", "source": "Owner's income statement",
    "lines": [["Base rent", 326370], ["Expenses paid back by tenants", 104200]],
    "expenses": [["Property taxes", 71200], ["Insurance", 18900], ["Repairs and upkeep", 21400], ["Management", 15600]]
  },
  "buyers_may_see": {"occupancy": false, "tenant_names": false, "rents": false, "income": false},
  "comps": {
    "source": "Agent's comp file, December 2026",
    "rows": [
      {"name": "Sample Creek Plaza", "county": "Comal", "sold": "May 2026", "price": 3950000, "size": 13400, "miles": 1.2, "note": "Sold May 2026, same age"},
      {"name": "Sample Oak Center", "county": "Comal", "sold": "Jan 2026", "price": 5200000, "size": 19800, "miles": 3.4}
    ]
  },
  "people": {
    "source": "U.S. Census Bureau, 2020 Census and American Community Survey 2020-2024",
    "rings": {
      "1": {"population": 9120, "households": 3410, "household_size": 2.61, "median_age": 36.8, "median_income": 78400, "median_home_value": 312000},
      "3": {"population": 52300, "households": 19600, "household_size": 2.6, "median_age": 37.1, "median_income": 81900, "median_home_value": 324000},
      "5": {"population": 118900, "households": 44100, "household_size": 2.63, "median_age": 37.4, "median_income": 88600, "median_home_value": 341000}
    }
  },
  "market": {
    "traffic": [{"count": 23514, "road": "FM 306", "where": "at the site"}, {"count": 98200, "road": "Interstate 35", "where": "1.2 miles west"}],
    "year": 2026, "zip_population": 97250, "zip_growth": "18.4%", "zip_growth_label": "Growth since 2020", "daytime_population": 88400,
    "sources": "TxDOT 2025 counts; trade area report, December 2026"
  },
  "agents": [
    {
      "name": "Alex Example", "title": "Commercial Advisor", "license": "TX 0712345", "phone": "830-555-0142", "email": "alex@example.com",
      "bio": "I help owners and buyers of commercial property in the Texas Hill Country.\n\nI walk each property before I list it.",
      "photo": "alex.jpg", "form": "iabs-alex.png"
    }
  ],
  "office": {"legal_name": "Example Hill Country Realty, LLC", "license": "9001234", "phone": "830-555-0100"},
  "team": "Example Retail Group", "website": "example.com",
  "keep_out": ["Harold Quimby"],
  "open_questions": [{"who": "Surveyor", "question": "Is the parking lot on the survey?", "why": "Two papers show a different number of spaces."}]
}
```
