"""naics.py - plain-English names for NAICS codes, so slides read "334111 (Computer manufacturing)".

Where the name comes from, best first:
  1. data\\naics_titles.csv written by find_awards.bat (official titles from USAspending for every code in our bids)
  2. the built-in table below (common federal supply codes, 2022 NAICS titles, shortened)
  3. the NAICS sector of the first two digits, e.g. "Manufacturing"
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

BUILTIN = {
    # agriculture, mining, utilities, construction
    "111421": "Nursery and tree production", "115310": "Support activities for forestry",
    "212321": "Construction sand and gravel mining", "221118": "Other electric power generation",
    "236220": "Commercial building construction", "237110": "Water and sewer line construction",
    "237310": "Highway, street and bridge construction", "237990": "Other heavy construction",
    "238160": "Roofing contractors", "238210": "Electrical contractors",
    "238220": "Plumbing, heating and A/C contractors", "238290": "Other building equipment contractors",
    "238320": "Painting and wall covering contractors", "238910": "Site preparation contractors",
    "238990": "All other specialty trade contractors",
    # food, textiles, apparel
    "311999": "All other food manufacturing", "313210": "Broadwoven fabric mills",
    "314910": "Textile bag and canvas mills", "314999": "All other textile product mills",
    "315250": "Cut and sew apparel manufacturing", "315990": "Apparel accessories manufacturing",
    "316210": "Footwear manufacturing", "316990": "Other leather product manufacturing",
    # wood, paper, printing, chemicals, plastics
    "321918": "Other millwork", "321999": "Misc. wood product manufacturing",
    "322211": "Corrugated box manufacturing", "322299": "All other converted paper products",
    "323111": "Commercial printing", "324110": "Petroleum refineries",
    "324191": "Petroleum lubricating oil and grease", "325180": "Other basic inorganic chemicals",
    "325199": "All other basic organic chemicals", "325211": "Plastics material and resin",
    "325412": "Pharmaceutical preparations", "325413": "In-vitro diagnostic substances",
    "325510": "Paint and coating manufacturing", "325520": "Adhesive manufacturing",
    "325612": "Polish and other sanitation goods", "325613": "Surface active agents",
    "325620": "Toilet preparation manufacturing", "325920": "Explosives manufacturing",
    "325998": "All other misc. chemical products", "326113": "Unlaminated plastics film and sheet",
    "326122": "Plastics pipe and pipe fittings", "326199": "All other plastics products",
    "326211": "Tire manufacturing", "326220": "Rubber and plastics hoses and belting",
    "326291": "Rubber products for mechanical use", "326299": "All other rubber products",
    # stone, glass, metals
    "327211": "Flat glass manufacturing", "327215": "Glass products from purchased glass",
    "327390": "Other concrete products", "327910": "Abrasive products",
    "327999": "Misc. nonmetallic mineral products", "331110": "Iron and steel mills",
    "331210": "Iron and steel pipe and tube", "331318": "Other aluminum rolling and drawing",
    "331420": "Copper rolling, drawing and extruding", "331491": "Nonferrous metal rolling and drawing",
    "332111": "Iron and steel forging", "332215": "Metal kitchen cookware and flatware",
    "332216": "Saw blade and handtool manufacturing", "332311": "Prefabricated metal buildings",
    "332312": "Fabricated structural metal", "332321": "Metal window and door manufacturing",
    "332322": "Sheet metal work", "332323": "Ornamental and architectural metal work",
    "332439": "Other metal container manufacturing", "332510": "Hardware manufacturing",
    "332613": "Spring manufacturing", "332618": "Other fabricated wire products",
    "332710": "Machine shops", "332721": "Precision turned products",
    "332722": "Bolt, nut, screw, rivet and washer", "332813": "Electroplating and coloring of metals",
    "332911": "Industrial valve manufacturing", "332912": "Fluid power valve and hose fittings",
    "332913": "Plumbing fixture fittings and trim", "332919": "Other metal valve and pipe fittings",
    "332991": "Ball and roller bearing manufacturing", "332992": "Small arms ammunition",
    "332993": "Ammunition (except small arms)", "332994": "Small arms and ordnance",
    "332996": "Fabricated pipe and pipe fittings", "332999": "All other misc. fabricated metal products",
    # machinery
    "333111": "Farm machinery and equipment", "333112": "Lawn and garden equipment",
    "333120": "Construction machinery", "333131": "Mining machinery and equipment",
    "333132": "Oil and gas field machinery", "333241": "Food product machinery",
    "333243": "Sawmill, woodworking and paper machinery", "333248": "All other industrial machinery",
    "333310": "Commercial and service industry machinery", "333413": "Industrial fans, blowers and air purification",
    "333414": "Heating equipment", "333415": "A/C, refrigeration and heating equipment",
    "333511": "Industrial mold manufacturing", "333514": "Special die, tool, jig and fixture",
    "333515": "Cutting tool and machine tool accessories", "333517": "Machine tool manufacturing",
    "333519": "Rolling mill and other metalworking machinery", "333611": "Turbine and turbine generator sets",
    "333612": "Speed changer and gear manufacturing", "333613": "Mechanical power transmission equipment",
    "333618": "Other engine equipment", "333912": "Air and gas compressors",
    "333914": "Measuring, dispensing and pumping equipment", "333921": "Elevator and moving stairway",
    "333922": "Conveyor and conveying equipment", "333923": "Hoist, crane and monorail systems",
    "333924": "Industrial trucks, tractors and trailers", "333991": "Power-driven handtools",
    "333992": "Welding and soldering equipment", "333993": "Packaging machinery",
    "333994": "Industrial process furnaces and ovens", "333995": "Fluid power cylinders and actuators",
    "333996": "Fluid power pumps and motors", "333998": "All other general purpose machinery",
    # computers, electronics
    "334111": "Electronic computer manufacturing", "334112": "Computer storage devices",
    "334118": "Computer terminals and peripherals", "334210": "Telephone apparatus",
    "334220": "Radio, TV and wireless communications equipment", "334290": "Other communications equipment",
    "334310": "Audio and video equipment", "334412": "Bare printed circuit boards",
    "334413": "Semiconductors and related devices", "334416": "Capacitors, resistors, coils and transformers",
    "334417": "Electronic connectors", "334418": "Printed circuit assemblies",
    "334419": "Other electronic components", "334510": "Electromedical apparatus",
    "334511": "Search, detection and navigation instruments", "334512": "Environmental controls",
    "334513": "Industrial process control instruments", "334514": "Totalizing fluid meters and counters",
    "334515": "Electricity measuring and test instruments", "334516": "Analytical laboratory instruments",
    "334517": "Irradiation apparatus", "334519": "Other measuring and controlling devices",
    "334610": "Magnetic and optical media",
    # electrical
    "335131": "Residential electric lighting fixtures", "335132": "Commercial electric lighting fixtures",
    "335139": "Electric lamp bulbs and lighting equipment", "335210": "Small electrical appliances",
    "335220": "Major household appliances", "335311": "Power and specialty transformers",
    "335312": "Motor and generator manufacturing", "335313": "Switchgear and switchboard apparatus",
    "335314": "Relay and industrial controls", "335910": "Battery manufacturing",
    "335921": "Fiber optic cable manufacturing", "335929": "Other communication and energy wire",
    "335931": "Current-carrying wiring devices", "335932": "Noncurrent-carrying wiring devices",
    "335991": "Carbon and graphite products", "335999": "All other electrical equipment",
    # transportation equipment
    "336110": "Automobile and light truck manufacturing", "336120": "Heavy duty truck manufacturing",
    "336211": "Motor vehicle body manufacturing", "336212": "Truck trailer manufacturing",
    "336214": "Travel trailer and camper manufacturing", "336310": "Motor vehicle engine and engine parts",
    "336320": "Motor vehicle electrical equipment", "336330": "Motor vehicle steering and suspension",
    "336340": "Motor vehicle brake systems", "336350": "Motor vehicle transmission parts",
    "336390": "Other motor vehicle parts", "336411": "Aircraft manufacturing",
    "336412": "Aircraft engine and engine parts", "336413": "Other aircraft parts and equipment",
    "336414": "Guided missiles and space vehicles", "336419": "Other missile and space vehicle parts",
    "336611": "Ship building and repairing", "336612": "Boat building",
    "336991": "Motorcycle, bicycle and parts", "336992": "Military armored vehicles and tanks",
    "336999": "All other transportation equipment",
    # furniture, misc. manufacturing
    "337110": "Wood kitchen cabinets and countertops", "337121": "Upholstered household furniture",
    "337127": "Institutional furniture", "337211": "Wood office furniture",
    "337214": "Office furniture (except wood)", "337215": "Showcases, partitions and shelving",
    "337910": "Mattress manufacturing", "339112": "Surgical and medical instruments",
    "339113": "Surgical appliances and supplies", "339114": "Dental equipment and supplies",
    "339115": "Ophthalmic goods", "339116": "Dental laboratories",
    "339920": "Sporting and athletic goods", "339940": "Office supplies (except paper)",
    "339950": "Sign manufacturing", "339991": "Gaskets, packing and sealing devices",
    "339999": "All other misc. manufacturing",
    # wholesale
    "423110": "Automobile and motor vehicle wholesalers", "423120": "Motor vehicle parts wholesalers",
    "423210": "Furniture wholesalers", "423310": "Lumber and plywood wholesalers",
    "423390": "Other construction material wholesalers", "423410": "Photographic equipment wholesalers",
    "423420": "Office equipment wholesalers", "423430": "Computer and software wholesalers",
    "423440": "Other commercial equipment wholesalers", "423450": "Medical and hospital equipment wholesalers",
    "423460": "Ophthalmic goods wholesalers", "423490": "Other professional equipment wholesalers",
    "423510": "Metal service centers", "423610": "Electrical equipment and wiring wholesalers",
    "423620": "Household appliance and electronics wholesalers", "423690": "Other electronic parts wholesalers",
    "423710": "Hardware wholesalers", "423720": "Plumbing and heating equipment wholesalers",
    "423730": "HVAC equipment wholesalers", "423740": "Refrigeration equipment wholesalers",
    "423810": "Construction and mining machinery wholesalers", "423820": "Farm and garden machinery wholesalers",
    "423830": "Industrial machinery wholesalers", "423840": "Industrial supplies wholesalers",
    "423850": "Service establishment equipment wholesalers", "423860": "Transportation equipment wholesalers",
    "423910": "Sporting goods wholesalers", "423990": "Other misc. durable goods wholesalers",
    "424120": "Stationery and office supplies wholesalers", "424130": "Industrial paper wholesalers",
    "424210": "Drugs and druggists' sundries wholesalers", "424310": "Piece goods wholesalers",
    "424350": "Clothing and accessories wholesalers", "424410": "General line grocery wholesalers",
    "424690": "Other chemical products wholesalers", "424710": "Petroleum bulk stations and terminals",
    "424720": "Petroleum products wholesalers", "424990": "Other misc. nondurable goods wholesalers",
    "425120": "Wholesale trade agents and brokers",
    # retail, transport
    "441310": "Automotive parts and accessories retailers", "444110": "Home centers",
    "449210": "Electronics and appliance retailers", "455219": "All other general merchandise retailers",
    "459999": "All other misc. retailers", "484110": "General freight trucking, local",
    "484121": "General freight trucking, long-distance", "488510": "Freight transportation arrangement",
    "492110": "Couriers and express delivery", "493110": "General warehousing and storage",
    # services
    "511210": "Software publishers", "513210": "Software publishers",
    "517111": "Wired telecommunications carriers", "517112": "Wireless telecommunications carriers",
    "518210": "Computing infrastructure and data processing", "519290": "Web search portals and other information",
    "532120": "Truck and trailer rental and leasing", "532210": "Consumer electronics and appliance rental",
    "532412": "Construction and mining equipment rental", "532420": "Office machinery rental",
    "532490": "Other commercial equipment rental", "541330": "Engineering services",
    "541380": "Testing laboratories", "541511": "Custom computer programming",
    "541512": "Computer systems design", "541513": "Computer facilities management",
    "541519": "Other computer related services", "541611": "Management consulting",
    "541614": "Logistics consulting", "541690": "Other scientific and technical consulting",
    "541715": "R&D in physical, engineering and life sciences", "541990": "All other professional services",
    "561210": "Facilities support services", "561320": "Temporary help services",
    "561499": "All other business support services", "561612": "Security guards and patrol",
    "561621": "Security systems services", "561720": "Janitorial services",
    "561730": "Landscaping services", "561790": "Other services to buildings",
    "561910": "Packaging and labeling services", "562111": "Solid waste collection",
    "562211": "Hazardous waste treatment and disposal", "562910": "Remediation services",
    "611430": "Professional and management training", "611699": "All other misc. schools and instruction",
    "621111": "Offices of physicians", "621511": "Medical laboratories",
    "811111": "General automotive repair", "811210": "Electronic equipment repair and maintenance",
    "811310": "Commercial machinery repair and maintenance", "811490": "Other personal goods repair",
}

SECTORS = {
    "11": "Agriculture and forestry", "21": "Mining", "22": "Utilities", "23": "Construction",
    "31": "Manufacturing", "32": "Manufacturing", "33": "Manufacturing", "42": "Wholesale trade",
    "44": "Retail trade", "45": "Retail trade", "48": "Transportation", "49": "Warehousing and delivery",
    "51": "Information", "52": "Finance and insurance", "53": "Rental and leasing",
    "54": "Professional, scientific and technical services", "55": "Management of companies",
    "56": "Administrative and support services", "61": "Educational services", "62": "Health care",
    "71": "Arts and recreation", "72": "Accommodation and food services", "81": "Repair and other services",
    "92": "Public administration",
}

_LOADED: dict[str, str] = {}


def load(*folders) -> int:
    """Reads naics_titles.csv (naics, title) from the given folders. Returns how many titles were read."""
    n = 0
    for f in folders:
        p = Path(f) / "naics_titles.csv"
        if not p.exists():
            continue
        try:
            t = pd.read_csv(p, dtype=str).fillna("")
        except Exception:
            continue
        for code, title in zip(t.get("naics", []), t.get("title", [])):
            code, title = str(code).strip(), str(title).strip()
            if code and title:
                _LOADED[code] = title[:1].upper() + title[1:].lower() if title.isupper() else title
                n += 1
    return n


def title(code) -> str:
    c = str(code or "").strip().split(".")[0]
    if not c[:2].isdigit():
        return ""
    return _LOADED.get(c) or BUILTIN.get(c) or SECTORS.get(c[:2], "")


def label(code, width: int = 60) -> str:
    """'334111 (Electronic computer manufacturing)'; the code alone when nothing is known."""
    c = str(code or "").strip().split(".")[0]
    t = title(c)
    if not t:
        return c
    t = t if len(c) + len(t) + 3 <= width else t[:max(8, width - len(c) - 4)].rstrip() + "…"
    return f"{c} ({t})"
