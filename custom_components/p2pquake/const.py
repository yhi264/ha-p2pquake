"""P2P地震情報 統合の定数。"""

DOMAIN = "p2pquake"

WS_URL = "wss://api.p2pquake.net/v2/ws"
HISTORY_URL = "https://api.p2pquake.net/v2/history"
SANDBOX_WS_URL = "wss://api-realtime-sandbox.p2pquake.net/v2/ws"
SANDBOX_HISTORY_URL = "https://api-v2-sandbox.p2pquake.net/v2/history"
JMA_TSUNAMI_URL = "https://api.p2pquake.net/v2/jma/tsunami"
SANDBOX_JMA_TSUNAMI_URL = "https://api-v2-sandbox.p2pquake.net/v2/jma/tsunami"
GSI_REVERSE_URL = "https://mreversegeocoder.gsi.go.jp/reverse-geocoder/LonLatToAddress"
GSI_TIMEOUT = 10  # seconds
TSUNAMI_FETCH_MIN_INTERVAL = 60  # /jma allows 10 requests/min

EVENT_MESSAGE = "p2pquake_message"
SIGNAL_UPDATE = "p2pquake_update_{}"
SIGNAL_STATUS = "p2pquake_status_{}"
SIGNAL_GEO = "p2pquake_geo_{}"

CONF_SANDBOX = "sandbox"
SUBENTRY_PLACE = "place"
CONF_ZONE = "zone"
CONF_AREAS = "areas"
CONF_PREFS = "prefs"
SIGNAL_PLACE = "p2pquake_place_{}_{}"
DATA_EEW_AREAS = "p2pquake_eew_areas"
DATA_QUAKE_KEYS = "p2pquake_quake_keys"
DATA_CITY_AREAS = "p2pquake_city_areas"
CONF_MAP_HOURS = "map_hours"
DEFAULT_MAP_HOURS = 24

EEW_ACTIVE_SECONDS = 180
LAST_RECEIVED_MIN_INTERVAL = 60  # seconds between last_received writes
SCALE_KEYS = {-1: "unknown", 0: "0", 10: "1", 20: "2", 30: "3", 40: "4", 45: "5_lower", 50: "5_upper", 55: "6_lower", 60: "6_upper", 70: "7"}
PREDICTED_OPTIONS = ["none", "unknown", "0", "1", "2", "3", "4", "5_lower", "5_upper", "6_lower", "6_upper", "7"]
QUAKE_KEYS_MAX = 200
BACKFILL_CODES = (551, 552, 554, 556, 9611)
SEEN_IDS_MAX = 1000
POINTS_MAX = 100
USERQUAKE_AREAS_MAX = 50

# Seismic intensity codes -> Japanese (P2P API v2 spec)
SCALE_TEXT: dict[int, str] = {
    -1: "不明",
    0: "震度0",
    10: "震度1",
    20: "震度2",
    30: "震度3",
    40: "震度4",
    45: "震度5弱",
    46: "震度5弱以上（推定）",
    50: "震度5強",
    55: "震度6弱",
    60: "震度6強",
    70: "震度7",
}

ISSUE_TYPE_TEXT = {
    "ScalePrompt": "震度速報",
    "Destination": "震源に関する情報",
    "ScaleAndDestination": "震度・震源に関する情報",
    "DetailScale": "各地の震度に関する情報",
    "Foreign": "遠地地震に関する情報",
    "Other": "その他の情報",
}

DOMESTIC_TSUNAMI_TEXT = {
    "None": "なし",
    "Unknown": "不明",
    "Checking": "調査中",
    "NonEffective": "若干の海面変動が予想されるが、被害の心配なし",
    "Watch": "津波注意報",
    "Warning": "津波予報(種類不明)",
}

FOREIGN_TSUNAMI_TEXT = {
    "None": "なし",
    "Unknown": "不明",
    "Checking": "調査中",
    "NonEffectiveNearby": "震源の近傍で小さな津波の可能性があるが、被害の心配なし",
    "WarningNearby": "震源の近傍で津波の可能性がある",
    "WarningPacific": "太平洋で津波の可能性がある",
    "WarningPacificWide": "太平洋の広域で津波の可能性がある",
    "WarningIndian": "インド洋で津波の可能性がある",
    "WarningIndianWide": "インド洋の広域で津波の可能性がある",
    "Potential": "一般にこの規模では津波の可能性がある",
}

TSUNAMI_GRADE_TEXT = {
    "MajorWarning": "大津波警報",
    "Warning": "津波警報",
    "Watch": "津波注意報",
    "Unknown": "不明",
}

# Tsunami levels in order of severity (index = rank)
TSUNAMI_LEVELS = ("none", "undetermined", "watch", "warning", "major_warning")
TSUNAMI_GRADE_LEVEL = {
    "MajorWarning": "major_warning",
    "Warning": "warning",
    "Watch": "watch",
    "Unknown": "undetermined",
}
TSUNAMI_LEVEL_TEXT = {
    "none": "なし",
    "undetermined": "種類不明",
    "watch": "津波注意報",
    "warning": "津波警報",
    "major_warning": "大津波警報",
}

EEW_KIND_TEXT = {
    "10": "緊急地震速報（警報） 主要動について、未到達と予測",
    "11": "緊急地震速報（警報） 主要動について、既に到達と予測",
    "19": "緊急地震速報（警報） 主要動の到達予想なし（PLUM法による予想）",
}
