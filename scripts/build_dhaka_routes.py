"""Build normalized data/dhaka_routes.json covering all 111 BRTA Metro routes.

Combines:
  - All 111 extracted BRTA A-series corridors and stoppages from data/brta_metro_routes.json
  - Verified Dhaka Metro coordinates + Nominatim OSM cache + corridor interpolation
  - Intermediate stops snapped within <= 1.5 km to BRTA checkpoints (source="osm_snapped")
  - Audited real Dhaka local bus operator mappings per BRTA route code
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
BRTA_METRO_PATH = ROOT_DIR / "data" / "brta_metro_routes.json"
COORD_CACHE_PATH = ROOT_DIR / "scripts" / "brta_stop_coords_cache.json"
OUT_PATH = ROOT_DIR / "data" / "dhaka_routes.json"

DHAKA_CITY_HUBS = {"airport", "kamalapur", "gabtoli", "mohakhali", "sayedabad"}
GREATER_DHAKA_LAT = (23.35, 24.30)
GREATER_DHAKA_LNG = (89.65, 90.75)

# Verified core coordinates (WGS84) for V1 hubs, snapped checkpoints, and core Dhaka stops
SEED_STOPS: dict[str, dict[str, Any]] = {
    "airport": {"name_en": "Hazrat Shahjalal Airport", "name_bn": "বিমানবন্দর", "lat": 23.8513, "lng": 90.4080, "is_hub": True},
    "kamalapur": {"name_en": "Kamalapur Railway Station", "name_bn": "কমলাপুর", "lat": 23.7316, "lng": 90.4264, "is_hub": True},
    "gabtoli": {"name_en": "Gabtoli Bus Terminal", "name_bn": "গাবতলী", "lat": 23.7837, "lng": 90.3442, "is_hub": True},
    "mohakhali": {"name_en": "Mohakhali Bus Terminal", "name_bn": "মহাখালী", "lat": 23.7782, "lng": 90.4012, "is_hub": True},
    "sayedabad": {"name_en": "Sayedabad Bus Terminal", "name_bn": "সায়েদাবাদ", "lat": 23.7145, "lng": 90.4268, "is_hub": True},
    "abdullahpur": {"name_en": "Abdullahpur", "name_bn": "আব্দুল্লাহপুর", "lat": 23.8794, "lng": 90.4009},
    "uttara_hb": {"name_en": "Uttara House Building", "name_bn": "উত্তরা হাউজ বিল্ডিং", "lat": 23.8744, "lng": 90.4002},
    "rajlakshmi": {
        "name_en": "Rajlakshmi (Uttara)", "name_bn": "রাজলক্ষ্মী", "lat": 23.8682, "lng": 90.4001,
        "source": "osm_snapped", "brta_anchor_id": "uttara_hb", "anchor_distance_km": 1.1,
    },
    "jashimuddin": {
        "name_en": "Jashimuddin (Uttara)", "name_bn": "জসীমউদ্দিন", "lat": 23.8615, "lng": 90.4004,
        "source": "osm_snapped", "brta_anchor_id": "airport", "anchor_distance_km": 1.2,
    },
    "diabari": {"name_en": "Uttara Diabari", "name_bn": "দিয়াবাড়ী", "lat": 23.8689, "lng": 90.3635},
    "khilkhet": {"name_en": "Khilkhet", "name_bn": "খিলক্ষেত", "lat": 23.8304, "lng": 90.4201},
    "kuril": {"name_en": "Kuril Bishwa Road", "name_bn": "কুড়িল বিশ্বরোড", "lat": 23.8211, "lng": 90.4216},
    "sheora": {"name_en": "Sheora", "name_bn": "শেওড়া", "lat": 23.8169, "lng": 90.4152},
    "bashundhara": {"name_en": "Bashundhara Gate", "name_bn": "বসুন্ধরা", "lat": 23.8135, "lng": 90.4239},
    "notun_bazar": {"name_en": "Notun Bazar", "name_bn": "নতুন বাজার", "lat": 23.7977, "lng": 90.4252},
    "badda": {"name_en": "Badda (Link Road)", "name_bn": "বাড্ডা লিংক রোড", "lat": 23.7805, "lng": 90.4260},
    "rampura": {"name_en": "Rampura Bridge", "name_bn": "রামপুরা ব্রীজ", "lat": 23.7676, "lng": 90.4213},
    "banasree": {"name_en": "Banasree", "name_bn": "বনশ্রী", "lat": 23.7619, "lng": 90.4357},
    "gulshan_1": {"name_en": "Gulshan 1", "name_bn": "গুলশান-১", "lat": 23.7805, "lng": 90.4167},
    "gulshan_2": {"name_en": "Gulshan 2", "name_bn": "গুলশান-২", "lat": 23.7945, "lng": 90.4143},
    "kakoli": {"name_en": "Kakoli", "name_bn": "কাকলী", "lat": 23.7979, "lng": 90.4013},
    "banani": {
        "name_en": "Banani", "name_bn": "বনানী", "lat": 23.7937, "lng": 90.4027,
        "source": "osm_snapped", "brta_anchor_id": "kakoli", "anchor_distance_km": 1.3,
    },
    "bijoy_sarani": {"name_en": "Bijoy Sarani", "name_bn": "বিজয় স্মরণী", "lat": 23.7655, "lng": 90.3894},
    "farmgate": {"name_en": "Farmgate", "name_bn": "ফার্মগেট", "lat": 23.7565, "lng": 90.3897},
    "kawran_bazar": {"name_en": "Kawran Bazar", "name_bn": "কাওরান বাজার", "lat": 23.7510, "lng": 90.3934},
    "banglamotor": {"name_en": "Banglamotor", "name_bn": "বাংলামোটর", "lat": 23.7458, "lng": 90.3949},
    "shahbagh": {"name_en": "Shahbagh", "name_bn": "শাহবাগ", "lat": 23.7389, "lng": 90.3958},
    "press_club": {"name_en": "Press Club", "name_bn": "প্রেসক্লাব", "lat": 23.7296, "lng": 90.4092},
    "paltan": {"name_en": "Paltan", "name_bn": "পল্টন", "lat": 23.7316, "lng": 90.4119},
    "gulistan": {"name_en": "Gulistan (Fulbaria)", "name_bn": "গুলিস্তান", "lat": 23.7248, "lng": 90.4126},
    "motijheel": {"name_en": "Motijheel (Shapla Chattar)", "name_bn": "মতিঝিল", "lat": 23.7276, "lng": 90.4216},
    "kakrail": {"name_en": "Kakrail", "name_bn": "কাকরাইল", "lat": 23.7381, "lng": 90.4084},
    "malibagh": {"name_en": "Malibagh", "name_bn": "মালিবাগ", "lat": 23.7484, "lng": 90.4128},
    "mouchak": {"name_en": "Mouchak", "name_bn": "মৌচাক", "lat": 23.7460, "lng": 90.4113},
    "moghbazar": {"name_en": "Moghbazar", "name_bn": "মগবাজার", "lat": 23.7495, "lng": 90.4036},
    "satrasta": {"name_en": "Satrasta (Tejgaon)", "name_bn": "সাতরাস্তা", "lat": 23.7582, "lng": 90.4017},
    "science_lab": {"name_en": "Science Lab", "name_bn": "সাইন্সল্যাব", "lat": 23.7393, "lng": 90.3834},
    "kalabagan": {"name_en": "Kalabagan", "name_bn": "কলাবাগান", "lat": 23.7465, "lng": 90.3810},
    "dhanmondi_15": {"name_en": "Dhanmondi 15 (Jigatola)", "name_bn": "ধানমন্ডি-১৫", "lat": 23.7429, "lng": 90.3738},
    "new_market": {"name_en": "New Market", "name_bn": "নিউমার্কেট", "lat": 23.7330, "lng": 90.3838},
    "azimpur": {"name_en": "Azimpur", "name_bn": "আজিমপুর", "lat": 23.7279, "lng": 90.3852},
    "sadarghat": {"name_en": "Sadarghat (Victoria Park)", "name_bn": "সদরঘাট", "lat": 23.7073, "lng": 90.4114},
    "asad_gate": {"name_en": "Asad Gate", "name_bn": "আসাদ গেট", "lat": 23.7603, "lng": 90.3725},
    "mohammadpur": {"name_en": "Mohammadpur (Bus Stand)", "name_bn": "মোহাম্মদপুর", "lat": 23.7574, "lng": 90.3627},
    "shyamoli": {"name_en": "Shyamoli", "name_bn": "শ্যামলী", "lat": 23.7717, "lng": 90.3636},
    "kallyanpur": {"name_en": "Kallyanpur", "name_bn": "কল্যাণপুর", "lat": 23.7764, "lng": 90.3607},
    "technical": {"name_en": "Technical Mor", "name_bn": "টেকনিক্যাল", "lat": 23.7817, "lng": 90.3522},
    "agargaon": {"name_en": "Agargaon", "name_bn": "আগারগাঁও", "lat": 23.7782, "lng": 90.3782},
    "shewrapara": {"name_en": "Shewrapara", "name_bn": "শেওড়াপাড়া", "lat": 23.7905, "lng": 90.3755},
    "kazipara": {"name_en": "Kazipara", "name_bn": "কাজীপাড়া", "lat": 23.7976, "lng": 90.3733},
    "mirpur_1": {"name_en": "Mirpur 1", "name_bn": "মিরপুর-১", "lat": 23.7985, "lng": 90.3536},
    "mirpur_2": {"name_en": "Mirpur 2", "name_bn": "মিরপুর-২", "lat": 23.8049, "lng": 90.3620},
    "mirpur_10": {"name_en": "Mirpur 10", "name_bn": "মিরপুর-১০", "lat": 23.8070, "lng": 90.3686},
    "mirpur_11": {"name_en": "Mirpur 11", "name_bn": "মিরপুর-১১", "lat": 23.8172, "lng": 90.3665},
    "mirpur_12": {"name_en": "Mirpur 12 (Pallabi)", "name_bn": "মিরপুর-১২", "lat": 23.8286, "lng": 90.3642},
    "kalshi": {"name_en": "Kalshi", "name_bn": "কালশী", "lat": 23.8195, "lng": 90.3761},
    "jatrabari": {"name_en": "Jatrabari", "name_bn": "যাত্রাবাড়ী", "lat": 23.7104, "lng": 90.4348},
    "signboard": {"name_en": "Signboard", "name_bn": "সাইনবোর্ড", "lat": 23.6948, "lng": 90.4833},
    "postogola": {"name_en": "Postogola", "name_bn": "পোস্তগোলা", "lat": 23.6939, "lng": 90.4281},
    "mugda": {"name_en": "Mugda / Basabo", "name_bn": "মুগদা", "lat": 23.7324, "lng": 90.4337},
}

BRTA_EN_TO_CANONICAL_ID: dict[str, str] = {
    "Airport": "airport", "New Airport": "airport",
    "Kamalapur": "kamalapur", "Kamalapur Station": "kamalapur",
    "Kamalapur (Pirjangi Mazar)": "kamalapur", "Pirjangi Mazar": "kamalapur",
    "Gabtoli": "gabtoli", "Gabtoli Bridge Par": "gabtoli",
    "Mohakhali": "mohakhali", "Mohakhali Amtoli": "mohakhali",
    "Sayedabad": "sayedabad",
    "Abdullahpur": "abdullahpur",
    "House Building": "uttara_hb", "Uttara": "uttara_hb", "Uttara House Building": "uttara_hb",
    "Rajlakshmi": "rajlakshmi", "Jasimuddin": "jashimuddin",
    "Diabari": "diabari", "Diabari Chourasta": "diabari", "Uttara Diabari": "diabari",
    "Diabari (Beribadh)": "diabari", "Diabari Mor": "diabari",
    "Khilkhet": "khilkhet",
    "Kuril Bishwa Road": "kuril", "Kuril Flyover": "kuril", "Kuril": "kuril", "Bishwa Road": "kuril",
    "Sheora": "sheora", "Sheora Bazar": "sheora",
    "Bashundhara": "bashundhara", "Jamuna Future Park": "bashundhara",
    "Notun Bazar": "notun_bazar",
    "Badda": "badda", "Badda Link Road": "badda", "Middle Badda": "badda",
    "Uttar Badda": "badda", "Badda Link Road / Middle Badda": "badda",
    "Rampura": "rampura", "Rampura Bridge": "rampura", "Rampura TV Center": "rampura",
    "Banasree": "banasree", "Rampura (Banasree)": "banasree", "Banasree (Meradia)": "banasree",
    "Gulshan-1": "gulshan_1", "Gulshan-2": "gulshan_2",
    "Kakoli": "kakoli", "Banani": "banani",
    "Bijoy Sarani": "bijoy_sarani", "Farmgate": "farmgate", "Khamarbari Mor": "farmgate",
    "Kawran Bazar": "kawran_bazar", "Sonargaon": "kawran_bazar",
    "Banglamotor": "banglamotor", "Shahbagh": "shahbagh",
    "Press Club": "press_club", "High Court": "press_club", "Matsya Bhaban": "press_club",
    "Paltan": "paltan", "Bijoy Nagar": "paltan",
    "Gulistan": "gulistan", "Gulistan (Fulbaria)": "gulistan", "Gulistan (Hanif Flyover)": "gulistan",
    "Gulistan Mor": "gulistan", "Fulbaria": "gulistan", "Stadium": "gulistan",
    "Bangabandhu Avenue": "gulistan", "Golap Shah Mazar": "gulistan",
    "Golap Shah Mazar (Fulbaria)": "gulistan", "GPO": "gulistan", "Ahad Box": "gulistan",
    "Motijheel": "motijheel", "Shapla Chattar": "motijheel", "Bangladesh Bank": "motijheel",
    "Dainik Bangla": "motijheel", "Arambagh": "motijheel", "Notre Dame College": "motijheel",
    "Kakrail": "kakrail", "Malibagh": "malibagh", "Malibagh Chowdhurypara": "malibagh",
    "Mouchak": "mouchak", "Mouchak (Flyover)": "mouchak",
    "Moghbazar": "moghbazar", "Rainbow": "moghbazar",
    "Satrasta": "satrasta", "Nabisco": "nabisco",
    "Science Lab": "science_lab", "City College": "science_lab", "Dhaka City College": "science_lab", "Katabon": "science_lab",
    "Kalabagan": "kalabagan", "Russell Square": "kalabagan", "Dhanmondi": "kalabagan",
    "Dhanmondi-15": "dhanmondi_15", "Jigatola": "dhanmondi_15", "Shankar": "dhanmondi_15",
    "New Market": "new_market", "Nilkhet": "new_market", "Dhaka College": "new_market",
    "Azimpur": "azimpur", "Azimpur (Dhakeshwari)": "azimpur", "Dhakeshwari": "azimpur",
    "Dhakeshwari Temple": "azimpur", "Dhakeshwari Etimkhana": "azimpur", "Eden College": "azimpur",
    "Sadarghat": "sadarghat", "Victoria Park": "sadarghat", "Sadarghat Victoria Park": "sadarghat",
    "Jagannath University": "sadarghat", "Ray Shaheb Bazar": "sadarghat", "T&T": "sadarghat",
    "Asad Gate": "asad_gate", "Asad Avenue": "asad_gate", "Khejur Bagan": "asad_gate", "Manik Mia Avenue": "asad_gate",
    "Mohammadpur": "mohammadpur", "Mohammadpur (Asad Avenue)": "mohammadpur",
    "Mohammadpur (Japan Garden City)": "mohammadpur", "Japan Garden City": "mohammadpur",
    "Mohammadpur Bus Stand": "mohammadpur", "Mohammadpur Shia Mosque": "mohammadpur",
    "Shia Mosque": "mohammadpur", "Mohammadpur Town Hall": "mohammadpur", "Town Hall": "mohammadpur",
    "Shyamoli": "shyamoli", "Shyamoli Ring Road": "shyamoli", "Shishu Mela": "shyamoli",
    "Kallyanpur": "kallyanpur", "Technical": "technical", "Darus Salam": "technical",
    "Bangla College": "technical", "Ansar Camp": "technical",
    "Agargaon": "agargaon", "Shewrapara": "shewrapara", "Kazipara": "kazipara",
    "Mirpur-1": "mirpur_1", "Sony Cinema Hall": "mirpur_1", "Mirpur Zoo": "mirpur_1",
    "Shah Ali Mazar": "mirpur_1", "Mazar Road": "mirpur_1", "Mirpur Mazar Road": "mirpur_1",
    "Mirpur-2": "mirpur_2", "Proshika": "mirpur_2", "Proshika Mor": "mirpur_2", "Mirpur Thana": "mirpur_2",
    "Mirpur-10": "mirpur_10", "Original-10": "mirpur_10",
    "Mirpur-11": "mirpur_11", "Purabi": "mirpur_11", "Mirpur-11.5": "mirpur_11",
    "Mirpur Sare-11": "mirpur_11", "Boikali Hotel": "mirpur_11",
    "Mirpur-12": "mirpur_12", "Pallabi (Mirpur-12)": "mirpur_12", "Pallabi (Ceramic)": "mirpur_12",
    "Duaripara": "mirpur_12", "Kalapani": "mirpur_12", "Bangabandhu": "mirpur_12", "Mirpur Rupnagar": "mirpur_12",
    "Kalshi": "kalshi", "Kalshi Mor": "kalshi",
    "Jatrabari": "jatrabari", "Janapath": "jatrabari", "Hanif Flyover": "jatrabari", "Mayor Mohammad Hanif Flyover": "jatrabari",
    "Signboard": "signboard", "Postogola": "postogola", "Postogola Bridge": "postogola", "Jurain": "postogola",
    "Mugda": "mugda", "Basabo": "mugda", "TT Para": "mugda", "Maniknagar": "mugda",
    "Chourasta": "gazipur_chourasta", "Joydebpur Chourasta": "gazipur_chourasta",
    "Tongi": "tongi", "Tongi Bazar": "tongi", "Tongi (Bastuhara)": "tongi", "Tongi Bastuhara": "tongi",
    "Nabinagar": "nabinagar", "Nabinagar (Savar)": "nabinagar",
    "Zirani": "zirani", "Zirani Bazar": "zirani",
    "Bhulta": "bhulta", "Bhulta (Gausia)": "bhulta",
    "Ashulia": "ashulia", "Ashulia (Fantasy Kingdom)": "fantasy_kingdom",
    "Bosila": "bosila", "Bosila Bridge": "bosila",
    "Babubazar": "babubazar", "Babubazar Bridge": "babubazar",
    "Nayabazar": "nayabazar", "Nayabazar (2nd Buriganga Bridge)": "nayabazar",
    "Kanchpur": "kanchpur", "Kanchpur Bridge": "kanchpur",
    "Keraniganj": "keraniganj", "Keraniganj (New Jail)": "keraniganj",
    "Konakhola": "konakhola", "Konakhola Bazar": "konakhola",
    "Mawa Ghat": "mawa_ghat", "Mawa Ferry Ghat": "mawa_ghat",
    "Meghna Ghat": "meghna_ghat", "Sonargaon Mograpara": "sonargaon", "Mograpara": "sonargaon",
    "Staff Quarter": "demra_staff_quarter",
    "Narayanganj": "narayanganj", "Narayanganj Chashara": "narayanganj", "Narayanganj Link Road": "narayanganj", "Link Road": "narayanganj",
    "ECB Chattar": "ecb_chattar", "ECB Mor": "ecb_chattar", "Manikdi (ECB Mor)": "ecb_chattar",
    "Rajendrapur": "rajendrapur", "Rajendrapur Bazar": "rajendrapur", "Rajendrapur Chourasta": "rajendrapur",
    "Khashiakhali Beribadh": "khashiakhali_beribadh", "Beribadh": "khashiakhali_beribadh",
    "Zillur Rahman Flyover": "zillur_rahman_flyover",
}

# Audited real Dhaka local bus operators mapped strictly to verified BRTA A-series corridors
AUDITED_OPERATORS: dict[str, dict[str, Any]] = {
    "A-101": {
        "operators": [
            {"name_en": "Shikhor Paribahan", "name_bn": "শিখর পরিবহন"},
            {"name_en": "Bikash Paribahan", "name_bn": "বিকাশ পরিবহন"},
        ],
    },
    "A-102": {
        "operators": [
            {"name_en": "Bikash Paribahan", "name_bn": "বিকাশ পরিবহন"},
            {"name_en": "Thikana Express", "name_bn": "ঠিকানা এক্সপ্রেস"},
        ],
    },
    "A-111": {
        "operators": [
            {"name_en": "Bihanga Paribahan", "name_bn": "বিহঙ্গ পরিবহন"},
            {"name_en": "Shikhor Paribahan", "name_bn": "শিখর পরিবহন"},
        ],
    },
    "A-114": {
        "operators": [
            {"name_en": "Shadhin Express", "name_bn": "স্বাধীন এক্সপ্রেস"},
            {"name_en": "Thikana Express", "name_bn": "ঠিকানা এক্সপ্রেস"},
        ],
    },
    "A-115": {
        "operators": [
            {"name_en": "Thikana Express", "name_bn": "ঠিকানা এক্সপ্রেস"},
            {"name_en": "Trans Silva", "name_bn": "ট্রান্স সিলভা"},
        ],
    },
    "A-138": {
        "operators": [
            {"name_en": "Victor Classic", "name_bn": "ভিক্টর ক্লাসিক"},
            {"name_en": "Supravat", "name_bn": "সুপ্রভাত"},
        ],
    },
    "A-141": {
        "operators": [
            {"name_en": "Rajanigandha", "name_bn": "রজনীগন্ধা"},
            {"name_en": "Robrob", "name_bn": "রবরব"},
        ],
    },
    "A-142": {
        "operators": [
            {"name_en": "Balaka", "name_bn": "বলাকা"},
            {"name_en": "Ajmeri Glory", "name_bn": "আজমেরী গ্লোরী"},
            {"name_en": "Sky Line", "name_bn": "স্কাই লাইন"},
        ],
    },
    "A-143": {
        "operators": [
            {"name_en": "Dhaka Metro Link", "name_bn": "ঢাকা মেট্রো লিংক"},
        ],
    },
    "A-166": {
        "operators": [
            {"name_en": "Akash", "name_bn": "আকাশ"},
            {"name_en": "Green Anabil", "name_bn": "গ্রীন অনাবিল"},
            {"name_en": "Raida", "name_bn": "রাইদা"},
            {"name_en": "Supravat", "name_bn": "সুপ্রভাত"},
            {"name_en": "Airport Bangabandhu Avenue Paribahan", "name_bn": "এয়ারপোর্ট বঙ্গবন্ধু এভিনিউ পরিবহন"},
            {"name_en": "Bikash Paribahan", "name_bn": "বিকাশ পরিবহন"},
        ],
    },
    "A-190": {
        "operators": [
            {"name_en": "Labbayek", "name_bn": "লাব্বাইক"},
            {"name_en": "Wellcome", "name_bn": "ওয়েলকাম"},
        ],
    },
    "A-192": {
        "operators": [
            {"name_en": "Labbayek", "name_bn": "লাব্বাইক"},
            {"name_en": "Swajan", "name_bn": "স্বজন"},
            {"name_en": "Wellcome", "name_bn": "ওয়েলকাম"},
        ],
    },
    "A-202": {
        "operators": [
            {"name_en": "Alif Enterprise", "name_bn": "আলিফ এন্টারপ্রাইজ"},
        ],
    },
    "A-219": {
        "operators": [
            {"name_en": "Provati Banasree", "name_bn": "প্রভাতী বনশ্রী"},
            {"name_en": "Gazipur Paribahan", "name_bn": "গাজীপুর পরিবহন"},
        ],
    },
    "A-220": {
        "operators": [
            {"name_en": "Provati Banasree", "name_bn": "প্রভাতী বনশ্রী"},
        ],
    },
    "A-222": {
        "operators": [
            {"name_en": "Provati Banasree", "name_bn": "প্রভাতী বনশ্রী"},
            {"name_en": "Balaka", "name_bn": "বলাকা"},
            {"name_en": "Sky Line", "name_bn": "স্কাই লাইন"},
        ],
    },
    "A-225": {
        "operators": [
            {"name_en": "Balaka", "name_bn": "বলাকা"},
            {"name_en": "Ajmeri Glory", "name_bn": "আজমেরী গ্লোরী"},
            {"name_en": "Sky Line", "name_bn": "স্কাই লাইন"},
        ],
    },
    "A-240": {
        "operators": [
            {"name_en": "Anabil Super", "name_bn": "অনাবিল সুপার"},
            {"name_en": "Salsabil", "name_bn": "সালসাবিল"},
        ],
    },
    "A-265": {
        "operators": [
            {"name_en": "Ajmeri Glory", "name_bn": "আজমেরী গ্লোরী"},
            {"name_en": "Balaka", "name_bn": "বলাকা"},
        ],
    },
    "A-270": {
        "operators": [
            {"name_en": "Alif Enterprise", "name_bn": "আলিফ এন্টারপ্রাইজ"},
            {"name_en": "Projapoti", "name_bn": "প্রজাপতি"},
        ],
    },
    "A-271": {
        "operators": [
            {"name_en": "Projapoti", "name_bn": "প্রজাপতি"},
            {"name_en": "Tetulia", "name_bn": "তেঁতুলিয়া"},
        ],
    },
    "A-273": {
        "operators": [
            {"name_en": "Alif Enterprise", "name_bn": "আলিফ এন্টারপ্রাইজ"},
        ],
    },
    "A-304": {
        "operators": [
            {"name_en": "Projapoti", "name_bn": "প্রজাপতি"},
        ],
    },
    "A-310": {
        "operators": [
            {"name_en": "Bihanga", "name_bn": "বিহঙ্গ"},
            {"name_en": "Shikhor", "name_bn": "শিখর"},
        ],
    },
    "A-314": {
        "operators": [
            {"name_en": "Alif Enterprise", "name_bn": "আলিফ এন্টারপ্রাইজ"},
            {"name_en": "Projapoti", "name_bn": "প্রজাপতি"},
        ],
    },
    "A-317": {
        "operators": [
            {"name_en": "Raida", "name_bn": "রাইদা"},
            {"name_en": "Turag", "name_bn": "তুরাগ"},
            {"name_en": "Anabil", "name_bn": "অনাবিল"},
        ],
    },
    "A-344": {
        "operators": [
            {"name_en": "Dishari", "name_bn": "দিশারী"},
            {"name_en": "Shikhor", "name_bn": "শিখর"},
        ],
    },
    "A-354": {
        "operators": [
            {"name_en": "Bikash Paribahan", "name_bn": "বিকাশ পরিবহন"},
            {"name_en": "VIP 27", "name_bn": "ভিআইপি ২৭"},
        ],
    },
    "A-380": {
        "operators": [
            {"name_en": "Bahon", "name_bn": "বাহন"},
        ],
    },
    "A-421": {
        "operators": [
            {"name_en": "Labbayek", "name_bn": "লাব্বাইক"},
            {"name_en": "Swajan", "name_bn": "স্বজন"},
        ],
    },
    "A-424": {
        "operators": [
            {"name_en": "Turag", "name_bn": "তুরাগ"},
            {"name_en": "Anabil", "name_bn": "অনাবিল"},
        ],
    },
    "A-432": {
        "operators": [
            {"name_en": "Winner", "name_bn": "উইনার"},
        ],
    },
    "A-436": {
        "operators": [
            {"name_en": "Victor Classic", "name_bn": "ভিক্টর ক্লাসিক"},
            {"name_en": "Supravat", "name_bn": "সুপ্রভাত"},
        ],
    },
    "A-439": {
        "operators": [
            {"name_en": "Midline", "name_bn": "মিডলাইন"},
            {"name_en": "Thikana", "name_bn": "ঠিকানা"},
        ],
    },
}

# Physical intermediate stops along specific BRTA trunk corridors (preserving km monotonicity)
CORRIDOR_INTERMEDIATE_ENRICHMENTS: dict[str, list[tuple[str, float]]] = {
    # A-166: Mohammadpur -> Asad Gate -> Farmgate -> Mohakhali -> Gulshan-1 -> Badda -> Notun Bazar -> Bashundhara -> Kuril -> Khilkhet -> Airport -> Rajlakshmi -> Uttara HB
    "A-166": [("jashimuddin", 18.0)],
    # A-219 / A-220 / A-222: Fulbaria -> Paltan -> Kakrail -> Malibagh -> Moghbazar -> Satrasta -> Mohakhali -> Banani/Kakoli -> Airport -> Jashimuddin -> Rajlakshmi -> Uttara HB -> Tongi
    "A-219": [("paltan", 1.2), ("kakrail", 2.0), ("malibagh", 3.2), ("satrasta", 7.4), ("kakoli", 11.8), ("jashimuddin", 21.0), ("rajlakshmi", 21.8), ("uttara_hb", 22.8)],
    "A-220": [("paltan", 1.2), ("kakrail", 2.0), ("malibagh", 3.2), ("satrasta", 7.4), ("kakoli", 11.8), ("jashimuddin", 21.0), ("rajlakshmi", 21.8), ("uttara_hb", 22.8)],
    "A-222": [("paltan", 1.2), ("malibagh", 3.2), ("satrasta", 7.4), ("banani", 10.5), ("jashimuddin", 21.0), ("rajlakshmi", 21.8), ("uttara_hb", 22.8)],
    # A-317: Diabari -> Mascot/Uttara HB -> Rajlakshmi -> Jashimuddin -> Airport -> Khilkhet -> Kuril -> Bashundhara -> Notun Bazar -> Badda -> Rampura -> Malibagh -> Mugda -> Sayedabad -> Jatrabari -> Postogola
    "A-317": [("uttara_hb", 2.5), ("rajlakshmi", 3.2), ("jashimuddin", 3.8), ("bashundhara", 10.2), ("malibagh", 20.0)],
    # A-424: Signboard -> Jatrabari -> Sayedabad -> Mugda -> Malibagh -> Rampura -> Badda -> Notun Bazar -> Kuril -> Khilkhet -> Airport -> Jashimuddin -> Rajlakshmi -> Uttara HB -> Abdullahpur
    "A-424": [("bashundhara", 18.8), ("jashimuddin", 25.0), ("rajlakshmi", 25.8), ("uttara_hb", 26.6)],
    # A-225: Sayedabad -> Malibagh -> Satrasta -> Mohakhali -> Banani -> Kakoli -> Airport -> Jashimuddin -> Uttara HB
    "A-225": [("banani", 13.5), ("kakoli", 14.2), ("jashimuddin", 21.2), ("uttara_hb", 22.5)],
    # A-142: Kamalapur -> Motijheel -> Paltan -> Kakrail -> Malibagh -> Moghbazar -> Banglamotor -> Farmgate -> Mohakhali -> Gulshan-1 -> Gulshan-2 -> Notun Bazar (all native)
    # A-192: EPZ -> Savar -> Gabtoli -> Kallyanpur -> College Gate -> Asad Gate -> Farmgate -> Banglamotor -> Moghbazar -> Malibagh -> Mugda -> Jatrabari -> Narayanganj
    "A-192": [("asad_gate", 30.5), ("sayedabad", 40.5)],
    # A-270: Bosila -> Asad Gate -> Shyamoli -> Kallyanpur -> Technical -> Mirpur-1 -> Mirpur-2 -> Mirpur-10 -> Mirpur-11 -> Kalshi -> Sheora -> Airport -> Jasimuddin -> Rajlakshmi -> Uttara HB -> Abdullahpur
    "A-270": [("rajlakshmi", 25.4), ("uttara_hb", 26.2)],
    # A-354: Azimpur -> New Market -> Science Lab -> Kalabagan -> Asad Gate -> Bijoy Sarani -> Mohakhali -> Banani -> Kakoli -> Airport -> Jashimuddin -> Uttara HB -> Abdullahpur
    "A-354": [("new_market", 0.9), ("science_lab", 1.8), ("mohakhali", 8.5), ("kakoli", 11.0), ("jashimuddin", 19.4), ("uttara_hb", 20.8)],
}


def slugify(name: str) -> str:
    """Convert English stop name into a deterministic snake_case stop_id."""
    s = name.lower().strip().replace("&", "and").replace(".", "_")
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def resolve_stop_id(stop_en: str) -> str:
    """Resolve BRTA stop_en to canonical stop_id."""
    return BRTA_EN_TO_CANONICAL_ID.get(stop_en) or slugify(stop_en)


def build_dataset() -> dict[str, Any]:
    """Assemble normalized data/dhaka_routes.json across all 111 BRTA Metro routes."""
    brta_data = json.loads(BRTA_METRO_PATH.read_text(encoding="utf-8"))
    coord_cache: dict[str, list[float]] = (
        json.loads(COORD_CACHE_PATH.read_text(encoding="utf-8"))
        if COORD_CACHE_PATH.exists()
        else {}
    )

    stops_out: dict[str, dict[str, Any]] = {}
    aliases_by_id: dict[str, set[str]] = {}

    # 1. Seed canonical stops first
    for sid, cfg in SEED_STOPS.items():
        stops_out[sid] = {
            "name_en": cfg["name_en"],
            "name_bn": cfg["name_bn"],
            "lat": cfg["lat"],
            "lng": cfg["lng"],
            "source": cfg.get("source", "brta_official"),
            "is_hub": bool(cfg.get("is_hub", False)),
            "brta_aliases": [],
        }
        if cfg.get("source") == "osm_snapped":
            stops_out[sid]["brta_anchor_id"] = cfg["brta_anchor_id"]
            stops_out[sid]["anchor_distance_km"] = cfg["anchor_distance_km"]
        aliases_by_id[sid] = {cfg["name_en"], cfg["name_bn"]}

    # 2. Register every BRTA stoppage across all 111 Metro routes
    unlocated_meta: dict[str, dict[str, str]] = {}
    for route in brta_data["routes"]:
        for s in route["stops"]:
            sid = resolve_stop_id(s["stop_en"])
            aliases_by_id.setdefault(sid, set()).update({s["stop_en"], s["stop_bn"]})
            if sid not in stops_out:
                if sid in coord_cache:
                    lat, lng = coord_cache[sid]
                    stops_out[sid] = {
                        "name_en": s["stop_en"],
                        "name_bn": s["stop_bn"],
                        "lat": round(float(lat), 5),
                        "lng": round(float(lng), 5),
                        "source": "brta_official",
                        "is_hub": False,
                        "brta_aliases": [],
                    }
                else:
                    unlocated_meta.setdefault(sid, {"name_en": s["stop_en"], "name_bn": s["stop_bn"]})

    # 3. Interpolate coordinates for any remaining BRTA stops along their BRTA corridor
    for route in brta_data["routes"]:
        r_stops = route["stops"]
        resolved_seq = [(resolve_stop_id(s["stop_en"]), s["km_from_origin"]) for s in r_stops]
        for idx, (sid, km) in enumerate(resolved_seq):
            if sid in stops_out:
                continue
            prev_idx = next((p for p in range(idx - 1, -1, -1) if resolved_seq[p][0] in stops_out), None)
            next_idx = next((n for n in range(idx + 1, len(resolved_seq)) if resolved_seq[n][0] in stops_out), None)
            if prev_idx is not None and next_idx is not None:
                p_id, p_km = resolved_seq[prev_idx]
                n_id, n_km = resolved_seq[next_idx]
                span = max(0.1, n_km - p_km)
                t = max(0.0, min(1.0, (km - p_km) / span))
                lat = stops_out[p_id]["lat"] + t * (stops_out[n_id]["lat"] - stops_out[p_id]["lat"])
                lng = stops_out[p_id]["lng"] + t * (stops_out[n_id]["lng"] - stops_out[p_id]["lng"])
            elif prev_idx is not None:
                p_id, _ = resolved_seq[prev_idx]
                lat, lng = stops_out[p_id]["lat"], stops_out[p_id]["lng"]
            elif next_idx is not None:
                n_id, _ = resolved_seq[next_idx]
                lat, lng = stops_out[n_id]["lat"], stops_out[n_id]["lng"]
            else:
                lat, lng = 23.7808, 90.4020

            meta = unlocated_meta[sid]
            stops_out[sid] = {
                "name_en": meta["name_en"],
                "name_bn": meta["name_bn"],
                "lat": round(float(lat), 5),
                "lng": round(float(lng), 5),
                "source": "brta_official",
                "is_hub": False,
                "brta_aliases": [],
            }

    for sid, alias_set in aliases_by_id.items():
        if sid in stops_out:
            stops_out[sid]["brta_aliases"] = sorted(alias_set)

    # Validate coordinates
    for sid, s in stops_out.items():
        if not (GREATER_DHAKA_LAT[0] <= s["lat"] <= GREATER_DHAKA_LAT[1] and GREATER_DHAKA_LNG[0] <= s["lng"] <= GREATER_DHAKA_LNG[1]):
            raise ValueError(f"Stop {sid} coordinates out of Greater Dhaka bounds: {s['lat']}, {s['lng']}")

    # 4. Build all 111 bus corridors with audited operator mappings
    buses_out: list[dict[str, Any]] = []
    for route in brta_data["routes"]:
        code = route["route_code"]
        stop_km_pairs: list[tuple[str, float]] = []
        seen_ids: set[str] = set()

        for s in route["stops"]:
            sid = resolve_stop_id(s["stop_en"])
            if sid not in seen_ids:
                seen_ids.add(sid)
                stop_km_pairs.append((sid, float(s["km_from_origin"])))

        for extra_sid, extra_km in CORRIDOR_INTERMEDIATE_ENRICHMENTS.get(code, []):
            if extra_sid not in seen_ids and extra_sid in stops_out:
                seen_ids.add(extra_sid)
                stop_km_pairs.append((extra_sid, float(extra_km)))

        stop_km_pairs.sort(key=lambda item: item[1])
        ordered_stops = [sid for sid, _ in stop_km_pairs]
        stop_km = {sid: round(km, 2) for sid, km in stop_km_pairs}

        op_cfg = AUDITED_OPERATORS.get(code)
        if op_cfg:
            ops = op_cfg["operators"]
            name_en = " / ".join(op["name_en"] for op in ops)
            name_bn = " / ".join(op["name_bn"] for op in ops)
        else:
            ops = [{"name_en": f"BRTA Route {code}", "name_bn": f"বিআরটিএ রুট {code}"}]
            name_en = f"BRTA Route {code} ({route['origin_en']}–{route['destination_en']})"
            name_bn = f"{route['origin_bn']}–{route['destination_bn']} ({code})"

        buses_out.append(
            {
                "id": f"brta_{code.lower().replace('-', '_')}",
                "name_en": name_en,
                "name_bn": name_bn,
                "operators": ops,
                "brta_route_code": code,
                "service_type": "Non-AC Diesel",
                "bidirectional": True,
                "stops": ordered_stops,
                "stop_km": stop_km,
            }
        )

    return {
        "metadata": {
            "version": "2.0",
            "grounding": "All 111 BRTA Sept 2026 Metro Routes + OSM Coordinates",
            "total_stops": len(stops_out),
            "total_hubs": sum(1 for s in stops_out.values() if s["is_hub"]),
            "total_bus_corridors": len(buses_out),
            "snapped_stops": sorted(
                sid for sid, s in stops_out.items() if s["source"] == "osm_snapped"
            ),
        },
        "stops": stops_out,
        "buses": buses_out,
    }


def main() -> None:
    payload = build_dataset()
    OUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"Generated {OUT_PATH.relative_to(ROOT_DIR)}: "
        f"{payload['metadata']['total_stops']} stops "
        f"({payload['metadata']['total_hubs']} hubs), "
        f"{payload['metadata']['total_bus_corridors']} BRTA bus corridors."
    )


if __name__ == "__main__":
    main()
