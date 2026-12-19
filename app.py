# M&E-AI — MILITARY & ECONOMY AI
# Edukacyjny panel publicznych danych o państwach.
# Uruchom lokalnie: python app.py

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, urlencode, parse_qs
from urllib.request import urlopen, Request
from urllib.error import URLError, HTTPError
import json
import os
import csv
import io
import time
import sqlite3
import hashlib
import secrets
import hmac
import re
import ipaddress
import base64
import xml.etree.ElementTree as ET
from http.cookies import SimpleCookie
from concurrent.futures import ThreadPoolExecutor

COUNTRY_NAMES_PL = {
    "PL": "Polska", "US": "Stany Zjednoczone", "GB": "Wielka Brytania",
    "FR": "Francja", "DE": "Niemcy", "JP": "Japonia", "CA": "Kanada",
    "AU": "Australia", "IT": "Włochy", "ES": "Hiszpania", "BR": "Brazylia",
    "IN": "Indie", "KR": "Korea Południowa", "TR": "Turcja", "NO": "Norwegia",
    "SE": "Szwecja", "UA": "Ukraina", "RU": "Rosja", "CN": "Chiny",
    "AR": "Argentyna", "MX": "Meksyk", "NL": "Niderlandy", "BE": "Belgia",
    "CH": "Szwajcaria", "AT": "Austria", "CZ": "Czechy", "SK": "Słowacja",
    "HU": "Węgry", "RO": "Rumunia", "BG": "Bułgaria", "GR": "Grecja",
    "PT": "Portugalia", "FI": "Finlandia", "DK": "Dania", "IE": "Irlandia",
    "IS": "Islandia", "IL": "Izrael", "SA": "Arabia Saudyjska", "EG": "Egipt",
    "ZA": "Republika Południowej Afryki", "NZ": "Nowa Zelandia"
}

INDICATORS = {
    # Dane ogólne i obronne — tylko zagregowane wskaźniki publiczne.
    "population": "SP.POP.TOTL",
    "gdp": "NY.GDP.MKTP.CD",
    "defense_share": "MS.MIL.XPND.GD.ZS",
    "military_expenditure": "MS.MIL.XPND.CD",
    "personnel": "MS.MIL.TOTL.P1",
    "land_area": "AG.LND.TOTL.K2",
    # Gospodarka — World Development Indicators.
    "gdp_growth": "NY.GDP.MKTP.KD.ZG",
    "gdp_per_capita": "NY.GDP.PCAP.CD",
    "inflation": "FP.CPI.TOTL.ZG",
    "unemployment": "SL.UEM.TOTL.ZS",
    "exports": "NE.EXP.GNFS.CD",
    "imports": "NE.IMP.GNFS.CD",
    "exports_pct": "NE.EXP.GNFS.ZS",
    "imports_pct": "NE.IMP.GNFS.ZS",
    "fdi": "BX.KLT.DINV.CD.WD",
    "government_debt": "GC.DOD.TOTL.GD.ZS",
    "agriculture": "NV.AGR.TOTL.ZS",
    "industry": "NV.IND.TOTL.ZS",
    "services": "NV.SRV.TOTL.ZS",
    "exchange_rate": "PA.NUS.FCRF",
    "reserves": "FI.RES.TOTL.CD",
    "population_growth": "SP.POP.GROW",
    "urban_population": "SP.URB.TOTL.IN.ZS",
}

ECONOMY_LABELS = {
    "gdp_growth": ("Wzrost PKB", "% rocznie", "percent"),
    "gdp_per_capita": ("PKB na mieszkańca", "USD na osobę", "money"),
    "inflation": ("Inflacja CPI", "% rocznie", "percent"),
    "unemployment": ("Bezrobocie", "% siły roboczej", "percent"),
    "exports": ("Eksport towarów i usług", "USD", "money"),
    "imports": ("Import towarów i usług", "USD", "money"),
    "exports_pct": ("Eksport względem PKB", "% PKB", "percent"),
    "imports_pct": ("Import względem PKB", "% PKB", "percent"),
    "fdi": ("Bezpośrednie inwestycje zagraniczne", "USD", "money"),
    "government_debt": ("Dług publiczny", "% PKB", "percent"),
    "agriculture": ("Rolnictwo — udział w PKB", "% PKB", "percent"),
    "industry": ("Przemysł — udział w PKB", "% PKB", "percent"),
    "services": ("Usługi — udział w PKB", "% PKB", "percent"),
    "exchange_rate": ("Kurs walutowy", "jednostek waluty za 1 USD", "number"),
    "reserves": ("Rezerwy międzynarodowe", "USD", "money"),
    "population_growth": ("Przyrost ludności", "% rocznie", "percent"),
    "urban_population": ("Ludność miejska", "% ludności", "percent"),
}


COUNTRY_LIST_CACHE = None
COUNTRY_LIST_CACHE_AT = 0
COUNTRY_DATA_CACHE = {}
INDICATOR_VALUE_CACHE = {}
INDICATOR_FETCH_ERRORS = {}
DATA_POOL = ThreadPoolExecutor(max_workers=6)


def fetch_json(url, timeout=12):
    request = Request(url, headers={
        "User-Agent": "M&E-AI educational public-data app/1.0",
        "Accept": "application/json,text/plain,*/*",
    })
    with urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def get_countries():
    """Pobiera listę państw. Przy awarii API zachowuje ostatnią dobrą listę."""
    global COUNTRY_LIST_CACHE, COUNTRY_LIST_CACHE_AT
    if COUNTRY_LIST_CACHE is not None and time.time() - COUNTRY_LIST_CACHE_AT < 3600:
        return COUNTRY_LIST_CACHE

    url = "https://api.worldbank.org/v2/country?" + urlencode({"format": "json", "per_page": 400})
    try:
        payload = fetch_json(url, timeout=18)
        rows = payload[1] if isinstance(payload, list) and len(payload) > 1 and payload[1] else []
        countries = []
        for item in rows:
            code = item.get("iso2Code", "")
            region = (item.get("region") or {}).get("value", "")
            if len(code) == 2 and region != "Aggregates":
                countries.append({
                    "code": code,
                    "iso3": item.get("id", ""),
                    "name": COUNTRY_NAMES_PL.get(code, item.get("name", code)),
                    "capital": item.get("capitalCity") or "Brak danych",
                    "region": region or "Brak danych",
                    "income_level": (item.get("incomeLevel") or {}).get("value", "Brak danych"),
                })
        if countries:
            COUNTRY_LIST_CACHE = sorted(countries, key=lambda row: row["name"].casefold())
            COUNTRY_LIST_CACHE_AT = time.time()
            return COUNTRY_LIST_CACHE
    except (URLError, HTTPError, TimeoutError, ValueError, TypeError, OSError):
        pass

    # W razie krótkiej awarii nie usuwamy listy, która wcześniej działała.
    return COUNTRY_LIST_CACHE or []


def latest_value(country_code, indicator):
    """Zwraca najnowszą obserwację, ponawia błędy sieci i zachowuje ostatni dobry wynik."""
    key = (country_code.upper(), indicator)
    now = time.time()
    cached = INDICATOR_VALUE_CACHE.get(key)
    if cached is not None:
        # Potwierdzony brak obserwacji też jest buforowany, aby nie pytać
        # API bez końca o wskaźniki, których dla danego kraju nie publikuje.
        cache_ttl = 6 * 3600 if cached[1] is not None else 12 * 3600
        if now - cached[0] < cache_ttl:
            return cached[1]

    base = f"https://api.worldbank.org/v2/country/{country_code}/indicator/{indicator}?"
    urls = [
        base + urlencode({"format": "json", "mrnev": 1, "per_page": 100}),
        base + urlencode({"format": "json", "per_page": 1000}),
    ]
    last_error = None
    for attempt in range(2):
        try:
            # Najpierw lekka odpowiedź z najnowszymi niepustymi obserwacjami.
            payload = fetch_json(urls[0], timeout=12)
            rows = payload[1] if isinstance(payload, list) and len(payload) > 1 and payload[1] else []
            available = [row for row in rows if row.get("value") is not None]
            if not available:
                payload = fetch_json(urls[1], timeout=12)
                rows = payload[1] if isinstance(payload, list) and len(payload) > 1 and payload[1] else []
                available = [row for row in rows if row.get("value") is not None]
            if available:
                row = max(available, key=lambda item: int(item.get("date") or 0))
                result = {"value": row["value"], "year": row.get("date", ""), "source": "World Bank"}
                INDICATOR_VALUE_CACHE[key] = (time.time(), result)
                INDICATOR_FETCH_ERRORS.pop(key, None)
                return result
            # Prawidłowa odpowiedź bez obserwacji to brak danych, nie błąd sieci.
            INDICATOR_FETCH_ERRORS.pop(key, None)
            INDICATOR_VALUE_CACHE[key] = (time.time(), None)
            return None
        except (URLError, HTTPError, TimeoutError, ValueError, TypeError, OSError) as exc:
            last_error = exc
            if attempt < 1:
                time.sleep(0.3)

    INDICATOR_FETCH_ERRORS[key] = str(last_error or "API unavailable")
    # Stara, wcześniej potwierdzona wartość jest lepsza niż puste pole.
    return cached[1] if cached else None


def owid_latest(slug, iso3, metric_hint):
    """Pobiera ostatnią obserwację z otwartego CSV Our World in Data."""
    cached = OWID_DATA_CACHE.get(slug)
    if cached and time.time() - cached[0] < 12 * 3600:
        return cached[1].get(iso3)

    url = f"https://ourworldindata.org/grapher/{slug}.csv?v=1&csvType=full&useColumnShortNames=false"
    request = Request(url, headers={
        "User-Agent": "M&E-AI educational public-data app/1.0",
        "Accept": "text/csv,text/plain,*/*",
    })
    with urlopen(request, timeout=20) as response:
        content = response.read().decode("utf-8-sig", errors="replace")

    reader = csv.DictReader(io.StringIO(content))
    fields = reader.fieldnames or []
    code_field = next((f for f in fields if f.casefold() == "code"), None)
    year_field = next((f for f in fields if f.casefold() == "year"), None)
    if not code_field or not year_field:
        raise ValueError(f"Nieoczekiwany format danych OWID: {slug}")

    hints = [h.casefold() for h in metric_hint]
    value_field = next((f for f in fields if all(h in f.casefold() for h in hints)), None)
    if not value_field:
        candidates = [f for f in fields if f not in ("Entity", code_field, year_field)]
        value_field = candidates[0] if len(candidates) == 1 else None
    if not value_field:
        raise ValueError(f"Nie znaleziono kolumny wartości w danych OWID: {slug}")

    latest = {}
    for row in reader:
        code = (row.get(code_field) or "").upper()
        if not code:
            continue
        try:
            year = int(float(row.get(year_field) or ""))
            value = float(row.get(value_field) or "")
        except (ValueError, TypeError):
            continue
        old = latest.get(code)
        if old is None or year > int(old["year"]):
            latest[code] = {"value": value, "year": str(year), "source": "Our World in Data"}
    OWID_DATA_CACHE[slug] = (time.time(), latest)
    return latest.get(iso3)



def country_data(code):
    code = code.upper()
    cached = COUNTRY_DATA_CACHE.get(code)
    if cached:
        cached_age = time.time() - cached[0]
        # Pełne odpowiedzi można trzymać dłużej; odpowiedzi z błędami sieci
        # są odświeżane szybciej, aby brakujące pola same się uzupełniły.
        cache_ttl = 600 if cached[1].get("data_quality", {}).get("fetch_errors") else 21600
        if cached_age < cache_ttl:
            return cached[1]

    country = next((item for item in get_countries() if item["code"] == code), None)
    if country is None:
        return None

    # Wskaźniki pobieramy równolegle. Poprzednia wersja odpytując API
    # sekwencyjnie potrafiła długo czekać i kończyć się pustym ekranem.
    # Jeden współdzielony, ograniczony pulą workerów executor zapobiega
    # lawinie równoległych zapytań, gdy użytkownik porównuje dwa państwa.
    pairs = list(DATA_POOL.map(lambda pair: (pair[0], latest_value(code, pair[1])), INDICATORS.items()))
    raw = dict(pairs)

    # Populacja: gdy World Bank nie zwróci obserwacji, użyj niezależnego
    # zbioru Our World in Data opartego m.in. na ONZ World Population Prospects.
    # Dzięki temu pole populacji nie pozostaje puste tylko dlatego, że
    # pojedynczy wskaźnik World Bank jest chwilowo niedostępny.
    if not raw.get("population") and country.get("iso3"):
        try:
            population_fallback = owid_latest("population", country["iso3"], ("population",))
            if population_fallback:
                population_fallback["source"] = "Our World in Data / ONZ"
                raw["population"] = population_fallback
        except Exception:
            pass

    # Wydatki: World Bank/SIPRI, a gdy API WB nie odpowie — otwarty eksport OWID/SIPRI.
    spending_source = "World Bank / SIPRI"
    if not raw.get("military_expenditure") and country.get("iso3"):
        try:
            fallback = owid_latest("military-spending-sipri", country["iso3"], ("military expenditure", "current us"))
            if fallback:
                raw["military_expenditure"] = fallback
                spending_source = "Our World in Data / SIPRI"
        except Exception:
            pass

    # Udział wydatków w PKB: niezależna seria SIPRI/OWID jako awaryjne źródło.
    defense_share_source = "World Bank / SIPRI"
    if not raw.get("defense_share") and country.get("iso3"):
        try:
            fallback = owid_latest("military-spending-as-a-share-of-gdp-sipri", country["iso3"], ("gdp",))
            if fallback:
                raw["defense_share"] = fallback
                defense_share_source = "Our World in Data / SIPRI"
        except Exception:
            pass

    # Porównujemy dwie jawnie opisane serie personelu. Wybieramy nowszy rok,
    # ale w odpowiedzi zapisujemy, z którego zbioru pochodzi liczba.
    personnel_source = "World Bank / IISS"
    if country.get("iso3"):
        try:
            fallback = owid_latest("military-personnel", country["iso3"], ("military personnel",))
            current = raw.get("personnel")
            if fallback and (not current or int(fallback["year"]) > int(current["year"])):
                raw["personnel"] = fallback
                personnel_source = "Our World in Data / Correlates of War"
        except Exception:
            pass

    population = raw["population"]["value"] if raw.get("population") else None
    personnel = raw["personnel"]["value"] if raw.get("personnel") else None
    # Zakres wskaźnika zależy od wybranego zbioru: World Bank/IISS
    # uwzględnia także kwalifikowane formacje paramilitarne, a COW liczy
    # regularne jednostki wojskowe. Oba źródła wykluczają rezerwy.
    personnel_scope = (
        "active_regular" if personnel_source == "Our World in Data / Correlates of War"
        else "active_with_paramilitary"
    ) if raw.get("personnel") else None
    same_year = bool(raw.get("population") and raw.get("personnel") and raw["population"].get("year") == raw["personnel"].get("year"))
    personnel_per_1000 = personnel / population * 1000 if personnel is not None and population and same_year else None
    exports = raw["exports"]["value"] if raw.get("exports") else None
    imports = raw["imports"]["value"] if raw.get("imports") else None
    trade_balance = exports - imports if exports is not None and imports is not None else None

    result = {
        "code": code,
        "iso3": country.get("iso3", ""),
        "name": country["name"],
        "capital": country["capital"],
        "region": country["region"],
        "income_level": country["income_level"],
        "indicators": raw,
        "indicator_codes": INDICATORS,
        "population": raw.get("population"),
        "gdp": raw.get("gdp"),
        "defense_share": raw.get("defense_share"),
        "military_expenditure": raw.get("military_expenditure"),
        "personnel": raw.get("personnel"),
        "personnel_source": personnel_source,
        "personnel_scope": personnel_scope,
        "military_expenditure_source": spending_source,
        "defense_share_source": defense_share_source,
        "land_area": raw.get("land_area"),
        "personnel_per_1000": personnel_per_1000,
        "reported_spending": raw.get("military_expenditure")["value"] if raw.get("military_expenditure") else None,
        "trade_balance": trade_balance,
        "source": "World Bank — World Development Indicators",
        "source_url": "https://data.worldbank.org/",
    }
    available_count = sum(1 for key in INDICATORS if raw.get(key) is not None)
    fetch_errors = [key for key in INDICATORS if (code, INDICATORS[key]) in INDICATOR_FETCH_ERRORS]
    result["data_quality"] = {
        "available": available_count,
        "total": len(INDICATORS),
        "missing": [key for key in INDICATORS if raw.get(key) is None],
        "fetch_errors": fetch_errors,
        "partial": available_count < len(INDICATORS),
        "fetched_at": int(time.time()),
    }
    COUNTRY_DATA_CACHE[code] = (time.time(), result)
    return result


# --- Konta, sesje i historia (SQLite) ---
DB_PATH = os.environ.get("MAI_DB_PATH", "mai.sqlite3")
SESSION_DAYS = 30
# Bezpłatne źródła publiczne; nie wymagają kluczy API.
SEC_TICKERS_CACHE = None
SEC_TICKERS_CACHE_AT = 0
EXCHANGE_TICKERS_CACHE = None
EXCHANGE_TICKERS_CACHE_AT = 0
GLOBAL_TICKERS_CACHE = None
GLOBAL_TICKERS_CACHE_AT = 0
STOCK_SEARCH_CACHE = {}
STOCK_CHART_CACHE = {}
WEB_SEARCH_CACHE = {}
OWID_DATA_CACHE = {}


def db_connect():
    folder = os.path.dirname(os.path.abspath(DB_PATH))
    os.makedirs(folder, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db_connect() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            username TEXT PRIMARY KEY COLLATE NOCASE,
            salt TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            created_at INTEGER NOT NULL,
            avatar_data TEXT
        );
        CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY,
            username TEXT NOT NULL,
            expires_at INTEGER NOT NULL,
            FOREIGN KEY(username) REFERENCES users(username) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS search_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            category TEXT NOT NULL,
            query TEXT NOT NULL,
            created_at INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_history_user ON search_history(username, id DESC);
        CREATE TABLE IF NOT EXISTS simulations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            sim_type TEXT NOT NULL,
            title TEXT NOT NULL,
            parameters_json TEXT NOT NULL,
            result_json TEXT NOT NULL,
            created_at INTEGER NOT NULL,
            FOREIGN KEY(username) REFERENCES users(username) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_simulations_user ON simulations(username, id DESC);
        """)
        columns = {row[1] for row in conn.execute("PRAGMA table_info(users)")}
        for name, kind in (("avatar_data", "TEXT"),):
            if name not in columns:
                conn.execute(f"ALTER TABLE users ADD COLUMN {name} {kind}")


def password_digest(password, salt_hex):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), 310000).hex()


def create_session(handler, username):
    token = secrets.token_urlsafe(36)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    expires = int(time.time()) + SESSION_DAYS * 86400
    with db_connect() as conn:
        conn.execute("INSERT INTO sessions(token_hash, username, expires_at) VALUES(?,?,?)", (token_hash, username, expires))
    secure = "; Secure" if handler.headers.get("X-Forwarded-Proto", "").lower() == "https" else ""
    handler.response_cookie = f"mai_session={token}; HttpOnly; SameSite=Lax; Path=/; Max-Age={SESSION_DAYS*86400}{secure}"


def current_user(handler):
    cookie = SimpleCookie()
    try:
        cookie.load(handler.headers.get("Cookie", ""))
        morsel = cookie.get("mai_session")
        if not morsel:
            return None
        token_hash = hashlib.sha256(morsel.value.encode("utf-8")).hexdigest()
        with db_connect() as conn:
            row = conn.execute("SELECT username FROM sessions WHERE token_hash=? AND expires_at>?", (token_hash, int(time.time()))).fetchone()
            return row["username"] if row else None
    except (sqlite3.Error, ValueError):
        return None


def require_user(handler):
    user = current_user(handler)
    if not user:
        json_response(handler, {"error": "Zaloguj się, aby korzystać z tej funkcji."}, 401)
        return None
    return user


def save_history(username, category, query):
    query = str(query).strip()[:300]
    if not query:
        return
    with db_connect() as conn:
        conn.execute("INSERT INTO search_history(username, category, query, created_at) VALUES(?,?,?,?)",
                     (username, category[:30], query, int(time.time())))
        conn.execute("DELETE FROM search_history WHERE username=? AND id NOT IN (SELECT id FROM search_history WHERE username=? ORDER BY id DESC LIMIT 100)", (username, username))


def get_sec_tickers():
    """Katalog emitentów SEC — szeroka baza amerykańskich spółek publicznych."""
    global SEC_TICKERS_CACHE, SEC_TICKERS_CACHE_AT
    if SEC_TICKERS_CACHE is not None and time.time() - SEC_TICKERS_CACHE_AT < 86400:
        return SEC_TICKERS_CACHE
    url = "https://www.sec.gov/files/company_tickers_exchange.json"
    request = Request(url, headers={"User-Agent": "Military and Economy Informations public market-data app contact: support@example.com", "Accept": "application/json"})
    payload = fetch_json_request(request, timeout=15)
    fields = payload.get("fields", [])
    rows = payload.get("data", [])
    records = []
    for row in rows:
        item = dict(zip(fields, row))
        raw_ticker = str(item.get("ticker") or "").strip().upper()
        name = str(item.get("name") or "").strip()
        if raw_ticker and name:
            # Yahoo Finance używa łącznika dla części symboli klas akcji (np. BRK-B).
            ticker = raw_ticker.replace(".", "-")
            records.append({"symbol": ticker, "name": name, "exchange": item.get("exchange") or "USA", "country": "USA", "stooq_symbol": ticker.lower() + ".us", "catalog": "SEC"})
    SEC_TICKERS_CACHE = records
    SEC_TICKERS_CACHE_AT = time.time()
    return records


def get_exchange_tickers():
    """Katalog symboli notowanych w USA z plików Nasdaq Trader (Nasdaq i inne giełdy)."""
    global EXCHANGE_TICKERS_CACHE, EXCHANGE_TICKERS_CACHE_AT
    if EXCHANGE_TICKERS_CACHE is not None and time.time() - EXCHANGE_TICKERS_CACHE_AT < 86400:
        return EXCHANGE_TICKERS_CACHE
    records = []
    sources = (
        ("https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqtraded.txt", "nasdaq"),
        ("https://www.nasdaqtrader.com/dynamic/SymDir/otherlisted.txt", "other"),
    )
    exchange_names = {"Q": "NASDAQ", "N": "NYSE", "A": "NYSE American", "P": "NYSE Arca", "Z": "Cboe BZX", "V": "IEX"}
    for url, kind in sources:
        try:
            request = Request(url, headers={"User-Agent": "Mozilla/5.0 Military and Economy Informations", "Accept": "text/plain,*/*"})
            with urlopen(request, timeout=12) as response:
                raw = response.read().decode("utf-8", errors="replace")
            reader = csv.DictReader(io.StringIO(raw), delimiter="|")
            for item in reader:
                symbol = str(item.get("Symbol") or item.get("ACT Symbol") or "").strip().upper()
                name = str(item.get("Security Name") or "").strip()
                test_issue = str(item.get("Test Issue") or "N").strip().upper()
                etf = str(item.get("ETF") or "N").strip().upper()
                exchange_code = str(item.get("Listing Exchange") or item.get("Exchange") or "").strip().upper()
                if not symbol or not name or test_issue == "Y" or etf == "Y" or "|" in symbol:
                    continue
                symbol = symbol.replace(".", "-")
                records.append({"symbol": symbol, "name": name, "exchange": exchange_names.get(exchange_code, exchange_code or "USA"), "country": "USA", "stooq_symbol": symbol.lower() + ".us", "catalog": "Nasdaq Trader"})
        except Exception:
            # Jeżeli jeden z katalogów jest chwilowo niedostępny, wykorzystujemy drugi.
            continue
    # Unikalne symbole; pierwszeństwo ma wpis z katalogu Nasdaq Trader.
    unique = {}
    for record in records:
        unique.setdefault(record["symbol"], record)
    EXCHANGE_TICKERS_CACHE = list(unique.values()) or None
    EXCHANGE_TICKERS_CACHE_AT = time.time()
    return EXCHANGE_TICKERS_CACHE or []


def get_global_tickers():
    """Globalny katalog referencyjny: około 49 tys. spółek z wielu giełd.
    Katalog zawiera symbole i nazwy, nie kursy; notowania pobieramy osobno z Yahoo/Stooq.
    """
    global GLOBAL_TICKERS_CACHE, GLOBAL_TICKERS_CACHE_AT
    if GLOBAL_TICKERS_CACHE is not None and time.time() - GLOBAL_TICKERS_CACHE_AT < 86400:
        return GLOBAL_TICKERS_CACHE

    url = "https://raw.githubusercontent.com/adanos-software/free-ticker-database/main/data/tickers.csv"
    request = Request(url, headers={"User-Agent": "Military and Economy Informations public stock directory", "Accept": "text/csv,*/*"})
    with urlopen(request, timeout=25) as response:
        raw = response.read(12 * 1024 * 1024 + 1)
    if len(raw) > 12 * 1024 * 1024:
        raise RuntimeError("Globalny katalog spółek przekroczył bezpieczny limit rozmiaru.")

    suffix_by_exchange = {
        "LSE": ".L", "TSE": ".T", "HKEX": ".HK", "BSE_IN": ".BO", "NSE_IN": ".NS",
        "XETRA": ".DE", "FWB": ".F", "TSX": ".TO", "TSXV": ".V", "ASX": ".AX",
        "KRX": ".KS", "KOSDAQ": ".KQ", "B3": ".SA", "GPW": ".WA", "WSE": ".WA",
        "SIX": ".SW", "SWX": ".SW", "MIL": ".MI", "BME": ".MC", "EURONEXT_PARIS": ".PA",
        "EURONEXT_AMSTERDAM": ".AS", "EURONEXT_BRUSSELS": ".BR", "EURONEXT_LISBON": ".LS",
        "NASDAQ": "", "NYSE": "", "NYSE ARCA": "", "OTC": "",
    }
    records = []
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig", errors="replace")))
    for item in reader:
        if str(item.get("asset_type") or "").strip().casefold() != "stock":
            continue
        ticker = str(item.get("ticker") or "").strip().upper()
        name = str(item.get("name") or "").strip()
        exchange = str(item.get("exchange") or "").strip()
        country = str(item.get("country") or "International").strip()
        if not ticker or not name:
            continue
        suffix = suffix_by_exchange.get(exchange.upper(), "")
        # W katalogu są też tickery już zapisane z sufiksem dostawcy.
        symbol = ticker if "." in ticker or not suffix else ticker + suffix
        records.append({"symbol": symbol, "name": name, "exchange": exchange,
                        "country": country, "stooq_symbol": ticker.lower(), "catalog": "Global ticker database"})
    if not records:
        raise RuntimeError("Globalny katalog spółek nie zawiera poprawnych wpisów.")
    GLOBAL_TICKERS_CACHE = records
    GLOBAL_TICKERS_CACHE_AT = time.time()
    return records


def stock_search(query):
    """Wyszukiwanie międzynarodowe Yahoo + duże katalogi emitentów i giełd USA."""
    query = query.strip()[:80]
    if len(query) < 2:
        return []
    key = query.casefold()
    cached = STOCK_SEARCH_CACHE.get(key)
    if cached and time.time() - cached[0] < 3600:
        return cached[1]

    records = []
    # Yahoo Finance wyszukuje również symbole z giełd poza USA.
    try:
        url = "https://query1.finance.yahoo.com/v1/finance/search?" + urlencode({"q": query, "quotesCount": 100, "newsCount": 0, "listsCount": 0, "enableFuzzyQuery": "true"})
        payload = fetch_json(url, timeout=14)
        for q in payload.get("quotes", []):
            symbol = str(q.get("symbol") or "").strip().upper()
            name = str(q.get("shortname") or q.get("longname") or symbol).strip()
            if symbol and name and q.get("quoteType") == "EQUITY":
                records.append({"symbol": symbol, "name": name, "exchange": q.get("exchange") or q.get("exchDisp") or "", "country": q.get("region") or "International", "stooq_symbol": symbol.lower(), "catalog": "Yahoo Finance"})
    except Exception:
        pass

    # Nie ograniczamy wyszukiwania do 15 wyników Yahoo: uzupełniamy je katalogami giełd.
    # Globalny katalog uzupełnia wyszukiwanie dla giełd spoza USA.
    for loader in (get_global_tickers, get_exchange_tickers, get_sec_tickers):
        try:
            records.extend(loader())
        except Exception:
            continue

    unique = {}
    for record in records:
        symbol = str(record.get("symbol") or "").strip().upper()
        name = str(record.get("name") or "").strip()
        if symbol and name:
            unique.setdefault(symbol, {k: record.get(k, "") for k in ("symbol", "name", "exchange", "country", "stooq_symbol")})
    all_records = list(unique.values())
    qnorm = key.strip()
    exact = [r for r in all_records if r["symbol"].casefold() == qnorm]
    ticker_prefix = [r for r in all_records if r["symbol"].casefold().startswith(qnorm) and r not in exact]
    name_prefix = [r for r in all_records if r["name"].casefold().startswith(qnorm) and r not in exact and r not in ticker_prefix]
    name_contains = [r for r in all_records if qnorm in r["name"].casefold() and r not in exact and r not in ticker_prefix and r not in name_prefix]
    ticker_contains = [r for r in all_records if qnorm in r["symbol"].casefold() and r not in exact and r not in ticker_prefix and r not in name_prefix and r not in name_contains]
    results = (exact + ticker_prefix + name_prefix + name_contains + ticker_contains)[:40]
    STOCK_SEARCH_CACHE[key] = (time.time(), results)
    return results


def stock_history(symbol):
    """Historia dzienna. Próbuje Stooq, a następnie publiczny wykres Yahoo Finance.
    Dane są historyczne/opóźnione, nie są gwarantowanymi notowaniami na żywo.
    """
    symbol = symbol.strip()[:40]
    cache_key = symbol.casefold()
    cached = STOCK_CHART_CACHE.get(cache_key)
    if cached and time.time() - cached[0] < 1800:
        return cached[1]

    errors = []
    # Źródło 1: Stooq (CSV)
    stooq_symbol = symbol.lower()
    supported_stooq_suffixes=(".us", ".uk", ".de", ".pl")
    if not stooq_symbol.endswith(supported_stooq_suffixes):
        if "." in stooq_symbol:
            stooq_symbol = ""  # unknown Stooq suffix: skip Stooq and try Yahoo with the original ticker
        else:
            stooq_symbol += ".us"
    try:
        if not stooq_symbol: raise RuntimeError("Stooq nie obsługuje tego sufiksu rynku; używam Yahoo Finance")
        url = "https://stooq.com/q/d/l/?" + urlencode({"s": stooq_symbol, "i": "d"})
        request = Request(url, headers={"User-Agent": "Mozilla/5.0 M&E-AI educational project", "Accept": "text/csv,*/*"})
        with urlopen(request, timeout=15) as response:
            raw = response.read().decode("utf-8", errors="replace")
        lines = raw.strip().splitlines()
        history = []
        if len(lines) > 1 and lines[0].lower().startswith("date,"):
            for line in lines[1:]:
                parts = line.split(",")
                if len(parts) >= 5:
                    try:
                        history.append({"date": parts[0], "close": float(parts[4]), "volume": int(float(parts[5])) if len(parts)>5 and parts[5] else None, "currency": ({".us":"USD",".de":"EUR",".pl":"PLN",".uk":"GBX",".jp":"JPY",".hk":"HKD",".ca":"CAD"}.get("."+stooq_symbol.rsplit(".",1)[-1],"USD"))})
                    except (ValueError, TypeError):
                        continue
        if history:
            result = {"symbol": symbol.upper(), "history": history[-180:], "source": "Stooq",
                      "last_updated": history[-1]["date"],
                      "note": "Historyczne notowania dzienne ze Stooq. Nie są to dane na żywo; dostępność zależy od symbolu i rynku."}
            STOCK_CHART_CACHE[cache_key] = (time.time(), result)
            return result
        errors.append("Stooq nie zwrócił serii dla tego symbolu")
    except Exception as exc:
        errors.append("Stooq: " + str(exc)[:180])

    # Źródło 2: Yahoo Finance chart endpoint (bez klucza; endpoint nieoficjalny i może ograniczać ruch).
    yahoo_symbol = symbol.upper()
    for host in ("query1.finance.yahoo.com", "query2.finance.yahoo.com"):
        try:
            url = f"https://{host}/v8/finance/chart/{yahoo_symbol}?" + urlencode({"range": "1y", "interval": "1d"})
            request = Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36", "Accept": "application/json"})
            payload = fetch_json_request(request, timeout=18)
            chart = (payload.get("chart") or {})
            if chart.get("error"):
                raise RuntimeError(str(chart["error"].get("description") or "Błąd dostawcy danych"))
            item = (chart.get("result") or [None])[0]
            if not item:
                raise RuntimeError("Brak historii dla symbolu")
            timestamps = item.get("timestamp") or []
            quotes = (((item.get("indicators") or {}).get("quote") or [{}])[0])
            closes = quotes.get("close") or []
            history = []
            for stamp, close in zip(timestamps, closes):
                if close is None:
                    continue
                history.append({"date": time.strftime("%Y-%m-%d", time.gmtime(stamp)), "close": float(close), "volume": None, "currency": (item.get("meta") or {}).get("currency", "")})
            if not history:
                raise RuntimeError("Dostawca nie zwrócił notowań zamknięcia")
            result = {"symbol": symbol.upper(), "history": history[-180:], "source": "Yahoo Finance",
                      "last_updated": history[-1]["date"],
                      "note": "Historyczne notowania dzienne z Yahoo Finance. Źródło może ograniczać automatyczne zapytania; dane nie są gwarantowane jako czasu rzeczywistego."}
            STOCK_CHART_CACHE[cache_key] = (time.time(), result)
            return result
        except Exception as exc:
            errors.append(host + ": " + str(exc)[:180])

    raise RuntimeError("Nie udało się pobrać historii tej spółki. " + " | ".join(errors))


def is_restricted_search(query):
    """Block searches that seek weapon access/use or practical violent instructions."""
    q = query.casefold()
    blocked_groups = [
        ("weapon", "firearm", "gun", "rifle", "pistol", "ammunition", "ammo", "buy a gun", "how to use a gun"),
        ("broń", "pistolet", "karabin", "amunicja", "nabój", "kupno broni", "jak używać broni", "jak zrobić broń"),
        ("build a weapon", "make a bomb", "explosive", "attack plan", "attack tactics", "how to attack", "weapon instructions"),
        ("ładunek wybuchowy", "materiały wybuchowe", "plan ataku", "taktyka ataku", "instrukcja obsługi broni"),
    ]
    return any(term in q for group in blocked_groups for term in group)

class SearchHTMLParser(__import__("html.parser", fromlist=["HTMLParser"]).HTMLParser):
    def __init__(self):
        super().__init__(); self.results=[]; self.current=None; self.capture=None
    def handle_starttag(self, tag, attrs):
        attrs=dict(attrs)
        if tag == "a" and ("result__a" in attrs.get("class", "") or "result-link" in attrs.get("class", "")):
            self.current={"title":"", "url":attrs.get("href", ""), "snippet":""}; self.capture="title"
        elif self.current and tag in ("a", "div", "td") and ("result__snippet" in attrs.get("class", "") or "result-snippet" in attrs.get("class", "")):
            self.capture="snippet"
    def handle_data(self, data):
        if self.current and self.capture:
            self.current[self.capture] += data
    def handle_endtag(self, tag):
        if self.current and tag == "a" and self.capture == "title":
            if self.current["url"].startswith("http"):
                self.results.append(self.current)
            self.current=None; self.capture=None
        elif self.current and self.capture == "snippet" and tag in ("div", "td"):
            self.capture=None


def _normalise_search_url(url):
    url = (url or "").strip()
    if url.startswith("//"):
        url = "https:" + url
    parsed = urlparse(url)
    if "duckduckgo.com" in (parsed.netloc or ""):
        target = parse_qs(parsed.query).get("uddg", [""])[0]
        if target.startswith("http"):
            return target
    return url


class ArticleContentParser(__import__("html.parser", fromlist=["HTMLParser"]).HTMLParser):
    """Wyciąga główny tekst i metadane z HTML bez zewnętrznych bibliotek."""
    BLOCK_TAGS = {"p", "li", "h1", "h2", "h3", "blockquote"}
    SKIP_TAGS = {"script", "style", "svg", "nav", "footer", "header", "aside", "form", "noscript", "iframe"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title_parts = []
        self.parts = []
        self.meta = {}
        self.skip_stack = []
        self.block_stack = []
        self.current = []
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in self.SKIP_TAGS:
            self.skip_stack.append(tag)
            return
        if self.skip_stack:
            return
        if tag == "title":
            self.in_title = True
        if tag == "meta":
            key = (attrs.get("property") or attrs.get("name") or "").casefold()
            value = (attrs.get("content") or "").strip()
            if key and value:
                self.meta[key] = value
        if tag in self.BLOCK_TAGS:
            if self.current:
                self._flush()
            self.block_stack.append(tag)

    def handle_endtag(self, tag):
        if self.skip_stack:
            if tag in self.skip_stack:
                reverse_index = self.skip_stack[::-1].index(tag)
                del self.skip_stack[len(self.skip_stack) - reverse_index - 1:]
            return
        if tag == "title":
            self.in_title = False
        if tag in self.block_stack:
            self._flush()
            reverse_index = self.block_stack[::-1].index(tag)
            del self.block_stack[len(self.block_stack) - reverse_index - 1:]

    def handle_data(self, data):
        if self.skip_stack:
            return
        value = re.sub(r"\s+", " ", data or " ").strip()
        if not value:
            return
        if self.in_title:
            self.title_parts.append(value)
        elif self.block_stack:
            self.current.append(value)

    def _flush(self):
        value = re.sub(r"\s+", " ", " ".join(self.current)).strip()
        if len(value) >= 45:
            self.parts.append(value)
        self.current = []


def _safe_public_http_url(url):
    """Nie pobieraj stron lokalnych ani adresów spoza HTTP/HTTPS."""
    try:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return False
        host = parsed.hostname.casefold().rstrip(".")
        if host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
            return False
        try:
            ip = ipaddress.ip_address(host)
            if not ip.is_global:
                return False
        except ValueError:
            pass
        return True
    except Exception:
        return False


def _bing_rss_results(query):
    """Awaryjny odczyt publicznego kanału RSS Bing."""
    url = "https://www.bing.com/search?" + urlencode({"q": query, "format": "rss"})
    request = Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; MAIResearch/1.0)",
        "Accept": "application/rss+xml, application/xml, text/xml",
    })
    with urlopen(request, timeout=6) as response:
        raw = response.read(400_000)
    root = ET.fromstring(raw)
    results = []
    for item in root.findall(".//item")[:8]:
        title = (item.findtext("title") or "").strip()
        link = _normalise_search_url(item.findtext("link") or "")
        snippet = re.sub(r"<[^>]+>", " ", item.findtext("description") or "")
        snippet = re.sub(r"\s+", " ", snippet).strip()
        if title and _safe_public_http_url(link):
            results.append({"title": title, "url": link, "snippet": snippet, "engine": "Bing"})
    return results


def _bing_news_rss_results(query):
    """Pobiera publiczne wyniki Bing News RSS; bez klucza API."""
    url = "https://www.bing.com/news/search?" + urlencode({"q": query, "format": "rss", "setlang": "pl-pl"})
    request = Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; MAIResearch/1.0)",
        "Accept": "application/rss+xml, application/xml, text/xml",
    })
    with urlopen(request, timeout=7) as response:
        raw = response.read(400_000)
    root = ET.fromstring(raw)
    results = []
    for item in root.findall(".//item")[:10]:
        title = (item.findtext("title") or "").strip()
        link = _normalise_search_url(item.findtext("link") or "")
        snippet = re.sub(r"<[^>]+>", " ", item.findtext("description") or "")
        snippet = re.sub(r"\s+", " ", snippet).strip()
        published = (item.findtext("pubDate") or "").strip()
        if title and _safe_public_http_url(link):
            results.append({"title": title, "url": link, "snippet": snippet, "published": published, "engine": "Bing News"})
    return results


def _ddg_results(query, host, path):
    url = f"https://{host}{path}?" + urlencode({"q": query})
    request = Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml",
    })
    with urlopen(request, timeout=6) as response:
        html = response.read(700_000).decode("utf-8", errors="replace")
    parser = SearchHTMLParser()
    parser.feed(html)
    results = parser.results[:8]
    clean = []
    for item in results:
        link = _normalise_search_url(item.get("url"))
        if _safe_public_http_url(link):
            clean.append({"title": re.sub(r"\s+", " ", item.get("title", "")).strip(),
                          "url": link,
                          "snippet": re.sub(r"\s+", " ", item.get("snippet", "")).strip(),
                          "engine": "DuckDuckGo"})
    return clean


def _fetch_article(item):
    """Pobiera ograniczoną ilość treści strony, aby odpowiedź nie opierała się tylko na snippecie."""
    url = item.get("url", "")
    if not _safe_public_http_url(url):
        return item
    try:
        request = Request(url, headers={
            "User-Agent": "Mozilla/5.0 (compatible; M&E-AI-Research/1.0)",
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
        })
        with urlopen(request, timeout=6) as response:
            content_type = response.headers.get("Content-Type", "").casefold()
            if content_type and not ("html" in content_type or "xhtml" in content_type):
                return item
            raw = response.read(650_000)
            charset = response.headers.get_content_charset() or "utf-8"
        html = raw.decode(charset, errors="replace")
        parser = ArticleContentParser()
        parser.feed(html)
        parser._flush()
        page_title = " ".join(parser.title_parts).strip()
        if page_title:
            item["page_title"] = page_title[:240]
        item["content"] = "\n".join(parser.parts)[:14_000]
        item["description"] = (parser.meta.get("description") or parser.meta.get("og:description") or
                               parser.meta.get("twitter:description") or "")[:700]
        item["published"] = (parser.meta.get("article:published_time") or parser.meta.get("datepublished") or
                             parser.meta.get("date") or parser.meta.get("pubdate") or "")[:40]
    except Exception as exc:
        item["fetch_error"] = str(exc)[:100]
    return item


def _query_terms(query):
    stop = {
        "jaki", "jaka", "jakie", "jest", "są", "czy", "oraz", "tego", "też", "dla", "przez", "pod", "nad",
        "the", "and", "for", "with", "from", "that", "this", "what", "when", "where", "who", "how", "why",
        "are", "was", "were", "does", "did", "have", "has", "into", "about", "tell", "show", "find",
    }
    return [w for w in re.findall(r"[a-ząćęłńóśźż0-9]{3,}", query.casefold()) if w not in stop]


def _relevant_sentences(query, results):
    terms = _query_terms(query)
    candidates = []
    for index, item in enumerate(results, 1):
        source_text = item.get("content") or item.get("description") or item.get("snippet") or ""
        source_text = re.sub(r"\s+", " ", source_text)
        sentences = re.split(r"(?<=[.!?])\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ0-9])|\s+[•▪]\s+", source_text)
        local = []
        for sentence in sentences:
            sentence = sentence.strip(" \t\r\n•-–")
            if not 55 <= len(sentence) <= 480:
                continue
            words = set(re.findall(r"[a-ząćęłńóśźż0-9]{3,}", sentence.casefold()))
            if terms:
                hits = sum(1 for term in terms if term in words or any(len(term) >= 5 and (word.startswith(term[:5]) or term.startswith(word[:5])) for word in words))
                if hits == 0:
                    continue
                score = hits / min(len(terms), 5)
            else:
                score = 0.1
            local.append((score, sentence, index))
        local.sort(key=lambda x: (x[0], min(len(x[1]), 280)), reverse=True)
        candidates.extend(local[:2])
    candidates.sort(key=lambda x: x[0], reverse=True)
    chosen = []
    used_sources = set()
    for score, sentence, index in candidates:
        if index in used_sources:
            continue
        chosen.append((sentence, index))
        used_sources.add(index)
        if len(chosen) >= 5:
            break
    return chosen



def translate_for_language(text, language):
    if language in ("", "en") or not text:return text
    targets={"pl":"pl","de":"de","es":"es","zh":"zh-CN","fr":"fr","pt":"pt","ru":"ru","ja":"ja","it":"it","ar":"ar"}
    target=targets.get(language)
    if not target:return text
    try:
        url="https://api.mymemory.translated.net/get?"+urlencode({"q":text[:900],"langpair":"autodetect|"+target})
        req=Request(url,headers={"User-Agent":"Mozilla/5.0 M-E-AI"})
        payload=json.loads(urlopen(req,timeout=5).read().decode("utf-8"))
        return str(payload.get("responseData", {}).get("translatedText") or text)
    except Exception:
        return text


def _compose_researched_answer(query, results, language="pl"):
    evidence = _relevant_sentences(query, results)
    if not evidence:
        snippets = []
        for index, item in enumerate(results, 1):
            text = item.get("snippet") or item.get("description") or ""
            if text and len(text) > 35:
                snippets.append((text[:360], index))
            if len(snippets) >= 3:
                break
        evidence = snippets
    framing = {
        "pl": ("Nie udało się odczytać wystarczającej treści, aby przygotować rzetelną odpowiedź. Spróbuj ponownie lub doprecyzuj pytanie.", "Odpowiedź M&E-AI:", "Informacje zestawiono z kilku niezależnych stron. Sprawdź daty publikacji i kontekst w źródłach.", "Uwaga: znaleziono ograniczoną liczbę niezależnych źródeł; traktuj odpowiedź jako wstępne podsumowanie.", "Treść źródeł jest tłumaczona na wybrany język, jeśli bezpłatna usługa tłumaczenia jest dostępna."),
        "en": ("I could not read enough page content to prepare a reliable answer. Try again or refine your question.", "M&E-AI answer:", "The information was compared across several independent websites. Check publication dates and context.", "Note: only a limited number of independent sources were found; treat this as a preliminary summary.", "Source text is translated into the selected language when the free translation service is available."),
        "de": ("Es konnten nicht genügend Inhalte für eine zuverlässige Antwort gelesen werden. Versuche es erneut oder präzisiere die Frage.", "M&E-AI-Antwort:", "Die Angaben wurden mit mehreren unabhängigen Webseiten verglichen; Datum und Kontext sind wichtig.", "Hinweis: Es wurden nur wenige unabhängige Quellen gefunden; dies ist eine vorläufige Zusammenfassung.", "Quellenauszüge können in der Originalsprache bleiben."),
        "es": ("No se pudo leer suficiente contenido para preparar una respuesta fiable. Inténtalo de nuevo o concreta la pregunta.", "Respuesta de M&E-AI:", "La información se comparó con varios sitios independientes; las fechas y el contexto importan.", "Nota: se encontraron pocas fuentes independientes; considera esto un resumen preliminar.", "Los fragmentos pueden conservar el idioma original."),
        "fr": ("Le contenu accessible était insuffisant pour une réponse fiable. Réessayez ou précisez la question.", "Réponse M&E-AI :", "Les informations ont été comparées à plusieurs sites indépendants ; les dates et le contexte comptent.", "Remarque : peu de sources indépendantes ont été trouvées ; ce résumé est préliminaire.", "Les extraits peuvent rester dans leur langue d’origine."),
        "zh": ("未能读取足够的网页内容来形成可靠答案。请稍后重试或进一步明确问题", "M&E-AI 回答：", "信息已与多个独立网站进行比较。请核对发布日期和上下文。", "注意：找到的独立来源有限，请将此内容视为初步摘要。", "来源摘录可能保留原始语言。"),
        "pt": ("Não foi possível ler conteúdo suficiente para uma resposta confiável. Tente novamente ou reformule a pergunta.", "Resposta M&E-AI com base nas fontes consultadas:", "As informações foram comparadas com vários sites independentes. Confira as datas e o contexto.", "Nota: foram encontradas poucas fontes independentes; este é um resumo preliminar.", "Os trechos podem permanecer no idioma original."),
        "ru": ("Не удалось прочитать достаточно материалов для надёжного ответа. Попробуйте ещё раз или уточните вопрос.", "Ответ M&E-AI на основе найденных источников:", "Информация сопоставлена с несколькими независимыми сайтами. Проверьте даты и контекст.", "Примечание: найдено мало независимых источников; это предварительное резюме.", "Фрагменты источников могут остаться на языке оригинала."),
        "ja": ("信頼できる回答を作成するための十分な本文を取得できませんでした。再試行するか、質問を具体化してください。", "取得した情報源に基づく M&E-AI の回答：", "複数の独立したサイトの情報を比較しました。公開日と文脈を確認してください。", "注意：独立した情報源が限られているため、暫定的な要約として扱ってください。", "引用部分は元の言語のまま表示される場合があります。"),
        "it": ("Non è stato possibile leggere contenuti sufficienti per una risposta affidabile. Riprova o precisa la domanda.", "Risposta M&E-AI basata sulle fonti consultate:", "Le informazioni sono state confrontate con diversi siti indipendenti. Verifica date e contesto.", "Nota: sono state trovate poche fonti indipendenti; questa è una sintesi preliminare.", "Gli estratti possono rimanere nella lingua originale."),
        "ar": ("تعذرت قراءة محتوى كافٍ لإعداد إجابة موثوقة. حاول مرة أخرى أو وضّح سؤالك.", "إجابة M&E-AI بناءً على المصادر التي تم الوصول إليها:", "تمت مقارنة المعلومات عبر عدة مواقع مستقلة. تحقق من تواريخ النشر والسياق.", "ملاحظة: عُثر على عدد محدود من المصادر المستقلة؛ اعتبر هذا ملخصاً أولياً.", "قد تبقى مقتطفات المصادر بلغتها الأصلية.")
    }
    frame = framing.get(language, framing["pl"])
    if not evidence:
        return frame[0]

    lines = [frame[1]]
    for sentence, index in evidence:
        localized = translate_for_language(sentence, language)
        lines.append(f"• {localized}")
    distinct_domains = {urlparse(item.get("url", "")).netloc.casefold().removeprefix("www.") for item in results}
    citation_note = {
        "pl": "M&E-AI nie dopowiada brakujących faktów. ",
        "en": "M&E-AI does not invent missing facts. ",
        "de": "M&E-AI erfindet keine fehlenden Fakten. ",
        "es": "M&E-AI no inventa datos ausentes. ",
        "fr": "M&E-AI n’invente pas les faits manquants. ",
        "zh": "M&E-AI 不会编造缺失事实。",
        "pt": "M&E-AI não inventa fatos ausentes. ",
        "ru": "M&E-AI не выдумывает недостающие факты. ",
        "ja": "M&E-AIは不足している事実を作りません。",
        "it": "M&E-AI non inventa fatti mancanti. ",
        "ar": "لا يختلق M&E-AI الحقائق الناقصة. "
    }.get(language, "M&E-AI nie dopowiada brakujących faktów. ")
    
    return "\n".join(lines)


def brave_context(query, language="pl"):
    """Wyszukiwanie i krótkie podsumowanie oparte na treści publicznych stron."""
    query = query.strip()[:500]
    key = query.casefold() + "|" + language
    cached = WEB_SEARCH_CACHE.get(key)
    if cached and time.time() - cached[0] < 600:
        return cached[1]

    errors = []
    collected = []
    news_terms = ("wiadomości", "wiadomosci", "news", "najnowsze", "aktualności", "aktualnosci", "dzisiaj", "today", "latest", "breaking", "heute", "actualidad")
    wants_news = any(term in query.casefold() for term in news_terms)
    variants = [query, query + (" wiadomości" if language == "pl" else " news")] if wants_news else [query, f'"{query}"', query + (" informacje" if language == "pl" else " information")]
    jobs = []
    for variant in variants:
        jobs.extend([
            ("DuckDuckGo", lambda q=variant: _ddg_results(q, "html.duckduckgo.com", "/html/")),
            ("DuckDuckGo Lite", lambda q=variant: _ddg_results(q, "lite.duckduckgo.com", "/lite/")),
            ("Bing", lambda q=variant: _bing_rss_results(q)),
        ])
        if wants_news:
            jobs.append(("Bing News", lambda q=variant: _bing_news_rss_results(q)))
    executor = ThreadPoolExecutor(max_workers=8)
    futures = {executor.submit(fn): name for name, fn in jobs}
    try:
        from concurrent.futures import as_completed
        for future in as_completed(futures, timeout=6):
            name = futures[future]
            try:
                candidate = future.result()
                for item in candidate:
                    host = urlparse(item.get("url", "")).netloc.casefold().removeprefix("www.")
                    if host and not any(old.get("url") == item.get("url") for old in collected):
                        collected.append(item)
                if len(collected) >= 16:
                    break
                if not candidate:
                    errors.append(name + ": brak wyników")
            except Exception as exc:
                errors.append(name + ": " + str(exc)[:100])
    except TimeoutError:
        errors.append("Część wyszukiwarek przekroczyła limit czasu.")
    finally:
        executor.shutdown(wait=False, cancel_futures=True)

    results = collected[:12]
    if results:
        fetcher = ThreadPoolExecutor(max_workers=min(4, len(results)))
        futures = [fetcher.submit(_fetch_article, item) for item in results[:8]]
        try:
            from concurrent.futures import as_completed
            for future in as_completed(futures, timeout=6):
                try:
                    item = future.result()
                    for pos, original in enumerate(results):
                        if original.get("url") == item.get("url"):
                            results[pos] = item
                            break
                except Exception:
                    pass
        except TimeoutError:
            pass
        finally:
            fetcher.shutdown(wait=False, cancel_futures=True)

        answer = _compose_researched_answer(query, results, language)
    else:
        answer = {"pl":"Nie udało się uzyskać wyników z bezpłatnych wyszukiwarek. Spróbuj ponownie za chwilę lub zmień treść zapytania.","en":"Free search engines returned no results. Try again or rephrase the question.","de":"Die kostenlosen Suchmaschinen lieferten keine Ergebnisse. Versuche es erneut oder formuliere die Frage um.","es":"Los buscadores gratuitos no devolvieron resultados. Inténtalo de nuevo o reformula la pregunta.","fr":"Les moteurs de recherche gratuits n’ont renvoyé aucun résultat. Réessayez ou reformulez la question.","zh":"免费搜索引擎没有返回结果。请稍后重试或改写问题。","pt":"Os mecanismos de pesquisa gratuitos não retornaram resultados. Tente novamente ou reformule a pergunta.","ru":"Бесплатные поисковые системы не вернули результатов. Попробуйте ещё раз или переформулируйте вопрос.","ja":"無料検索エンジンから結果がありませんでした。再試行するか質問を言い換えてください。","it":"I motori di ricerca gratuiti non hanno restituito risultati. Riprova o riformula la domanda.","ar":"لم تُرجع محركات البحث المجانية أي نتائج. حاول مرة أخرى أو أعد صياغة السؤال."}.get(language,"No results.")
        if errors:
            answer += "\n\nSzczegóły: " + " | ".join(errors)

    # Nie wysyłamy pełnych treści artykułów do przeglądarki; tylko opis i metadane źródeł.
    public_results = [{k: item.get(k, "") for k in ("title", "url", "snippet", "engine", "published", "page_title")}
                      for item in results]
    result = {
        "query": query,
        "answer": answer,
        "results": [],
    }
    WEB_SEARCH_CACHE[key] = (time.time(), result)
    return result



def fetch_json_request(request, timeout=12):
    with urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


init_db()


PAGE = r'''<!DOCTYPE html>
<html lang="pl"><head>
<meta charset="UTF-8"><link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' rx='12' fill='%230b141a'/%3E%3Ctext x='50%25' y='55%25' font-size='25' text-anchor='middle' fill='%2369e0bd' font-family='Arial' font-weight='bold'%3EM%26E%3C/text%3E%3C/svg%3E"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Military and Economy Informations</title>
<style>
/* System fonts only — no Google Fonts dependency. */
:root{--bg:#090e13;--panel:#101922;--line:#22313c;--text:#eaf1f5;--muted:#81919c;--mint:#69e0bd}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font-family:Manrope,Arial,sans-serif}
.shell{min-height:100vh;display:grid;grid-template-columns:235px 1fr}.sidebar{border-right:1px solid var(--line);padding:28px 19px;background:#0b1218;display:flex;flex-direction:column}
.brand{font-size:17px;letter-spacing:1px}.brand b{color:var(--mint)}.brand small{display:block;color:var(--muted);font:9px 'DM Mono';margin-top:5px}
.side-label,.eyebrow{font:10px 'DM Mono';letter-spacing:1.5px;color:var(--mint)}.side-label{margin:55px 0 15px 9px;color:#627480}
.nav{display:block;padding:13px 12px;color:#9eacb6;text-decoration:none;border-radius:7px;margin:3px 0;font-size:13px}.nav:hover,.nav.active{background:#14252a;color:var(--mint)}
.note{margin-top:auto;border:1px solid var(--line);padding:14px;border-radius:8px;font:10px 'DM Mono';color:var(--mint)}.note small{display:block;color:var(--muted);margin-top:8px}
main{padding:30px 4%;max-width:1600px;width:100%;margin:auto}.topbar,.section-head,.selector,.assistant-title,footer{display:flex;align-items:center;justify-content:space-between}
h1{font-size:22px;margin:7px 0}.status,.live{font:9px 'DM Mono';letter-spacing:1px;color:var(--mint)}
.hero{margin:27px 0 20px;padding:32px 38px;border:1px solid #24413f;border-radius:12px;background:radial-gradient(ellipse at 80% 20%,#193d3b 0,transparent 45%),linear-gradient(110deg,#122127,#101922);display:flex;justify-content:space-between;align-items:center;min-height:190px}
.hero h2{font-size:35px;line-height:1.2;margin:12px 0}.hero em{font-style:normal;color:var(--mint)}.hero p{color:#9aabb5;font-size:13px;max-width:490px;line-height:1.7}.hero-mark{font:800 43px 'DM Mono';color:#365e5a}.hero-mark span{color:var(--mint)}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:10px}.selector{padding:17px 21px;margin-bottom:27px}.country-controls{display:flex;align-items:center;gap:8px;position:relative;flex-wrap:wrap}.country-controls select{min-width:190px}.country-autocomplete{position:relative;min-width:220px}.country-autocomplete input{width:100%}.country-suggestions{position:absolute;z-index:30;top:43px;left:0;right:0;max-height:260px;overflow:auto;background:#0b141a;border:1px solid #35504f;border-radius:8px;box-shadow:0 12px 30px #0008}.country-suggestion{padding:10px 12px;border-bottom:1px solid #22313c;cursor:pointer;font-size:12px}.country-suggestion:hover{background:#19302e}.language-select{min-width:125px}.top-actions{display:flex;align-items:center;gap:10px;flex-wrap:wrap}.selector h3,.section-head h3,.panel h3{margin:5px 0 0;font-size:17px}
select,input{background:#0b141a;border:1px solid #35504f;color:var(--text);padding:11px 13px;border-radius:6px;font:11px Manrope}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-top:14px}.stat{padding:18px;min-height:135px}.stat-icon{display:block;color:var(--mint);font-size:20px;margin-bottom:13px}.stat small,.details small{display:block;font:9px 'DM Mono';letter-spacing:1px;color:var(--muted)}.stat strong{display:block;font-size:20px;margin:9px 0 5px;overflow-wrap:anywhere}.muted{color:#71838e;font:10px 'DM Mono'}
.details{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:11px;padding:12px 0;border-top:1px solid var(--line);border-bottom:1px solid var(--line)}.details small{font-size:8px;margin-bottom:5px}.details b{font-size:10px;font-weight:600;color:#d4dfe4}.desc,.disclaimer{font-size:10px;line-height:1.7;color:#91a2ac}.disclaimer{margin-top:12px}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}.economy-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:11px;margin-top:16px}.economy-card{padding:15px;min-width:0}.economy-card small{display:block;color:var(--muted);font:9px 'DM Mono';line-height:1.5}.economy-card strong{display:block;font-size:17px;margin:8px 0;overflow-wrap:anywhere}.economy-card .muted{display:block;line-height:1.6}.source-line{font-size:10px;color:#8da0aa;line-height:1.7;margin-top:14px}.source-line a{color:var(--mint)}.item{padding:18px}.item h4{font-size:16px;margin:3px 0 4px}
.lower{display:grid;grid-template-columns:.8fr 1.2fr;gap:13px;margin-top:25px}.spending,.assistant{padding:21px}.spending strong{display:block;color:var(--mint);font-size:25px;margin:20px 0 9px}.spending p{font-size:11px;color:#9aabb5;line-height:1.7}
.chatlog{height:180px;overflow:auto;padding:14px 0;display:flex;flex-direction:column;gap:9px}.bubble{max-width:90%;padding:10px 12px;border-radius:8px;font-size:11px;line-height:1.6;white-space:pre-wrap}.bot{background:#19262e;color:#c5d2d9;align-self:flex-start}.user{background:#16463e;color:#e3fff6;align-self:flex-end}
#chatform{display:flex;gap:8px}#question{flex:1;min-width:0}button{background:var(--mint);border:0;border-radius:6px;padding:11px 15px;font:10px 'DM Mono';font-weight:bold;color:#07130f;cursor:pointer}
footer{border-top:1px solid var(--line);margin-top:28px;padding:17px 0;color:var(--muted);font:9px 'DM Mono'}footer span{margin-left:auto;margin-right:18px}footer a{color:var(--mint);text-decoration:none}
#profile-panel{display:none;padding:14px;margin:12px 0;gap:8px;align-items:center}

.auth-cover{position:fixed;inset:0;z-index:1000;background:rgba(3,8,12,.96);display:flex;align-items:center;justify-content:center;padding:18px}
.auth-card{width:min(440px,100%);background:#101922;border:1px solid #35504f;border-radius:14px;padding:26px;box-shadow:0 20px 70px #0009}
.auth-card h2{margin:8px 0 6px}.auth-card p{color:#91a2ac;font-size:12px;line-height:1.6}.auth-card input{width:100%;margin:7px 0}.auth-actions{display:flex;gap:8px;margin:12px 0}.auth-actions button{flex:1}.auth-error{color:#ff9b9b;font-size:11px;min-height:18px}.auth-hidden{display:none!important}
.market-layout{display:grid;grid-template-columns:1fr;gap:14px}.market-search{display:flex;gap:8px;margin:16px 0;position:relative}.market-search input{flex:1;min-width:0}.suggestions{position:absolute;top:44px;left:0;right:0;background:#0b141a;border:1px solid #35504f;border-radius:8px;z-index:10;max-height:250px;overflow:auto}.suggestion{padding:10px 12px;border-bottom:1px solid #22313c;cursor:pointer;font-size:12px}.suggestion:hover{background:#19302e}.suggestion small{display:block;color:#81919c;margin-top:3px}.stock-detail{display:none;padding:18px;margin-top:14px}.stock-meta{display:flex;gap:16px;flex-wrap:wrap;color:#91a2ac;font-size:11px;margin:10px 0}.chart-wrap{height:320px;position:relative;margin-top:16px}.chart-wrap canvas{width:100%;height:100%;display:block}.chart-tooltip{position:absolute;z-index:4;pointer-events:none;background:#071018;border:1px solid #69e0bd;border-radius:7px;padding:8px 10px;color:#eaf1f5;font:11px 'DM Mono';line-height:1.55;white-space:nowrap;box-shadow:0 6px 24px #0008}.search-results{display:grid;gap:10px;margin-top:15px}.web-result{padding:13px;border:1px solid var(--line);border-radius:8px;background:#0c151c}.web-result a{color:var(--mint);font-size:13px;font-weight:700}.web-result p{font-size:11px;line-height:1.6;color:#9aabb5;margin:7px 0}.history-list{display:grid;gap:8px;margin-top:12px}.history-row{display:flex;justify-content:space-between;gap:12px;padding:10px;border-bottom:1px solid var(--line);font-size:11px}.history-row small{color:#81919c}.market-disclaimer{font-size:10px;color:#91a2ac;line-height:1.6;margin-top:12px}

@media(max-width:900px){.shell{grid-template-columns:1fr}.sidebar{display:none}.stats{grid-template-columns:repeat(2,1fr)}.economy-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.lower{grid-template-columns:1fr}}
@media(max-width:600px){main{padding:20px 4%}.hero{padding:22px}.hero h2{font-size:27px}.hero-mark{font-size:28px}.selector{align-items:flex-start;flex-direction:column;gap:12px}.selector select{width:100%}.country-controls,.country-autocomplete{width:100%}.country-controls select{width:100%}.grid,.economy-grid{grid-template-columns:1fr}footer{flex-wrap:wrap;gap:8px}footer span{margin:0}}

.profile-tools{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:12px}.profile-tools img{width:48px;height:48px;border-radius:50%;object-fit:cover;border:1px solid var(--mint)}
.currency-controls{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:12px 0}.currency-controls>*{min-width:0}.market-panels{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:14px}.mover-list{padding:12px;border:1px solid var(--line);border-radius:8px}.mover-row{display:flex;justify-content:space-between;gap:8px;padding:7px 0;border-bottom:1px solid var(--line);font-size:11px}
#currency-detail{display:none;margin-top:14px}.settings-row{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:8px}
@media(max-width:700px){.market-panels,.currency-controls{grid-template-columns:1fr}.topbar{gap:12px}.top-actions{flex-wrap:wrap}}
.counter-grid{display:grid;grid-template-columns:1fr 1.4fr;gap:18px;margin-top:14px}.counter-grid input,.counter-grid select,.counter-grid textarea{width:100%;margin-top:7px}.counter-grid label{font-size:11px;color:#a8b7c0}.counter-result{margin-top:16px;padding:14px;border:1px solid var(--line);border-radius:8px;white-space:pre-wrap;line-height:1.6}.counter-price{font-size:24px;color:var(--mint);font-weight:800}@media(max-width:700px){.counter-grid{grid-template-columns:1fr}}

/* Widoki aplikacji, okna modalne i AI Studio */
.page-view{display:none}.page-view.active{display:block}.page-view[data-view="counter"],.page-view[data-view="studio"],.page-view[data-view="assistant"],.page-view[data-view="economy"]{display:none!important}.page-view>section,.page-view>article{margin-top:0!important;margin-bottom:18px}
.topbar{position:relative}.top-title{display:flex;align-items:flex-start;gap:12px}.gear-button{font-size:18px;padding:8px 11px;background:#1a2a31;color:var(--mint);border:1px solid #35504f;flex-shrink:0}
.modal-backdrop{display:none;position:fixed;inset:0;background:#02070bdc;z-index:900;align-items:center;justify-content:center;padding:18px}.modal-backdrop.open{display:flex}.modal-card{width:min(900px,100%);max-height:90vh;overflow:auto;background:#101922;border:1px solid #35504f;border-radius:12px;padding:22px;box-shadow:0 20px 70px #000b}.modal-head{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:14px}.modal-close{background:#263640;color:#eaf1f5}.settings-modal .profile-tools{margin:15px 0}.settings-modal input,.settings-modal select{max-width:100%}

.aero-visual{overflow:hidden}.ai-card input[type=range]{width:100%;accent-color:#69e0bd}.ai-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin-top:14px}.ai-card{padding:16px}.ai-card label{display:block;color:#a8b7c0;font-size:11px;margin:9px 0 5px}.ai-card input,.ai-card select,.ai-card textarea{width:100%}.ai-result{white-space:pre-wrap;line-height:1.6;border:1px solid var(--line);border-radius:8px;padding:14px;margin-top:12px;min-height:45px}.sim-history{display:grid;gap:8px;margin-top:12px;max-height:430px;overflow:auto}.sim-row{display:flex;justify-content:space-between;align-items:center;gap:10px;padding:11px;border:1px solid var(--line);border-radius:8px;background:#0c151c}.sim-row button{flex-shrink:0}.sim-chart{width:100%;height:220px;display:block;margin-top:12px}.generated-image{display:block;max-width:100%;max-height:480px;object-fit:contain;border-radius:8px;margin-top:12px;border:1px solid var(--line)}.counter-ocr{font-size:11px;color:var(--mint);margin-top:8px;white-space:pre-wrap}
@media(max-width:700px){.ai-grid{grid-template-columns:1fr}.modal-card{padding:15px}.topbar{align-items:flex-start}.top-actions{justify-content:flex-end}}
@media(min-width:1500px){body[data-device="tv"]{font-size:18px}body[data-device="tv"] main{max-width:1800px}body[data-device="tv"] .chart-wrap{height:460px}}

.compare-selectors{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin:18px 0}.compare-selectors label{display:flex;flex-direction:column;gap:7px;color:#a8b7c0;font-size:11px}.compare-selectors select,.compare-selectors input{width:100%}.comparison-columns{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin-top:14px}.compare-country{padding:16px;min-width:0}.compare-country h4{font-size:18px;margin:0 0 4px}.compare-capital{color:#91a2ac;font-size:11px;margin-bottom:12px}.compare-group-title{color:var(--mint);font:10px 'DM Mono';letter-spacing:1.2px;margin:16px 0 8px;padding-bottom:7px;border-bottom:1px solid var(--line)}.compare-metric{display:flex;justify-content:space-between;align-items:center;gap:10px;padding:10px 0;border-bottom:1px solid #22313c}.compare-metric span{font-size:11px;color:#a9bac4}.compare-metric strong{display:block;font-size:12px;text-align:right;overflow-wrap:anywhere}.compare-metric small{display:block;color:#81919c;font-size:9px;text-align:right;margin-top:3px}.compare-badge{display:inline-block;margin-top:4px;padding:3px 6px;border-radius:4px;background:#1a3b32;color:#8ce4c5;font:9px 'DM Mono'}.compare-badge.neutral{background:#263640;color:#b9c8d0}.compare-badge.loss{background:#38252a;color:#f0a2a2}
@media(max-width:700px){.compare-selectors,.comparison-columns{grid-template-columns:1fr}}
</style></head><body>
<div class="shell">
<aside class="sidebar"><div class="brand">◈ <b>Military and Economy</b><small>INFORMATIONS</small></div>
<div class="side-label">NAWIGACJA</div><a class="nav active" data-page="dashboard" href="#dashboard">▦ &nbsp; Panel główny</a><a class="nav" data-page="country" href="#country">◎ &nbsp; Profil państwa</a><a class="nav" data-page="comparison" href="#comparison">⇄ &nbsp; Porównanie państw</a><a class="nav" data-page="markets" href="#markets">▥ &nbsp; Giełdy</a><a class="nav" data-page="currency" href="#currency">¤ &nbsp; Waluty</a><a class="nav" data-page="history" href="#history">◷ &nbsp; Historia</a><a class="nav" data-page="settings" href="#settings">⚙ &nbsp; Ustawienia</a>
<div class="note">● SYSTEM ONLINE<small>Dane publiczne • projekt edukacyjny</small></div></aside>
<main id="top"><header class="topbar"><div class="top-title"><button type="button" class="gear-button" id="open-settings" title="Ustawienia profilu" aria-label="Ustawienia profilu">⚙</button><div><div class="eyebrow">MILITARY AND ECONOMY INFORMATIONS</div><div id="profile-label" class="muted">Nie zalogowano</div></div></div><div class="top-actions"><button type="button" id="logout-button">WYLOGUJ</button><div class="status">● INTERFEJS GOTOWY</div></div></header>
<div class="page-view active" data-view="dashboard"><section class="hero"><div><div class="eyebrow">GLOBAL COUNTRY EXPLORER</div><h1 style="font-size:clamp(28px,4vw,48px);margin:10px 0 16px">Military &amp; Economy Intelligence</h1><h2>Analizuj państwa.<br><em>Odkrywaj dane.</em></h2><p>Publiczne dane o ludności, gospodarce, wydatkach wojskowych, personelu i ogólnych instytucjach obronnych.</p></div><div class="hero-mark">M&<span>◈</span>E-AI</div></section>
</div>
<div class="page-view" data-view="country"><section class="selector panel"><div><div class="eyebrow">OBSZAR ANALIZY</div><h3>Wybierz państwo</h3><span class="muted" id="country-count">Wczytywanie listy państw...</span></div><div class="country-controls"><select id="country"><option value="PL">Polska</option></select><div class="country-autocomplete"><input id="country-search" type="search" autocomplete="off" placeholder="Wpisz nazwę kraju…" aria-label="Wyszukaj kraj"><div id="country-suggestions" class="country-suggestions" hidden></div></div></div></section><section id="overview"><div class="section-head"><div><div class="eyebrow">PUBLIC DATA OVERVIEW</div><h3 id="country-title">Polska</h3><span class="muted" id="country-data-status">Wczytywanie danych…</span><button id="country-refresh" type="button" style="margin-top:7px">ODŚWIEŻ DANE</button></div><span class="live">● WORLD BANK</span></div>
<div class="stats">
<article class="stat panel"><span class="stat-icon">◎</span><small>POPULACJA</small><strong id="population">—</strong><span class="muted" id="population-year">Ładowanie</span></article>
<article class="stat panel"><span class="stat-icon">$</span><small>PKB (USD)</small><strong id="gdp">—</strong><span class="muted" id="gdp-year">Ładowanie</span></article>
<article class="stat panel"><span class="stat-icon">▤</span><small>WYDATKI WOJSKOWE / PKB</small><strong id="defense">—</strong><span class="muted" id="defense-year">Ładowanie</span></article>
<article class="stat panel"><span class="stat-icon">♙</span><small id="personnel-label">PERSONEL W CZYNNEJ SŁUŻBIE</small><strong id="personnel">—</strong><span class="muted" id="personnel-year">Ładowanie</span><span class="muted" id="personnel-definition"></span></article></div>
<div class="stats">
<article class="stat panel"><span class="stat-icon">▣</span><small>WYDATKI WOJSKOWE (USD)</small><strong id="military-spending">—</strong><span class="muted" id="military-spending-year">Ładowanie</span></article>
<article class="stat panel"><span class="stat-icon">♙</span><small>PERSONEL / 1000 MIESZKAŃCÓW</small><strong id="personnel-ratio">—</strong><span class="muted">Wskaźnik orientacyjny</span></article>
<article class="stat panel"><span class="stat-icon">⌖</span><small>STOLICA</small><strong id="capital">—</strong><span class="muted">Dane World Bank</span></article>
<article class="stat panel"><span class="stat-icon">▦</span><small>POWIERZCHNIA (KM²)</small><strong id="land-area">—</strong><span class="muted" id="land-area-year">Ładowanie</span></article></div><p class="source-line">Dane obronne: <a href="https://www.sipri.org/databases/milex" target="_blank" rel="noopener">SIPRI — wydatki wojskowe</a> · <a href="https://ourworldindata.org/grapher/military-personnel" target="_blank" rel="noopener">Our World in Data — personel</a> · <a href="https://datahelpdesk.worldbank.org/knowledgebase/articles/889392" target="_blank" rel="noopener">World Bank API</a>. Brak danych nie jest zamieniany na zero.</p></section>
</div><div class="page-view" data-view="country"><section class="panel" style="padding:20px;margin-top:24px"><div class="eyebrow">PROFIL PAŃSTWA</div><h3>Informacje ogólne</h3><div class="details" style="margin-top:14px"><div><small>REGION</small><b id="region">—</b></div><div><small>GRUPA DOCHODOWA</small><b id="income-level">—</b></div></div><p class="desc">Raport obejmuje ludność, gospodarkę, wydatki wojskowe, personel wojskowy, powierzchnię i podstawowe informacje o państwie. Wartości pochodzą z publicznych baz danych; rok obserwacji jest wyświetlany przy każdym wskaźniku. Seria IISS/World Bank kończy się na 2020 r.; aplikacja porównuje ją z odrębną serią Correlates of War, której dane sięgają 2022 r., i pokazuje nowszą obserwację, jeśli jest dostępna. Wskaźnik dotyczy personelu w czynnej służbie, a nie rezerw; zakres formacji uwzględnianych przez źródła jest różny, dlatego źródło i rok są wyświetlane przy liczbie. Wskaźnik personelu na 1000 mieszkańców jest liczony tylko wtedy, gdy oba pomiary pochodzą z tego samego roku.</p><p class="disclaimer">Dane mogą być niepełne lub opóźnione. Wydatki wojskowe i liczebność personelu są wskaźnikami ogólnymi, a nie opisem gotowości lub rozmieszczenia sił.</p></section>
<section class="panel" style="padding:20px;margin-top:24px"><div class="eyebrow">STRUKTURA OBRONNA — W UJĘCIU OGÓLNYM</div><h3>Główne obszary działalności</h3><div class="grid" style="margin-top:14px"><article class="item panel"><h4>Siły lądowe</h4><p class="desc">Odpowiadają ogólnie za zadania obronne na obszarze lądowym.</p></article><article class="item panel"><h4>Siły powietrzne</h4><p class="desc">Zajmują się ochroną przestrzeni powietrznej, transportem i wsparciem ratownictwa.</p></article><article class="item panel"><h4>Siły morskie</h4><p class="desc">W państwach nadmorskich wspierają bezpieczeństwo morskie i ochronę żeglugi.</p></article><article class="item panel"><h4>Wsparcie i logistyka</h4><p class="desc">Obejmują łączność, szkolenie, opiekę medyczną, transport i utrzymanie infrastruktury.</p></article></div></section><section class="panel" style="padding:22px;margin-top:24px" id="economy"><div class="eyebrow">ECONOMIC INTELLIGENCE / WORLD BANK</div><h3>Rozbudowany profil gospodarki</h3><p class="desc">Poniższe wartości są pobierane z publicznych szeregów danych Banku Światowego. Każda liczba ma własny rok obserwacji. Różne wskaźniki mogą pochodzić z różnych lat — nie należy traktować ich jako jednego pomiaru w tym samym czasie.</p><div class="economy-grid" id="economy-grid"><div class="economy-card panel"><small>STATUS DANYCH</small><strong>Wczytywanie…</strong><span class="muted">Łączenie z World Bank API</span></div></div><div class="source-line">Źródło: <a href="https://data.worldbank.org/" target="_blank" rel="noopener">World Bank Open Data</a> · <a href="https://datahelpdesk.worldbank.org/knowledgebase/articles/889392" target="_blank" rel="noopener">dokumentacja API</a>. Brak wartości oznacza brak dostępnej obserwacji, a nie zero.</div></section></div>
<div class="page-view" data-view="comparison"><section class="panel comparison-panel" id="comparison" style="padding:22px;margin-top:24px">
<div class="eyebrow">COUNTRY COMPARISON</div><h3>Porównanie państw</h3>
<p class="desc">Wybierz dwa państwa. Dane są zestawiane wskaźnik po wskaźniku. „Przewaga” oznacza wyłącznie lepszy wynik według kierunku danego wskaźnika, a nie ogólną ocenę państwa. Przy wskaźnikach neutralnych pokazujemy, które państwo ma większą wartość.</p>
<div class="compare-selectors">
 <label><span>Pierwsze państwo</span><input id="compare-country-a-search" type="text" list="compare-country-a-options" autocomplete="off" placeholder="Wpisz nazwę państwa, np. Polska"><datalist id="compare-country-a-options"></datalist><select id="compare-country-a" aria-hidden="true" tabindex="-1" style="display:none"></select></label>
 <label><span>Drugie państwo</span><input id="compare-country-b-search" type="text" list="compare-country-b-options" autocomplete="off" placeholder="Wpisz nazwę państwa, np. Niemcy"><datalist id="compare-country-b-options"></datalist><select id="compare-country-b" aria-hidden="true" tabindex="-1" style="display:none"></select></label>
</div>
<div id="comparison-status" class="muted" style="margin:12px 0">Wybierz dwa państwa, aby rozpocząć porównanie.</div><button id="comparison-refresh" type="button">ODŚWIEŻ DANE OBU PAŃSTW</button>
<div id="comparison-columns" class="comparison-columns"></div>
</section></div>
<div class="page-view" data-view="markets"><section class="panel" id="markets" style="padding:22px;margin-top:24px">
<div class="eyebrow">GLOBAL EQUITY MARKETS</div><h3>Giełdy i notowania spółek</h3>
<p class="desc">Wyszukuj około 49 tys. spółek z ponad 80 giełd i około 97 krajów, a także dodatkowe wpisy z katalogów Nasdaq Trader i SEC. Wykresy pokazują dostępne historyczne notowania dzienne.</p>
<div class="market-search"><input id="stock-query" autocomplete="off" placeholder="Wpisz nazwę firmy lub ticker, np. Apple / AAPL"><button id="stock-search-button" type="button">SZUKAJ</button><div id="stock-suggestions" class="suggestions" hidden></div></div>
<div id="stock-status" class="muted">Wyszukiwarka międzynarodowa + globalny katalog ok. 49 tys. spółek z ponad 80 giełd, katalogi Nasdaq, NYSE i SEC. Bez płatnego klucza API.</div>
<div id="stock-detail" class="stock-detail panel"><div class="section-head"><div><div class="eyebrow">PROFIL SPÓŁKI</div><h3 id="stock-title">—</h3></div><span class="live" id="stock-symbol">—</span></div><div class="stock-meta" id="stock-meta"></div><div class="chart-wrap"><canvas id="stock-chart" aria-label="Wykres historycznych cen akcji"></canvas><div id="stock-tooltip" class="chart-tooltip" hidden></div></div><div id="stock-chart-note" class="market-disclaimer"></div></div>
<div class="market-panels"><div class="mover-list"><b>Największe wzrosty na rynku</b><div id="stock-gainers" class="muted">Pobieranie…</div></div><div class="mover-list"><b>Największe spadki na rynku</b><div id="stock-losers" class="muted">Pobieranie…</div></div></div><p class="market-disclaimer">Ranking wzrostów i spadków bazuje na rzeczywistych dziennych zmianach kursów (kurs względem poprzedniego zamknięcia), niezależnie od wyszukiwań użytkowników. Dostępny bezpłatny ranking obejmuje rynek USA i może być opóźniony. Ostatnia aktualizacja: <span id="stock-movers-updated">—</span>.</p>
<p class="market-disclaimer">Wyszukiwarka łączy Yahoo Finance, globalny katalog referencyjny tickerów (około 49 tys. spółek), katalog Nasdaq Trader oraz katalog emitentów SEC. Globalny katalog służy do odnajdywania nazw i symboli — nie dostarcza cen. Wykres pojawi się tylko wtedy, gdy dostawca notowań udostępnia historię dla danego symbolu. Dane rynkowe mogą być opóźnione i nie są gwarantowane jako czasu rzeczywistego.</p>
</section></div>
<div class="page-view" data-view="currency"><section class="panel" id="currency" style="padding:22px;margin-top:24px"><div class="eyebrow">FOREIGN EXCHANGE</div><h3>Kursy walut</h3><p class="desc">Wybierz walutę bazową i docelową lub wpisz kod waluty albo nazwę kraju. Dane referencyjne Europejskiego Banku Centralnego przez Frankfurter API, nie notowania transakcyjne na żywo.</p><div class="currency-controls"><select id="currency-base"></select><input id="currency-base-search" list="currency-options-base" placeholder="Wpisz walutę lub kraj bazowy"><datalist id="currency-options-base"></datalist><select id="currency-quote"></select><input id="currency-quote-search" list="currency-options-quote" placeholder="Wpisz walutę lub kraj docelowy"><datalist id="currency-options-quote"></datalist></div><button id="currency-load" type="button">POKAŻ KURS I WYKRES</button><div id="currency-value" class="stock-meta"></div><div id="currency-detail"><div class="chart-wrap"><canvas id="currency-chart"></canvas></div></div><div class="market-panels"><div class="mover-list"><b>Waluty najmocniejsze względem EUR (ostatni okres)</b><div id="fx-gainers" class="muted">Pobieranie…</div></div><div class="mover-list"><b>Waluty najsłabsze względem EUR (ostatni okres)</b><div id="fx-losers" class="muted">Pobieranie…</div></div></div><p class="market-disclaimer">Zmiany historyczne nie stanowią prognozy ani rekomendacji inwestycyjnej.</p></section></div>
<div class="page-view" data-view="counter"><section class="panel" id="counter" style="padding:22px;margin-top:24px">
<div class="eyebrow">COUNTER / ESTIMATOR</div><h3>Counter — orientacyjna wycena przedmiotu</h3>
<p class="desc">Dodaj zdjęcie, a moduł OCR spróbuje odczytać widoczne napisy, etykiety, markę i numer modelu. Następnie wpisz lub popraw nazwę i opisz stan. Wycena porównuje publiczne oferty z kilku serwisów (w tym Allegro, OLX i eBay, jeśli są indeksowane przez wyszukiwarki). Sam obraz nie gwarantuje rozpoznania przedmiotu.</p>
<div class="counter-grid"><div><label for="counter-photo">Zdjęcie przedmiotu</label><input id="counter-photo" type="file" accept="image/png,image/jpeg,image/webp"><img id="counter-preview" alt="Podgląd przedmiotu" hidden style="max-width:100%;max-height:240px;object-fit:contain;margin-top:10px;border-radius:8px;border:1px solid var(--line)"><div id="counter-ocr-status" class="counter-ocr">Po dodaniu zdjęcia spróbuję odczytać tekst z etykiet.</div></div><div><label for="counter-name">Co chcesz wycenić? (nazwa, marka, model)</label><input id="counter-name" maxlength="180" placeholder="Np. PlayStation 5 Slim 1 TB"><label for="counter-condition" style="display:block;margin-top:12px">Stan przedmiotu</label><select id="counter-condition"><option value="nowy">Nowy / nieużywany</option><option value="bardzo dobry">Bardzo dobry</option><option value="dobry" selected>Dobry</option><option value="zadowalający">Zadowalający / widoczne ślady</option><option value="uszkodzony">Uszkodzony / do naprawy</option></select><label for="counter-notes" style="display:block;margin-top:12px">Opis stanu, wyposażenia i wad</label><textarea id="counter-notes" rows="4" maxlength="1000" placeholder="Np. działa bez problemów, drobne rysy, komplet kabli, pudełko..."></textarea><button id="counter-estimate" type="button" style="margin-top:12px">OSZACUJ WARTOŚĆ</button></div></div>
<div id="counter-result" class="counter-result" aria-live="polite"></div><p class="market-disclaimer">Wycena jest orientacyjna, nie jest gwarancją ceny sprzedaży. Oferty internetowe mogą być cenami ofertowymi, a nie faktycznymi cenami transakcji. Nie wyceniamy broni, amunicji, alkoholu, tytoniu, narkotyków ani leków.</p></section>
</div>
<div class="page-view" data-view="studio"><section class="panel" id="studio" style="padding:22px"><div class="eyebrow">AI STUDIO / SCENARIO LAB</div><h3>AI Studio — symulacje i generowanie obrazów</h3><p class="desc">Twórz edukacyjne scenariusze gospodarcze, giełdowe i zagregowane scenariusze budżetowe. Każda symulacja zapisuje się na Twoim koncie i można ją później otworzyć z historii. Wyniki są modelami matematycznymi opartymi na założeniach, nie prognozami.</p><div class="ai-card panel" id="aero-simulator">
<h4>Symulacja obrazkowa — aerodynamika Formuły 1</h4>
<p class="desc">Ustaw prędkość i kąt skrzydła, aby zobaczyć uproszczony model przepływu powietrza oraz orientacyjne siły aerodynamiczne. To model edukacyjny, nie obliczenia CFD ani dane konkretnego zespołu.</p>
<label for="aero-speed">Prędkość: <b id="aero-speed-value">250 km/h</b></label>
<input id="aero-speed" type="range" min="80" max="360" step="5" value="250">
<label for="aero-wing">Kąt tylnego skrzydła: <b id="aero-wing-value">12°</b></label>
<input id="aero-wing" type="range" min="0" max="20" step="1" value="12">
<div class="aero-visual" style="margin-top:12px;background:#08121a;border:1px solid #293a44;border-radius:10px;padding:8px">
<svg id="aero-svg" viewBox="0 0 760 260" role="img" aria-label="Schemat samochodu Formuły 1 i linii przepływu powietrza" style="width:100%;height:auto;display:block">
<defs><marker id="aero-arrow" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L6,3 L0,6" fill="#69e0bd"/></marker></defs>
<g id="aero-streams" fill="none" stroke="#69e0bd" stroke-width="2" opacity=".8"><path d="M15 48 C180 48 220 50 320 65 S570 55 740 45" marker-end="url(#aero-arrow)"/><path d="M15 88 C180 88 230 82 310 90 S580 85 740 80" marker-end="url(#aero-arrow)"/><path d="M15 205 C180 205 230 200 310 190 S580 200 740 210" marker-end="url(#aero-arrow)"/></g>
<g transform="translate(0,0)" fill="#b9c8d0" stroke="#eaf1f5" stroke-width="2"><path d="M160 163 L240 158 L282 140 L352 134 L390 115 L475 117 L512 136 L585 142 L630 154 L630 168 L565 172 L520 165 L450 165 L390 178 L285 178 L240 170 L160 174 Z"/><path d="M365 135 L390 101 L468 104 L492 136 Z" fill="#526b79"/><path d="M260 146 L278 117 L293 117 L290 148 Z" fill="#69e0bd"/><path d="M510 130 L520 104 L538 105 L534 139 Z" fill="#69e0bd"/><path d="M600 145 L655 143 L655 153 L600 157 Z" fill="#69e0bd"/></g>
<g fill="#071018" stroke="#8da2ad" stroke-width="3"><circle cx="275" cy="177" r="26"/><circle cx="535" cy="170" r="26"/></g>
<g id="aero-wing-shape" stroke="#69e0bd" stroke-width="6" stroke-linecap="round"><path d="M606 124 L654 112"/></g>
<text x="20" y="24" fill="#9aabb5" font-size="13">PRZEPŁYW POWIETRZA →</text><text x="20" y="246" fill="#9aabb5" font-size="12">Schemat poglądowy • nie odwzorowuje geometrii prawdziwego bolidu</text>
</svg></div>
<div class="details" style="margin-top:12px"><div><small>OPÓR AERODYNAMICZNY</small><b id="aero-drag">—</b></div><div><small>DOCISK AERODYNAMICZNY</small><b id="aero-downforce">—</b></div><div><small>CIŚNIENIE DYNAMICZNE</small><b id="aero-pressure">—</b></div></div>
<button id="aero-save" type="button" style="margin-top:12px">ZAPISZ SYMULACJĘ W HISTORII</button><div class="muted" id="aero-status" style="margin-top:8px">Zmień suwaki, aby aktualizować model.</div>
</div>
<div class="ai-grid"><div class="ai-card panel"><h4>Symulator scenariuszy</h4><label for="sim-type">Rodzaj symulacji</label><select id="sim-type"><option value="gdp">Wzrost gospodarki / PKB</option><option value="stock">Scenariusz wartości akcji</option><option value="inflation">Inflacja i siła nabywcza</option><option value="defense">Zagregowany budżet obronny państwa</option></select><label for="sim-start">Wartość początkowa (liczba)</label><input id="sim-start" type="number" min="0.01" step="any" value="1000000000"><label for="sim-rate">Roczna zmiana (%)</label><input id="sim-rate" type="number" step="0.1" value="3"><label for="sim-years">Liczba lat</label><select id="sim-years"><option>1</option><option>3</option><option selected>5</option><option>10</option><option>15</option><option>20</option></select><label for="sim-title">Nazwa scenariusza</label><input id="sim-title" maxlength="100" placeholder="Np. Umiarkowany wzrost 5 lat"><button id="run-simulation" type="button" style="margin-top:12px">URUCHOM I ZAPISZ SYMULACJĘ</button></div><div class="ai-card panel"><h4>Generator obrazów AI</h4><label for="image-prompt">Opisz obraz, który chcesz wygenerować</label><textarea id="image-prompt" rows="5" maxlength="800" placeholder="Np. futurystyczne miasto nad morzem, styl realistycznej ilustracji..."></textarea><label for="image-style">Styl obrazu</label><select id="image-style"><option value="photorealistic">Fotorealistyczny</option><option value="digital art">Digital art</option><option value="cinematic concept art">Koncepcyjny / filmowy</option><option value="3d render">Render 3D</option><option value="watercolor illustration">Akwarela</option></select><button id="generate-site-image" type="button" style="margin-top:12px">GENERUJ OBRAZ</button><div id="image-generation-status" class="muted" style="margin-top:10px">Generator korzysta z bezpłatnego, limitowanego endpointu zewnętrznego; może być przeciążony lub czasowo niedostępny.</div><img id="generated-image" class="generated-image" alt="Wygenerowany obraz" hidden></div></div><div id="simulation-output" class="ai-result" hidden></div><canvas id="simulation-chart" class="sim-chart" hidden></canvas><div class="section-head" style="margin-top:24px"><div><div class="eyebrow">SAVED SIMULATIONS</div><h3>Historia symulacji</h3></div><button id="sim-history-refresh" type="button">ODŚWIEŻ HISTORIĘ</button></div><div id="simulation-history" class="sim-history"><span class="muted">Zaloguj się, aby zobaczyć zapisane symulacje.</span></div></section></div><div class="page-view" data-view="settings"><section class="panel" style="padding:22px;margin-top:24px"><div class="eyebrow">PROFILE SETTINGS</div><h3>Ustawienia</h3><div class="settings-row" style="margin:18px 0"><label for="language-select">Język strony:</label><select id="language-select" class="language-select" aria-label="Język strony"><option value="pl">Polski</option><option value="en">English</option><option value="de">Deutsch</option><option value="es">Español</option><option value="zh">中文</option><option value="fr">Français</option><option value="pt">Português</option><option value="ru">Русский</option><option value="ja">日本語</option><option value="it">Italiano</option><option value="ar">العربية</option></select></div><div class="profile-tools"><img id="avatar-preview" alt="Zdjęcie profilowe" src="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 48 48'%3E%3Ccircle cx='24' cy='24' r='24' fill='%23263740'/%3E%3Ctext x='24' y='31' text-anchor='middle' fill='white' font-size='20'%3E?%3C/text%3E%3C/svg%3E"><input id="avatar-file" type="file" accept="image/png,image/jpeg,image/webp"><button id="avatar-save" type="button">ZAPISZ ZDJĘCIE</button></div><div class="settings-row"><label for="device-mode">Układ urządzenia:</label><select id="device-mode"><option value="auto">Automatyczny</option><option value="computer">Komputer</option><option value="phone">Telefon</option><option value="tablet">Tablet</option><option value="tv">Telewizor</option></select><button id="device-save" type="button">ZASTOSUJ</button></div><p class="muted">Wybrany język jest zapisywany w tej przeglądarce i stosowany w całym interfejsie.</p></section></div><div class="page-view" data-view="history"><section class="panel" id="history" style="padding:22px;margin-top:24px"><div class="section-head"><div><div class="eyebrow">PERSONAL ACTIVITY</div><h3>Historia wyszukiwania</h3></div><button id="history-refresh" type="button">ODŚWIEŻ</button></div><div id="history-list" class="history-list"><span class="muted">Zaloguj się, aby zobaczyć historię.</span></div></section></div>
<div class="page-view" data-view="assistant"><section class="lower"><article class="panel assistant" id="assistant"><div class="assistant-title"><div><div class="eyebrow">INTERFEJS KONWERSACYJNY</div><h3>✳ M&E-AI Assistant</h3></div><span class="live">BETA</span></div>
<div class="chatlog" id="chatlog"><div class="bubble bot">Witaj w M&E-AI. Zadaj pytanie — w razie potrzeby asystent sam sprawdzi dostępne informacje w internecie. Możesz też wpisać działanie matematyczne.</div></div><form id="chatform"><input id="question" placeholder="Zapytaj M&E-AI lub wpisz działanie, np. 125*1.23" required><button>WYŚLIJ ↗</button></form></article></section></div>
<footer>Military and Economy Informations <span>Projekt edukacyjny • dane mogą być niepełne lub opóźnione</span><a href="https://data.worldbank.org/" target="_blank" rel="noopener">WORLD BANK DATA ↗</a></footer>
</main></div>
<div id="auth-cover" class="auth-cover"><div class="auth-card"><div class="eyebrow">MILITARY AND ECONOMY INFORMATIONS / SECURE ACCESS</div><h2>Witaj na Military and Economy Informations</h2><p>Załóż konto lub zaloguj się, aby korzystać z giełdy, wyszukiwania internetowego i własnej historii.</p><div class="auth-actions"><button id="show-login" type="button">ZALOGUJ SIĘ</button><button id="show-register" type="button" style="background:#263640;color:#eaf1f5">STWÓRZ KONTO</button></div><form id="auth-form"><input id="auth-username" autocomplete="username" minlength="3" maxlength="32" placeholder="Nazwa użytkownika" required><input id="auth-password" type="password" autocomplete="current-password" minlength="10" maxlength="128" placeholder="Hasło (min. 10 znaków)" required><input id="auth-confirm" class="auth-hidden" type="password" autocomplete="new-password" minlength="10" maxlength="128" placeholder="Powtórz hasło"><button id="auth-submit" type="submit" style="width:100%;margin-top:8px">ZALOGUJ SIĘ</button></form><div id="auth-error" class="auth-error"></div><p class="market-disclaimer">Logowanie odbywa się wyłącznie przez nazwę użytkownika i hasło. Hasła są przechowywane jako bezpieczne skróty PBKDF2, a nie zwykły tekst. Nie używaj hasła z innych ważnych kont.</p></div></div>
<div class="modal-backdrop" id="settings-modal"><div class="modal-card settings-modal"><div class="modal-head"><div><div class="eyebrow">PROFILE SETTINGS</div><h3>Ustawienia profilu</h3></div><button class="modal-close" id="close-settings" type="button">ZAMKNIJ ✕</button></div><div class="settings-row"><label for="language-select-modal">Język strony i odpowiedzi:</label><select id="language-select-modal" class="language-select"><option value="pl">Polski</option><option value="en">English</option><option value="de">Deutsch</option><option value="es">Español</option><option value="zh">中文</option><option value="fr">Français</option><option value="pt">Português</option><option value="ru">Русский</option><option value="ja">日本語</option><option value="it">Italiano</option><option value="ar">العربية</option></select></div><p class="muted" style="margin:14px 0">Ustawienia języka, zdjęcie konta i układ urządzenia możesz zmienić w zakładce Ustawienia.</p><button id="settings-tab-link" type="button">OTWÓRZ ZAKŁADKĘ USTAWIENIA</button></div></div>

<script>
const $=id=>document.getElementById(id), country=$('country');
let activeUsername='';function showPage(name){document.querySelectorAll('.page-view').forEach(v=>v.classList.toggle('active',v.dataset.view===name));document.querySelectorAll('.nav[data-page]').forEach(a=>a.classList.toggle('active',a.dataset.page===name));if(name==='history'){loadHistory();loadImageHistory();}if(name==='comparison')loadComparison();if(name==='country')loadCountry();if(name==='markets')loadMovers();history.replaceState(null,'','#'+name);window.scrollTo({top:0,behavior:'smooth'});}
$('open-settings').addEventListener('click',()=>{$('language-select-modal').value=currentLanguage;$('settings-modal').classList.add('open');});$('close-settings').addEventListener('click',()=>$('settings-modal').classList.remove('open'));$('settings-modal').addEventListener('click',e=>{if(e.target===$('settings-modal'))$('settings-modal').classList.remove('open');});$('settings-tab-link').addEventListener('click',()=>{$('settings-modal').classList.remove('open');showPage('settings');});$('language-select-modal').addEventListener('change',e=>applyLanguage(e.target.value));
document.querySelectorAll('.nav[data-page]').forEach(a=>a.addEventListener('click',e=>{e.preventDefault();showPage(a.dataset.page);}));
const LANGUAGE_NAMES={pl:'Polski',en:'English',de:'Deutsch',es:'Español',zh:'中文',fr:'Français',pt:'Português',ru:'Русский',ja:'日本語',it:'Italiano',ar:'العربية'};
const UI_TEXT={
 'NAWIGACJA':{en:'NAVIGATION',de:'NAVIGATION',es:'NAVEGACIÓN',zh:'导航',fr:'NAVIGATION',pt:'NAVEGAÇÃO',ru:'НАВИГАЦИЯ',ja:'ナビゲーション',it:'NAVIGAZIONE',ar:'التنقل'},
 'Panel główny':{en:'Dashboard',de:'Übersicht',es:'Panel principal',zh:'主面板',fr:'Tableau de bord',pt:'Painel principal',ru:'Главная панель',ja:'メインパネル',it:'Pannello principale',ar:'لوحة التحكم'},
 'Profil państwa':{en:'Country profile',de:'Länderprofil',es:'Perfil del país',zh:'国家概况',fr:'Profil du pays',pt:'Perfil do país',ru:'Профиль страны',ja:'国のプロフィール',it:'Profilo del paese',ar:'ملف الدولة'},
 'Gospodarka':{en:'Economy',de:'Wirtschaft',es:'Economía',zh:'经济',fr:'Économie',pt:'Economia',ru:'Экономика',ja:'経済',it:'Economia',ar:'الاقتصاد'},
 'Giełdy':{en:'Markets',de:'Börsen',es:'Mercados',zh:'股市',fr:'Marchés',pt:'Mercados',ru:'Биржи',ja:'市場',it:'Mercati',ar:'الأسواق'},
 'Internet':{en:'Web search',de:'Internetsuche',es:'Internet',zh:'网络搜索',fr:'Recherche web',pt:'Pesquisa na web',ru:'Поиск в интернете',ja:'ウェブ検索',it:'Ricerca web',ar:'بحث الويب'},
 'Historia':{en:'History',de:'Verlauf',es:'Historial',zh:'历史记录',fr:'Historique',pt:'Histórico',ru:'История',ja:'履歴',it:'Cronologia',ar:'السجل'},
 'Asystent M&E-AI':{en:'M&E-AI Assistant',de:'M&E-AI-Assistent',es:'Asistente M&E-AI',zh:'M&E-AI 助手',fr:'Assistant M&E-AI',pt:'Assistente M&E-AI',ru:'Ассистент M&E-AI',ja:'M&E-AI アシスタント',it:'Assistente M&E-AI',ar:'مساعد M&E-AI'},
 'Dane publiczne • projekt edukacyjny':{en:'Public data • educational project',de:'Öffentliche Daten • Bildungsprojekt',es:'Datos públicos • proyecto educativo',zh:'公开数据 • 教育项目',fr:'Données publiques • projet éducatif',pt:'Dados públicos • projeto educativo',ru:'Открытые данные • учебный проект',ja:'公開データ • 教育プロジェクト',it:'Dati pubblici • progetto educativo',ar:'بيانات عامة • مشروع تعليمي'},
 'Nie zalogowano':{en:'Not logged in',de:'Nicht angemeldet',es:'No has iniciado sesión',zh:'未登录',fr:'Non connecté',pt:'Não conectado',ru:'Не выполнен вход',ja:'未ログイン',it:'Non hai effettuato l’accesso',ar:'لم يتم تسجيل الدخول'},
 'WYLOGUJ':{en:'LOG OUT',de:'ABMELDEN',es:'CERRAR SESIÓN',zh:'退出登录',fr:'DÉCONNEXION',pt:'SAIR',ru:'ВЫЙТИ',ja:'ログアウト',it:'ESCI',ar:'تسجيل الخروج'},
 '● INTERFEJS GOTOWY':{en:'● INTERFACE READY',de:'● OBERFLÄCHE BEREIT',es:'● INTERFAZ LISTA',zh:'● 界面已就绪',fr:'● INTERFACE PRÊTE',pt:'● INTERFACE PRONTA',ru:'● ИНТЕРФЕЙС ГОТОВ',ja:'● インターフェース準備完了',it:'● INTERFACCIA PRONTA',ar:'● الواجهة جاهزة'},
 'Analizuj państwa.':{en:'Analyze countries.',de:'Länder analysieren.',es:'Analiza países.',zh:'分析国家。',fr:'Analysez les pays.',pt:'Analise países.',ru:'Анализируйте страны.',ja:'国を分析する。',it:'Analizza i paesi.',ar:'حلّل الدول.'},
 'Odkrywaj dane.':{en:'Explore data.',de:'Daten entdecken.',es:'Explora los datos.',zh:'探索数据。',fr:'Explorez les données.',pt:'Explore os dados.',ru:'Изучайте данные.',ja:'データを発見する。',it:'Esplora i dati.',ar:'اكتشف البيانات.'},
 'Wybierz państwo':{en:'Select a country',de:'Land auswählen',es:'Selecciona un país',zh:'选择国家',fr:'Choisir un pays',pt:'Escolha um país',ru:'Выберите страну',ja:'国を選択',it:'Seleziona un paese',ar:'اختر دولة'},
 'Wybierz państwo z podpowiedzi listy lub wpisz pełną nazwę.':{en:'Choose a country from the suggestions or enter its full name.',de:'Wähle ein Land aus den Vorschlägen oder gib den vollständigen Namen ein.',es:'Elige un país de las sugerencias o escribe su nombre completo.',zh:'请从建议中选择国家，或输入完整名称。',fr:'Choisissez un pays dans les suggestions ou saisissez son nom complet.',pt:'Escolha um país nas sugestões ou digite o nome completo.',ru:'Выберите страну из подсказок или введите полное название.',ja:'候補から国を選ぶか、正式名称を入力してください。',it:'Scegli un paese dai suggerimenti o inserisci il nome completo.',ar:'اختر دولة من الاقتراحات أو أدخل اسمها الكامل.'},
 'Brak historii do narysowania':{en:'No price history to display',de:'Keine Kursdaten zum Anzeigen',es:'No hay historial de precios',zh:'没有可显示的价格历史',fr:'Aucun historique de cours à afficher',pt:'Não há histórico de preços',ru:'Нет истории котировок для отображения',ja:'表示できる価格履歴がありません',it:'Nessuno storico prezzi da visualizzare',ar:'لا يوجد سجل أسعار للعرض'},
 'POPULACJA':{en:'POPULATION',de:'BEVÖLKERUNG',es:'POBLACIÓN',zh:'人口',fr:'POPULATION',pt:'POPULAÇÃO',ru:'НАСЕЛЕНИЕ',ja:'人口',it:'POPOLAZIONE',ar:'السكان'},
 'PKB (USD)':{en:'GDP (USD)',de:'BIP (USD)',es:'PIB (USD)',zh:'国内生产总值（美元）',fr:'PIB (USD)',pt:'PIB (USD)',ru:'ВВП (USD)',ja:'GDP (USD)',it:'PIL (USD)',ar:'الناتج المحلي (دولار)'},
 'WYDATKI WOJSKOWE / PKB':{en:'MILITARY SPENDING / GDP',de:'MILITÄRAUSGABEN / BIP',es:'GASTO MILITAR / PIB',zh:'军费 / GDP',fr:'DÉPENSES MILITAIRES / PIB',pt:'GASTOS MILITARES / PIB',ru:'ВОЕННЫЕ РАСХОДЫ / ВВП',ja:'軍事費 / GDP',it:'SPESE MILITARI / PIL',ar:'الإنفاق العسكري / الناتج'},
 'PERSONEL WOJSKOWY':{en:'MILITARY PERSONNEL',de:'MILITÄRPERSONAL',es:'PERSONAL MILITAR',zh:'军事人员',fr:'PERSONNEL MILITAIRE',pt:'PESSOAL MILITAR',ru:'ВОЕННЫЙ ПЕРСОНАЛ',ja:'軍人',it:'PERSONALE MILITARE',ar:'الأفراد العسكريون'},
 'Wydatki wojskowe':{en:'Military spending',de:'Militärausgaben',es:'Gasto militar',zh:'军事支出',fr:'Dépenses militaires',pt:'Gastos militares',ru:'Военные расходы',ja:'軍事支出',it:'Spese militari',ar:'الإنفاق العسكري'},
 'Rozbudowany profil gospodarki':{en:'Expanded economic profile',de:'Erweitertes Wirtschaftsprofil',es:'Perfil económico ampliado',zh:'详细经济概况',fr:'Profil économique détaillé',pt:'Perfil econômico ampliado',ru:'Расширенный экономический профиль',ja:'詳細な経済プロフィール',it:'Profilo economico esteso',ar:'ملف اقتصادي موسع'},
 'Informacje ogólne':{en:'General information',de:'Allgemeine Informationen',es:'Información general',zh:'基本信息',fr:'Informations générales',pt:'Informações gerais',ru:'Общая информация',ja:'一般情報',it:'Informazioni generali',ar:'معلومات عامة'},
 'Główne obszary działalności':{en:'Main areas of activity',de:'Hauptbereiche',es:'Principales áreas de actividad',zh:'主要职能领域',fr:'Principaux domaines d’activité',pt:'Principais áreas de atuação',ru:'Основные направления деятельности',ja:'主な活動分野',it:'Principali aree di attività',ar:'مجالات النشاط الرئيسية'},
 'Siły lądowe':{en:'Land forces',de:'Landstreitkräfte',es:'Fuerzas terrestres',zh:'陆军',fr:'Forces terrestres',pt:'Forças terrestres',ru:'Сухопутные войска',ja:'陸軍',it:'Forze terrestri',ar:'القوات البرية'},
 'Siły powietrzne':{en:'Air forces',de:'Luftstreitkräfte',es:'Fuerzas aéreas',zh:'空军',fr:'Forces aériennes',pt:'Forças aéreas',ru:'Военно-воздушные силы',ja:'空軍',it:'Forze aeree',ar:'القوات الجوية'},
 'Siły morskie':{en:'Naval forces',de:'Seestreitkräfte',es:'Fuerzas navales',zh:'海军',fr:'Forces navales',pt:'Forças navais',ru:'Военно-морские силы',ja:'海軍',it:'Forze navali',ar:'القوات البحرية'},
 'Wsparcie i logistyka':{en:'Support and logistics',de:'Unterstützung und Logistik',es:'Apoyo y logística',zh:'支援与后勤',fr:'Soutien et logistique',pt:'Apoio e logística',ru:'Поддержка и логистика',ja:'支援と兵站',it:'Supporto e logistica',ar:'الدعم والخدمات اللوجستية'},
 'Giełdy i notowania spółek':{en:'Stock markets and company quotes',de:'Börsen und Aktienkurse',es:'Bolsas y cotizaciones',zh:'股票市场与公司行情',fr:'Bourses et cours des sociétés',pt:'Bolsas e cotações',ru:'Биржи и котировки компаний',ja:'株式市場と企業株価',it:'Borse e quotazioni',ar:'أسواق الأسهم وأسعار الشركات'},
 'Wyszukiwanie informacji w internecie':{en:'Search information on the web',de:'Informationen im Internet suchen',es:'Buscar información en internet',zh:'互联网信息搜索',fr:'Rechercher des informations sur Internet',pt:'Pesquisar informações na internet',ru:'Поиск информации в интернете',ja:'インターネット情報検索',it:'Cerca informazioni sul web',ar:'البحث عن المعلومات على الإنترنت'},
 'Historia wyszukiwania':{en:'Search history',de:'Suchverlauf',es:'Historial de búsqueda',zh:'搜索历史',fr:'Historique de recherche',pt:'Histórico de pesquisa',ru:'История поиска',ja:'検索履歴',it:'Cronologia delle ricerche',ar:'سجل البحث'},
 'ODŚWIEŻ':{en:'REFRESH',de:'AKTUALISIEREN',es:'ACTUALIZAR',zh:'刷新',fr:'ACTUALISER',pt:'ATUALIZAR',ru:'ОБНОВИТЬ',ja:'更新',it:'AGGIORNA',ar:'تحديث'},
 'Asystent AI':{en:'AI Assistant',de:'KI-Assistent',es:'Asistente IA',zh:'AI 助手',fr:'Assistant IA',pt:'Assistente IA',ru:'ИИ-ассистент',ja:'AIアシスタント',it:'Assistente IA',ar:'مساعد الذكاء الاصطناعي'},
 'ZALOGUJ SIĘ':{en:'LOG IN',de:'ANMELDEN',es:'INICIAR SESIÓN',zh:'登录',fr:'SE CONNECTER',pt:'ENTRAR',ru:'ВОЙТИ',ja:'ログイン',it:'ACCEDI',ar:'تسجيل الدخول'},
 'STWÓRZ KONTO':{en:'CREATE ACCOUNT',de:'KONTO ERSTELLEN',es:'CREAR CUENTA',zh:'创建账户',fr:'CRÉER UN COMPTE',pt:'CRIAR CONTA',ru:'СОЗДАТЬ АККАУНТ',ja:'アカウント作成',it:'CREA ACCOUNT',ar:'إنشاء حساب'},
 'Nazwa użytkownika':{en:'Username',de:'Benutzername',es:'Nombre de usuario',zh:'用户名',fr:'Nom d’utilisateur',pt:'Nome de usuário',ru:'Имя пользователя',ja:'ユーザー名',it:'Nome utente',ar:'اسم المستخدم'},
 'Hasło (min. 10 znaków)':{en:'Password (min. 10 characters)',de:'Passwort (mind. 10 Zeichen)',es:'Contraseña (mín. 10 caracteres)',zh:'密码（至少10个字符）',fr:'Mot de passe (10 caractères min.)',pt:'Senha (mín. 10 caracteres)',ru:'Пароль (не менее 10 символов)',ja:'パスワード（10文字以上）',it:'Password (min. 10 caratteri)',ar:'كلمة المرور (10 أحرف على الأقل)'},
 'Powtórz hasło':{en:'Repeat password',de:'Passwort wiederholen',es:'Repite la contraseña',zh:'重复密码',fr:'Répétez le mot de passe',pt:'Repita a senha',ru:'Повторите пароль',ja:'パスワードを再入力',it:'Ripeti password',ar:'أعد كلمة المرور'},
 'Zaloguj się, aby zobaczyć historię.':{en:'Log in to view your history.',de:'Melde dich an, um den Verlauf zu sehen.',es:'Inicia sesión para ver tu historial.',zh:'登录以查看历史记录。',fr:'Connectez-vous pour voir votre historique.',pt:'Entre para ver seu histórico.',ru:'Войдите, чтобы увидеть историю.',ja:'履歴を見るにはログインしてください。',it:'Accedi per vedere la cronologia.',ar:'سجّل الدخول لعرض السجل.'},
 'Wpisz nazwę kraju…':{en:'Type a country name…',de:'Ländernamen eingeben…',es:'Escribe el nombre de un país…',zh:'输入国家名称…',fr:'Saisissez un nom de pays…',pt:'Digite o nome de um país…',ru:'Введите название страны…',ja:'国名を入力…',it:'Digita il nome di un paese…',ar:'اكتب اسم الدولة…'},
 'Szukaj':{en:'Search',de:'Suchen',es:'Buscar',zh:'搜索',fr:'Rechercher',pt:'Pesquisar',ru:'Поиск',ja:'検索',it:'Cerca',ar:'بحث'}
};
function addUI(key, values){const langs=['en','de','es','zh','fr','pt','ru','ja','it','ar'];UI_TEXT[key]=Object.fromEntries(langs.map((lang,index)=>[lang,values[index]]));}
addUI('Porównanie państw',['Country comparison','Ländervergleich','Comparación de países','国家比较','Comparaison des pays','Comparação de países','Сравнение стран','国の比較','Confronto tra paesi','مقارنة الدول']);
addUI('Pierwsze państwo',['First country','Erstes Land','Primer país','第一个国家','Premier pays','Primeiro país','Первая страна','最初の国','Primo paese','الدولة الأولى']);
addUI('Drugie państwo',['Second country','Zweites Land','Segundo país','第二个国家','Deuxième pays','Segundo país','Вторая страна','2番目の国','Secondo paese','الدولة الثانية']);
addUI('Gospodarka',['Economy','Wirtschaft','Economía','经济','Économie','Economia','Экономика','経済','Economia','الاقتصاد']);
addUI('Militaria',['Military indicators','Militärische Kennzahlen','Indicadores militares','军事指标','Indicateurs militaires','Indicadores militares','Военные показатели','軍事指標','Indicatori militari','المؤشرات العسكرية']);
addUI('Informacje ogólne',['General information','Allgemeine Informationen','Información general','一般信息','Informations générales','Informações gerais','Общая информация','一般情報','Informazioni generali','معلومات عامة']);
addUI('Przewaga',['ADVANTAGE','VORTEIL','VENTAJA','优势','AVANTAGE','VANTAGEM','ПРЕИМУЩЕСТВО','優位','VANTAGGIO','أفضلية']);
addUI('Remis',['TIE','GLEICHSTAND','EMPATE','平局','ÉGALITÉ','EMPATE','НИЧЬЯ','同点','PARITÀ','تعادل']);
addUI('Większa wartość',['Higher value','Höherer Wert','Valor más alto','数值较高','Valeur supérieure','Valor mais alto','Большее значение','高い値','Valore maggiore','قيمة أعلى']);
addUI('Mniejsza wartość',['Lower value','Niedrigerer Wert','Valor más bajo','数值较低','Valeur inférieure','Valor mais baixo','Меньшее значение','低い値','Valore minore','قيمة أقل']);
addUI('Brak danych',['No data','Keine Daten','Sin datos','暂无数据','Aucune donnée','Sem dados','Нет данных','データなし','Nessun dato','لا توجد بيانات']);
addUI('Stolica:',['Capital:','Hauptstadt:','Capital:','首都：','Capitale :','Capital:','Столица:','首都：','Capitale:','العاصمة:']);
addUI('Populacja',['Population','Bevölkerung','Población','人口','Population','População','Население','人口','Popolazione','السكان']);
addUI('Powierzchnia (km²)',['Area (km²)','Fläche (km²)','Superficie (km²)','面积（平方公里）','Superficie (km²)','Área (km²)','Площадь (км²)','面積（km²）','Superficie (km²)','المساحة (كم²)']);
addUI('PKB (USD)',['GDP (USD)','BIP (USD)','PIB (USD)','GDP（美元）','PIB (USD)','PIB (USD)','ВВП (USD)','GDP（USD）','PIL (USD)','الناتج المحلي (دولار)']);
addUI('Eksport',['Exports','Exporte','Exportaciones','出口','Exportations','Exportações','Экспорт','輸出','Esportazioni','الصادرات']);
addUI('Import',['Imports','Importe','Importaciones','进口','Importations','Importações','Импорт','輸入','Importazioni','الواردات']);
addUI('Eksport / PKB',['Exports / GDP','Exporte / BIP','Exportaciones / PIB','出口 / GDP','Exportations / PIB','Exportações / PIB','Экспорт / ВВП','輸出 / GDP','Esportazioni / PIL','الصادرات / الناتج المحلي']);
addUI('Import / PKB',['Imports / GDP','Importe / BIP','Importaciones / PIB','进口 / GDP','Importations / PIB','Importações / PIB','Импорт / ВВП','輸入 / GDP','Importazioni / PIL','الواردات / الناتج المحلي']);
addUI('Wydatki wojskowe (USD)',['Military spending (USD)','Militärausgaben (USD)','Gasto militar (USD)','军事支出（美元）','Dépenses militaires (USD)','Gastos militares (USD)','Военные расходы (USD)','軍事支出（USD）','Spesa militare (USD)','الإنفاق العسكري (دولار)']);
addUI('Wydatki wojskowe / PKB',['Military spending / GDP','Militärausgaben / BIP','Gasto militar / PIB','军事支出 / GDP','Dépenses militaires / PIB','Gastos militares / PIB','Военные расходы / ВВП','軍事支出 / GDP','Spesa militare / PIL','الإنفاق العسكري / الناتج المحلي']);
addUI('Personel wojskowy',['Military personnel','Militärpersonal','Personal militar','军事人员','Personnel militaire','Pessoal militar','Военный персонал','軍人','Personale militare','الأفراد العسكريون']);
addUI('Personel w czynnej służbie',['Active-duty military personnel','Militärpersonal im aktiven Dienst','Personal militar en servicio activo','现役军人','Personnel militaire en service actif','Pessoal militar na ativa','Военнослужащие на действительной службе','現役軍人','Personale militare in servizio attivo','الأفراد العسكريون في الخدمة الفعلية']);
addUI('Regularne siły zbrojne; rezerwy nie są wliczane.',['Regular armed forces; reserves are not included.','Reguläre Streitkräfte; Reservisten sind nicht enthalten.','Fuerzas armadas regulares; no incluye reservas.','正规武装部队；不包括预备役。','Forces armées régulières ; réservistes exclus.','Forças armadas regulares; reservas não incluídas.','Регулярные вооружённые силы; резерв не включён.','正規軍。予備役は含みません。','Forze armate regolari; riserve escluse.','القوات المسلحة النظامية؛ لا يشمل قوات الاحتياط.']);
addUI('Czynne siły i kwalifikowane formacje paramilitarne; rezerwy nie są wliczane.',['Active forces and qualifying paramilitary formations; reserves are not included.','Aktive Streitkräfte und entsprechend eingestufte paramilitärische Einheiten; Reservisten sind nicht enthalten.','Fuerzas activas y formaciones paramilitares que cumplen los criterios; no incluye reservas.','现役部队及符合条件的准军事组织；不包括预备役。','Forces actives et formations paramilitaires répondant aux critères ; réservistes exclus.','Forças ativas e formações paramilitares qualificadas; reservas não incluídas.','Действующие силы и соответствующие критериям военизированные формирования; резерв не включён.','現役部隊および基準を満たす準軍事組織。予備役は含みません。','Forze attive e formazioni paramilitari idonee; riserve escluse.','القوات النشطة والتشكيلات شبه العسكرية المستوفية للمعايير؛ لا يشمل الاحتياط.']);
addUI('Brak porównywalnej obserwacji.',['No comparable observation available.','Keine vergleichbare Beobachtung verfügbar.','No hay una observación comparable disponible.','没有可比较的观测数据。','Aucune observation comparable disponible.','Não há observação comparável disponível.','Нет сопоставимого наблюдения.','比較可能な観測値はありません。','Nessuna osservazione comparabile disponibile.','لا تتوفر ملاحظة قابلة للمقارنة.']);
addUI('Personel / 1000 mieszkańców',['Personnel / 1,000 residents','Personal / 1.000 Einwohner','Personal / 1.000 habitantes','每千名居民的人员数量','Personnel / 1 000 habitants','Pessoal / 1.000 habitantes','Персонал на 1 000 жителей','住民1,000人あたりの人員','Personale / 1.000 abitanti','الأفراد / ١٠٠٠ نسمة']);
addUI('Rezerwy międzynarodowe',['International reserves','Internationale Reserven','Reservas internacionales','国际储备','Réserves internationales','Reservas internacionais','Международные резервы','外貨準備','Riserve internazionali','الاحتياطيات الدولية']);
addUI('Przyrost ludności',['Population growth','Bevölkerungswachstum','Crecimiento de la población','人口增长','Croissance démographique','Crescimento populacional','Прирост населения','人口増加率','Crescita della popolazione','النمو السكاني']);
addUI('Ludność miejska',['Urban population','Städtische Bevölkerung','Población urbana','城市人口','Population urbaine','População urbana','Городское население','都市人口','Popolazione urbana','السكان الحضريون']);
addUI('COUNTRY COMPARISON',['COUNTRY COMPARISON','LÄNDERVERGLEICH','COMPARACIÓN DE PAÍSES','国家比较','COMPARAISON DES PAYS','COMPARAÇÃO DE PAÍSES','СРАВНЕНИЕ СТРАН','国の比較','CONFRONTO TRA PAESI','مقارنة الدول']);
addUI('Wybierz dwa państwa. Dane są zestawiane wskaźnik po wskaźniku. „Przewaga” oznacza wyłącznie lepszy wynik według kierunku danego wskaźnika, a nie ogólną ocenę państwa. Przy wskaźnikach neutralnych pokazujemy, które państwo ma większą wartość.',['Choose two countries. Data is compared indicator by indicator. “Advantage” only means a better result according to the direction of that indicator, not an overall country ranking. For neutral indicators, we show which country has the higher value.','Wähle zwei Länder. Die Daten werden Indikator für Indikator verglichen. „Vorteil“ bedeutet nur ein besseres Ergebnis gemäß der Richtung des jeweiligen Indikators, keine Gesamtbewertung des Landes. Bei neutralen Indikatoren zeigen wir den höheren Wert.','Elige dos países. Los datos se comparan indicador por indicador. «Ventaja» solo significa un mejor resultado según la dirección del indicador, no una clasificación general del país. En indicadores neutrales mostramos el valor más alto.','选择两个国家。逐项比较数据。“优势”仅表示按照该指标方向得出的较好结果，并非对国家的整体排名。对于中性指标，我们显示数值较高的一方。','Choisissez deux pays. Les données sont comparées indicateur par indicateur. « Avantage » signifie uniquement un meilleur résultat selon le sens de l’indicateur, et non un classement général du pays. Pour les indicateurs neutres, nous affichons la valeur la plus élevée.','Escolha dois países. Os dados são comparados indicador por indicador. “Vantagem” significa apenas um resultado melhor de acordo com a direção do indicador, não uma classificação geral do país. Para indicadores neutros, mostramos o valor mais alto.','Выберите две страны. Данные сравниваются по каждому показателю. «Преимущество» означает только лучший результат с учётом направления показателя, а не общую оценку страны. Для нейтральных показателей мы показываем более высокое значение.','2つの国を選択してください。データは指標ごとに比較されます。「優位」は指標の方向に基づく結果であり、国全体の総合評価ではありません。中立的な指標では、数値が高い国を表示します。','Scegli due paesi. I dati vengono confrontati indicatore per indicatore. “Vantaggio” indica solo un risultato migliore in base alla direzione dell’indicatore, non una valutazione complessiva del paese. Per gli indicatori neutri mostriamo il valore più alto.','اختر دولتين. تتم مقارنة البيانات مؤشراً تلو الآخر. تعني «الأفضلية» نتيجة أفضل وفق اتجاه المؤشر فقط، وليست تقييماً عاماً للدولة. وبالنسبة للمؤشرات المحايدة نعرض القيمة الأعلى.']);
addUI('Wybierz dwa państwa, aby rozpocząć porównanie.',['Choose two countries to start the comparison.','Wähle zwei Länder, um den Vergleich zu starten.','Elige dos países para iniciar la comparación.','选择两个国家开始比较。','Choisissez deux pays pour commencer la comparaison.','Escolha dois países para iniciar a comparação.','Выберите две страны, чтобы начать сравнение.','比較する2つの国を選択してください。','Scegli due paesi per iniziare il confronto.','اختر دولتين لبدء المقارنة.']);
addUI('Stolica jest pod nazwą każdego państwa i nie jest punktowana.',['The capital appears below each country name and is not scored.','Die Hauptstadt steht unter dem Ländernamen und wird nicht bewertet.','La capital aparece debajo del nombre de cada país y no se puntúa.','首都显示在国家名称下方，不参与评分。','La capitale apparaît sous le nom de chaque pays et n’est pas notée.','A capital aparece abaixo do nome de cada país e não recebe pontuação.','Столица указана под названием каждой страны и не оценивается.','首都は国名の下に表示され、採点対象ではありません。','La capitale appare sotto il nome di ogni paese e non viene valutata.','تظهر العاصمة أسفل اسم كل دولة ولا تدخل في التقييم.']);
addUI('Saldo eksportu i importu',['Trade balance','Handelsbilanz','Balanza comercial','贸易差额','Balance commerciale','Balança comercial','Торговый баланс','貿易収支','Bilancia commerciale','الميزان التجاري']);
addUI('Europe & Central Asia',['Europe & Central Asia','Europa und Zentralasien','Europa y Asia Central','欧洲和中亚','Europe et Asie centrale','Europa e Ásia Central','Европа и Центральная Азия','ヨーロッパ・中央アジア','Europa e Asia centrale','أوروبا وآسيا الوسطى']);
addUI('East Asia & Pacific',['East Asia & Pacific','Ostasien und Pazifik','Asia Oriental y el Pacífico','东亚和太平洋','Asie de l’Est et Pacifique','Leste Asiático e Pacífico','Восточная Азия и Тихоокеанский регион','東アジア・太平洋','Asia orientale e Pacifico','شرق آسيا والمحيط الهادئ']);
addUI('Latin America & Caribbean',['Latin America & Caribbean','Lateinamerika und Karibik','América Latina y el Caribe','拉丁美洲和加勒比地区','Amérique latine et Caraïbes','América Latina e Caribe','Латинская Америка и Карибский бассейн','ラテンアメリカ・カリブ海','America Latina e Caraibi','أمريكا اللاتينية والبحر الكاريبي']);
addUI('Middle East & North Africa',['Middle East & North Africa','Naher Osten und Nordafrika','Oriente Medio y Norte de África','中东和北非','Moyen-Orient et Afrique du Nord','Oriente Médio e Norte da África','Ближний Восток и Северная Африка','中東・北アフリカ','Medio Oriente e Nord Africa','الشرق الأوسط وشمال أفريقيا']);
addUI('North America',['North America','Nordamerika','América del Norte','北美洲','Amérique du Nord','América do Norte','Северная Америка','北米','America settentrionale','أمريكا الشمالية']);
addUI('South Asia',['South Asia','Südasien','Asia Meridional','南亚','Asie du Sud','Sul da Ásia','Южная Азия','南アジア','Asia meridionale','جنوب آسيا']);
addUI('Sub-Saharan Africa',['Sub-Saharan Africa','Subsahara-Afrika','África subsahariana','撒哈拉以南非洲','Afrique subsaharienne','África Subsaariana','Африка к югу от Сахары','サハラ以南アフリカ','Africa subsahariana','أفريقيا جنوب الصحراء']);
addUI('High income',['High income','Hohes Einkommen','Ingresos altos','高收入','Revenu élevé','Alta renda','Высокий доход','高所得','Reddito alto','دخل مرتفع']);
addUI('Upper middle income',['Upper middle income','Oberes mittleres Einkommen','Ingresos mediano-altos','中高收入','Revenu intermédiaire supérieur','Renda média-alta','Доход выше среднего','高中所得','Reddito medio-alto','دخل متوسط مرتفع']);
addUI('Lower middle income',['Lower middle income','Unteres mittleres Einkommen','Ingresos mediano-bajos','中低收入','Revenu intermédiaire inférieur','Renda média-baixa','Доход ниже среднего','低中所得','Reddito medio-basso','دخل متوسط منخفض']);
addUI('Low income',['Low income','Niedriges Einkommen','Ingresos bajos','低收入','Faible revenu','Baixa renda','Низкий доход','低所得','Reddito basso','دخل منخفض']);




addUI('AI Studio',['AI Studio','KI-Studio','Estudio de IA','AI 工作室','Studio IA','Estúdio de IA','AI-студия','AIスタジオ','Studio IA','استوديو الذكاء الاصطناعي']);
addUI('Historia symulacji',['Simulation history','Simulationsverlauf','Historial de simulaciones','模拟历史','Historique des simulations','Histórico de simulações','История симуляций','シミュレーション履歴','Cronologia simulazioni','سجل المحاكاة']);
addUI('Ustawienia profilu',['Profile settings','Profileinstellungen','Configuración del perfil','个人资料设置','Paramètres du profil','Configurações do perfil','Настройки профиля','プロフィール設定','Impostazioni profilo','إعدادات الملف الشخصي']);
addUI('Counter — orientacyjna wycena przedmiotu',['Counter — estimated item value','Counter — geschätzter Artikelwert','Counter — valor estimado del artículo','Counter — 商品估价','Counter — estimation de la valeur','Counter — valor estimado do item','Counter — оценка стоимости предмета','Counter — 商品のおおよその価値','Counter — stima del valore dell’oggetto','Counter — تقدير قيمة السلعة']);
addUI('Zdjęcie przedmiotu',['Item photo','Artikelbild','Foto del artículo','商品照片','Photo de l’article','Foto do item','Фото предмета','商品の写真','Foto dell’oggetto','صورة السلعة']);
addUI('Co chcesz wycenić? (nazwa, marka, model)',['What do you want valued? (name, brand, model)','Was soll bewertet werden? (Name, Marke, Modell)','¿Qué quieres valorar? (nombre, marca, modelo)','要估价什么？（名称、品牌、型号）','Que souhaitez-vous estimer ? (nom, marque, modèle)','O que deseja avaliar? (nome, marca, modelo)','Что оценить? (название, марка, модель)','何を査定しますか？（名前、ブランド、モデル）','Cosa vuoi valutare? (nome, marca, modello)','ما الذي تريد تقييمه؟ (الاسم، العلامة، الطراز)']);
addUI('Stan przedmiotu',['Item condition','Zustand des Artikels','Estado del artículo','商品状况','État de l’article','Estado do item','Состояние предмета','商品の状態','Condizioni dell’oggetto','حالة السلعة']);
addUI('Opis stanu, wyposażenia i wad',['Describe condition, included accessories and defects','Zustand, Zubehör und Mängel beschreiben','Describe el estado, los accesorios y los defectos','描述状况、配件和缺陷','Décrivez l’état, les accessoires et les défauts','Descreva o estado, acessórios e defeitos','Опишите состояние, комплект и дефекты','状態、付属品、不具合を説明','Descrivi condizioni, accessori e difetti','صف الحالة والملحقات والعيوب']);
addUI('OSZACUJ WARTOŚĆ',['ESTIMATE VALUE','WERT SCHÄTZEN','ESTIMAR VALOR','估算价值','ESTIMER LA VALEUR','ESTIMAR VALOR','ОЦЕНИТЬ СТОИМОСТЬ','価値を推定','STIMA IL VALORE','قدّر القيمة']);
addUI('Wyszukiwanie podobnych ofert i analiza cen…',['Searching comparable listings and prices…','Ähnliche Angebote und Preise werden gesucht…','Buscando anuncios y precios comparables…','正在搜索类似商品和价格…','Recherche d’offres et de prix comparables…','Pesquisando anúncios e preços semelhantes…','Поиск похожих предложений и анализ цен…','類似商品の出品と価格を検索中…','Ricerca di annunci e prezzi comparabili…','جارٍ البحث عن عروض وأسعار مماثلة…']);
addUI('Nowy / nieużywany',['New / unused','Neu / unbenutzt','Nuevo / sin usar','全新 / 未使用','Neuf / jamais utilisé','Novo / sem uso','Новый / не использовался','新品 / 未使用','Nuovo / mai usato','جديد / غير مستخدم']);
addUI('Bardzo dobry',['Very good','Sehr gut','Muy bueno','非常好','Très bon','Muito bom','Очень хорошее','非常に良い','Ottimo','جيد جداً']);
addUI('Dobry',['Good','Gut','Bueno','良好','Bon','Bom','Хорошее','良い','Buono','جيد']);
addUI('Zadowalający / widoczne ślady',['Fair / visible wear','Befriedigend / sichtbare Gebrauchsspuren','Aceptable / desgaste visible','一般 / 有明显使用痕迹','Correct / traces visibles','Razoável / marcas visíveis','Удовлетворительное / заметные следы','可 / 明らかな使用痕跡','Discreto / segni visibili','مقبول / آثار استخدام واضحة']);
addUI('Uszkodzony / do naprawy',['Damaged / for repair','Beschädigt / reparaturbedürftig','Dañado / para reparar','损坏 / 需要维修','Endommagé / à réparer','Danificado / para conserto','Повреждён / требует ремонта','故障 / 需要维修','Danneggiato / da riparare','تالف / يحتاج إلى إصلاح']);
addUI('Kursy walut',['Currency exchange rates','Wechselkurse','Tipos de cambio','汇率','Taux de change','Taxas de câmbio','Курсы валют','為替レート','Tassi di cambio','أسعار الصرف']);
addUI('Giełdy i notowania spółek',['Stock markets and company quotes','Börsen und Aktienkurse','Mercados bursátiles y cotizaciones','股票市场与公司报价','Marchés boursiers et cours des sociétés','Mercados de ações e cotações','Фондовые рынки и котировки компаний','株式市場と企業株価','Mercati azionari e quotazioni','أسواق الأسهم وأسعار الشركات']);
addUI('Profil i wygląd strony',['Profile and appearance','Profil und Darstellung','Perfil y apariencia','个人资料和外观','Profil et apparence','Perfil e aparência','Профиль и внешний вид','プロフィールと外観','Profilo e aspetto','الملف الشخصي والمظهر']);
addUI('Układ urządzenia:',['Device layout:','Geräte-Layout:','Diseño del dispositivo:','设备布局：','Disposition de l’appareil :','Layout do dispositivo:','Макет устройства:','デバイスレイアウト：','Layout del dispositivo:','تخطيط الجهاز:']);
addUI('Automatyczny',['Automatic','Automatisch','Automático','自动','Automatique','Automático','Автоматически','自動','Automatico','تلقائي']);
addUI('Komputer',['Computer','Computer','Ordenador','电脑','Ordinateur','Computador','Компьютер','パソコン','Computer','كمبيوتر']);
addUI('Telefon',['Phone','Telefon','Teléfono','手机','Téléphone','Telefone','Телефон','スマートフォン','Telefono','هاتف']);
addUI('Tablet',['Tablet','Tablet','Tableta','平板电脑','Tablette','Tablet','Планшет','タブレット','Tablet','جهاز لوحي']);
addUI('Telewizor',['TV','Fernseher','Televisor','电视','Télévision','TV','Телевизор','テレビ','TV','تلفاز']);
addUI('POKAŻ KURS I WYKRES',['SHOW RATE AND CHART','KURS UND DIAGRAMM ANZEIGEN','MOSTRAR TASA Y GRÁFICO','显示汇率和图表','AFFICHER LE TAUX ET LE GRAPHIQUE','MOSTRAR TAXA E GRÁFICO','ПОКАЗАТЬ КУРС И ГРАФИК','レートとグラフを表示','MOSTRA TASSO E GRAFICO','عرض السعر والرسم البياني']);
addUI('ZAPISZ ZDJĘCIE',['SAVE PHOTO','FOTO SPEICHERN','GUARDAR FOTO','保存照片','ENREGISTRER LA PHOTO','SALVAR FOTO','СОХРАНИТЬ ФОТО','写真を保存','SALVA FOTO','حفظ الصورة']);
addUI('ZASTOSUJ',['APPLY','ANWENDEN','APLICAR','应用','APPLIQUER','APLICAR','ПРИМЕНИТЬ','適用','APPLICA','تطبيق']);

addUI('OBSZAR ANALIZY',['COUNTRY SELECTION','LÄNDERAUSWAHL','SELECCIÓN DE PAÍS','国家选择','SÉLECTION DU PAYS','SELEÇÃO DE PAÍS','ВЫБОР СТРАНЫ','国の選択','SELEZIONE PAESE','اختيار الدولة']);
addUI('Wczytywanie listy państw...',['Loading country list...','Länderliste wird geladen...','Cargando lista de países...','正在加载国家列表…','Chargement de la liste des pays…','Carregando lista de países…','Загрузка списка стран…','国の一覧を読み込み中…','Caricamento elenco paesi…','جارٍ تحميل قائمة الدول…']);
addUI('WYDATKI WOJSKOWE (USD)',['MILITARY SPENDING (USD)','MILITÄRAUSGABEN (USD)','GASTO MILITAR (USD)','军事支出（美元）','DÉPENSES MILITAIRES (USD)','GASTOS MILITARES (USD)','ВОЕННЫЕ РАСХОДЫ (USD)','軍事支出（USD）','SPESE MILITARI (USD)','الإنفاق العسكري (دولار)']);
addUI('PERSONEL / 1000 MIESZKAŃCÓW',['PERSONNEL / 1,000 RESIDENTS','PERSONAL / 1.000 EINWOHNER','PERSONAL / 1.000 HABITANTES','每千名居民的人员数量','PERSONNEL / 1 000 HABITANTS','PESSOAL / 1.000 HABITANTES','ПЕРСОНАЛ / 1 000 ЖИТЕЛЕЙ','住民1,000人あたりの人員','PERSONALE / 1.000 ABITANTI','الأفراد / ١٠٠٠ نسمة']);
addUI('STOLICA',['CAPITAL','HAUPTSTADT','CAPITAL','首都','CAPITALE','CAPITAL','СТОЛИЦА','首都','CAPITALE','العاصمة']);
addUI('POWIERZCHNIA (KM²)',['AREA (KM²)','FLÄCHE (KM²)','SUPERFICIE (KM²)','面积（平方公里）','SUPERFICIE (KM²)','ÁREA (KM²)','ПЛОЩАДЬ (КМ²)','面積（km²）','SUPERFICIE (KM²)','المساحة (كم²)']);
addUI('Katalog sprzętu wojskowego',['Military equipment directory','Verzeichnis militärischer Ausrüstung','Catálogo de equipo militar','军事装备目录','Catalogue des équipements militaires','Catálogo de equipamentos militares','Каталог военной техники','軍事装備カタログ','Catalogo di equipaggiamento militare','دليل المعدات العسكرية']);
addUI('Wyszukaj spółkę według nazwy lub symbolu',['Search for a company by name or ticker','Unternehmen nach Name oder Ticker suchen','Buscar empresa por nombre o símbolo','按公司名称或代码搜索','Rechercher une société par nom ou symbole','Pesquisar empresa por nome ou ticker','Поиск компании по названию или тикеру','会社名またはティッカーで検索','Cerca un’azienda per nome o ticker','ابحث عن شركة بالاسم أو الرمز']);
addUI('SZUKAJ',['SEARCH','SUCHEN','BUSCAR','搜索','RECHERCHER','PESQUISAR','ПОИСК','検索','CERCA','بحث']);
addUI('SZUKAJ W SIECI',['SEARCH THE WEB','IM WEB SUCHEN','BUSCAR EN LA WEB','网络搜索','RECHERCHER SUR LE WEB','PESQUISAR NA WEB','ИСКАТЬ В СЕТИ','ウェブ検索','CERCA SUL WEB','ابحث على الويب']);
addUI('Wpisz pytanie, a M&E-AI pobierze kontekst i źródła z wyszukiwarki. M&E-AI najpierw tworzy krótką odpowiedź z fragmentów znalezionych stron, a pod nią pokazuje linki do potwierdzenia informacji.',['Enter a question and M&E-AI will retrieve context and sources from search engines. It builds a short answer from retrieved page content and provides links for verification.','Gib eine Frage ein. M&E-AI ruft Kontext und Quellen aus Suchmaschinen ab und erstellt eine kurze Antwort mit Links zur Überprüfung.','Escribe una pregunta y M&E-AI buscará contexto y fuentes para crear una respuesta breve con enlaces de verificación.','输入问题，M&E-AI 将检索上下文和来源，并提供简短回答及核查链接。','Saisissez une question : M&E-AI récupérera le contexte et les sources, puis fournira une réponse concise avec des liens de vérification.','Digite uma pergunta. O M&E-AI buscará contexto e fontes e criará uma resposta breve com links para verificação.','Введите вопрос: M&E-AI найдёт контекст и источники, подготовит краткий ответ и ссылки для проверки.','質問を入力すると、M&E-AIが情報源を検索し、確認用リンク付きの短い回答を作成します。','Inserisci una domanda: M&E-AI cercherà contesto e fonti e preparerà una risposta breve con link di verifica.','أدخل سؤالاً وسيبحث M&E-AI عن السياق والمصادر ويقدم إجابة موجزة وروابط للتحقق.']);
addUI('Wydatki wojskowe',['Military spending','Militärausgaben','Gasto militar','军事支出','Dépenses militaires','Gastos militares','Военные расходы','軍事支出','Spese militari','الإنفاق العسكري']);
addUI('Brak danych',['No data','Keine Daten','Sin datos','暂无数据','Aucune donnée','Sem dados','Нет данных','データなし','Nessun dato','لا توجد بيانات']);
addUI('Rok:',['Year:','Jahr:','Año:','年份：','Année :','Ano:','Год:','年：','Anno:','السنة:']);
addUI('Rok obserwacji:',['Observation year:','Beobachtungsjahr:','Año de observación:','观测年份：','Année d’observation :','Ano de observação:','Год наблюдения:','観測年：','Anno di osservazione:','سنة الرصد:']);
addUI('Kod wskaźnika:',['Indicator code:','Indikatorcode:','Código del indicador:','指标代码：','Code de l’indicateur :','Código do indicador:','Код показателя:','指標コード：','Codice indicatore:','رمز المؤشر:']);
addUI('Otwórz źródło ↗',['Open source ↗','Quelle öffnen ↗','Abrir fuente ↗','打开来源 ↗','Ouvrir la source ↗','Abrir fonte ↗','Открыть источник ↗','出典を開く ↗','Apri fonte ↗','افتح المصدر ↗']);
addUI('Brak obserwacji w źródle',['No observation in source','Keine Beobachtung in der Quelle','Sin observación en la fuente','来源中无观测值','Aucune observation dans la source','Sem observação na fonte','Нет наблюдения в источнике','出典に観測値なし','Nessuna osservazione nella fonte','لا توجد قراءة في المصدر']);
addUI('Niedostępne',['Unavailable','Nicht verfügbar','No disponible','不可用','Indisponible','Indisponível','Недоступно','利用不可','Non disponibile','غير متاح']);
addUI('Sprawdź połączenie',['Check connection','Verbindung prüfen','Comprueba la conexión','请检查连接','Vérifiez la connexion','Verifique a conexão','Проверьте соединение','接続を確認してください','Controlla la connessione','تحقق من الاتصال']);
addUI('Wzrost PKB',['GDP growth','BIP-Wachstum','Crecimiento del PIB','GDP增长','Croissance du PIB','Crescimento do PIB','Рост ВВП','GDP成長率','Crescita del PIL','نمو الناتج المحلي']);
addUI('PKB na mieszkańca',['GDP per capita','BIP pro Kopf','PIB per cápita','人均GDP','PIB par habitant','PIB per capita','ВВП на душу населения','一人当たりGDP','PIL pro capite','الناتج المحلي للفرد']);
addUI('Inflacja CPI',['CPI inflation','CPI-Inflation','Inflación IPC','CPI通胀','Inflation IPC','Inflação IPC','Инфляция ИПЦ','CPIインフレ','Inflazione IPC','تضخم أسعار المستهلك']);
addUI('Bezrobocie',['Unemployment','Arbeitslosigkeit','Desempleo','失业率','Chômage','Desemprego','Безработица','失業率','Disoccupazione','البطالة']);
addUI('Eksport towarów i usług',['Exports of goods and services','Waren- und Dienstleistungsexporte','Exportaciones de bienes y servicios','商品和服务出口','Exportations de biens et services','Exportações de bens e serviços','Экспорт товаров и услуг','財・サービスの輸出','Esportazioni di beni e servizi','صادرات السلع والخدمات']);
addUI('Import towarów i usług',['Imports of goods and services','Waren- und Dienstleistungsimporte','Importaciones de bienes y servicios','商品和服务进口','Importations de biens et services','Importações de bens e serviços','Импорт товаров и услуг','財・サービスの輸入','Importazioni di beni e servizi','واردات السلع والخدمات']);
addUI('Dług publiczny / PKB',['Public debt / GDP','Staatsverschuldung / BIP','Deuda pública / PIB','公共债务 / GDP','Dette publique / PIB','Dívida pública / PIB','Госдолг / ВВП','公的債務 / GDP','Debito pubblico / PIL','الدين العام / الناتج المحلي']);
addUI('Inwestycje zagraniczne netto',['Net foreign investment','Nettoauslandsinvestitionen','Inversión extranjera neta','净外国投资','Investissements étrangers nets','Investimento estrangeiro líquido','Чистые иностранные инвестиции','純対外投資','Investimenti esteri netti','صافي الاستثمار الأجنبي']);
addUI('Rolnictwo / PKB',['Agriculture / GDP','Landwirtschaft / BIP','Agricultura / PIB','农业 / GDP','Agriculture / PIB','Agricultura / PIB','Сельское хозяйство / ВВП','農業 / GDP','Agricoltura / PIL','الزراعة / الناتج المحلي']);
addUI('Przemysł / PKB',['Industry / GDP','Industrie / BIP','Industria / PIB','工业 / GDP','Industrie / PIB','Indústria / PIB','Промышленность / ВВП','産業 / GDP','Industria / PIL','الصناعة / الناتج المحلي']);
addUI('Usługi / PKB',['Services / GDP','Dienstleistungen / BIP','Servicios / PIB','服务业 / GDP','Services / PIB','Serviços / PIB','Услуги / ВВП','サービス / GDP','Servizi / PIL','الخدمات / الناتج المحلي']);
addUI('Kurs walutowy',['Exchange rate','Wechselkurs','Tipo de cambio','汇率','Taux de change','Taxa de câmbio','Обменный курс','為替レート','Tasso di cambio','سعر الصرف']);
addUI('Rezerwy międzynarodowe',['International reserves','Internationale Reserven','Reservas internacionales','国际储备','Réserves internationales','Reservas internacionais','Международные резервы','外貨準備','Riserve internazionali','الاحتياطيات الدولية']);
addUI('Przyrost ludności',['Population growth','Bevölkerungswachstum','Crecimiento de la población','人口增长','Croissance démographique','Crescimento populacional','Рост населения','人口増加率','Crescita della popolazione','النمو السكاني']);
addUI('Ludność miejska',['Urban population','Städtische Bevölkerung','Población urbana','城市人口','Population urbaine','População urbana','Городское население','都市人口','Popolazione urbana','السكان الحضريون']);
addUI('Publiczne dane o ludności, gospodarce, wydatkach wojskowych, personelu i ogólnych instytucjach obronnych.',['Public data on population, the economy, military spending, personnel and general defence institutions.','Öffentliche Daten zu Bevölkerung, Wirtschaft, Militärausgaben, Personal und allgemeinen Verteidigungseinrichtungen.','Datos públicos sobre población, economía, gasto militar, personal e instituciones generales de defensa.','人口、经济、军事支出、人员和一般国防机构的公开数据。','Données publiques sur la population, l’économie, les dépenses militaires, le personnel et les institutions générales de défense.','Dados públicos sobre população, economia, gastos militares, pessoal e instituições gerais de defesa.','Открытые данные о населении, экономике, военных расходах, персонале и общих оборонных учреждениях.','人口、経済、軍事支出、人員および一般的な防衛機関に関する公開データ。','Dati pubblici su popolazione, economia, spese militari, personale e istituzioni generali della difesa.','بيانات عامة عن السكان والاقتصاد والإنفاق العسكري والأفراد والمؤسسات الدفاعية العامة.']);
addUI('Dane obronne: SIPRI — wydatki wojskowe · Our World in Data — personel · World Bank API. Brak danych nie jest zamieniany na zero.',['Defence data: SIPRI — military spending · Our World in Data — personnel · World Bank API. Missing data is not treated as zero.','Verteidigungsdaten: SIPRI — Militärausgaben · Our World in Data — Personal · Weltbank-API. Fehlende Daten werden nicht als null behandelt.','Datos de defensa: SIPRI — gasto militar · Our World in Data — personal · API del Banco Mundial. Los datos ausentes no se convierten en cero.','国防数据：SIPRI—军事支出 · Our World in Data—人员 · 世界银行 API。缺失数据不会被视为零。','Données de défense : SIPRI — dépenses militaires · Our World in Data — personnel · API Banque mondiale. Les données manquantes ne sont pas remplacées par zéro.','Dados de defesa: SIPRI — gastos militares · Our World in Data — pessoal · API do Banco Mundial. Dados ausentes não são tratados como zero.','Данные об обороне: SIPRI — военные расходы · Our World in Data — персонал · API Всемирного банка. Отсутствующие данные не заменяются нулём.','防衛データ：SIPRI—軍事支出 · Our World in Data—人員 · 世界銀行API。欠損データをゼロとして扱いません。','Dati sulla difesa: SIPRI — spese militari · Our World in Data — personale · API Banca Mondiale. I dati mancanti non vengono considerati zero.','بيانات الدفاع: SIPRI — الإنفاق العسكري · Our World in Data — الأفراد · واجهة البنك الدولي. لا يتم تحويل البيانات المفقودة إلى صفر.']);
addUI('Poniższe wartości są pobierane z publicznych szeregów danych Banku Światowego. Każda liczba ma własny rok obserwacji. Różne wskaźniki mogą pochodzić z różnych lat — nie należy traktować ich jako jednego pomiaru w tym samym czasie.',['The values below come from public World Bank data series. Each figure has its own observation year. Different indicators may refer to different years and should not be treated as one simultaneous measurement.','Die folgenden Werte stammen aus öffentlichen Datenreihen der Weltbank. Jede Zahl hat ein eigenes Beobachtungsjahr. Verschiedene Indikatoren können aus unterschiedlichen Jahren stammen.','Los valores siguientes proceden de series públicas del Banco Mundial. Cada cifra tiene su propio año de observación. Los indicadores pueden corresponder a años distintos.','以下数值来自世界银行公开数据序列。每个数值都有自己的观测年份，不同指标可能来自不同年份。','Les valeurs ci-dessous proviennent des séries publiques de la Banque mondiale. Chaque chiffre possède sa propre année d’observation ; les indicateurs peuvent concerner des années différentes.','Os valores abaixo vêm de séries públicas do Banco Mundial. Cada número tem seu próprio ano de observação; os indicadores podem corresponder a anos diferentes.','Значения взяты из открытых рядов данных Всемирного банка. У каждого показателя свой год наблюдения; показатели могут относиться к разным годам.','以下の値は世界銀行の公開データ系列に基づきます。各数値には個別の観測年があり、指標ごとに年が異なる場合があります。','I valori seguenti provengono dalle serie pubbliche della Banca Mondiale. Ogni dato ha il proprio anno di osservazione; gli indicatori possono riferirsi ad anni diversi.','تأتي القيم التالية من سلاسل بيانات البنك الدولي العامة. لكل رقم سنة رصد خاصة به، وقد تعود المؤشرات المختلفة إلى سنوات مختلفة.']);
addUI('Wyszukuj spółki według nazwy lub symbolu, otwieraj wykresy dziennych cen zamknięcia i sprawdzaj rynek notowania. Katalog spółek pochodzi z publicznego pliku SEC (spółki raportujące w USA), a historię cen aplikacja próbuje pobrać ze Stooq, a następnie z Yahoo Finance. To nie obejmuje wszystkich firm i nie są to notowania na żywo.',['Search companies by name or ticker, view daily closing-price charts and check the listing market. The company directory comes from the public SEC file (US reporting companies); price history is retrieved from Stooq and then Yahoo Finance. Coverage is incomplete and quotes are not live.','Suche Unternehmen nach Name oder Ticker, zeige tägliche Schlusskursdiagramme und prüfe den Handelsplatz. Das Verzeichnis stammt aus der öffentlichen SEC-Datei; Kursdaten kommen von Stooq und ersatzweise Yahoo Finance. Die Abdeckung ist unvollständig und nicht live.','Busca empresas por nombre o símbolo, consulta gráficos diarios de cierre y comprueba el mercado. El catálogo procede del archivo público de la SEC; los precios históricos se consultan en Stooq y luego Yahoo Finance. No incluye todas las empresas ni ofrece cotizaciones en tiempo real.','按名称或代码搜索公司，查看每日收盘价图表并确认上市市场。公司目录来自 SEC 公开文件，历史价格尝试从 Stooq 和 Yahoo Finance 获取。覆盖范围不完整，行情并非实时。','Recherchez des sociétés par nom ou symbole, consultez les graphiques des clôtures quotidiennes et vérifiez le marché. Le répertoire provient du fichier public de la SEC ; l’historique vient de Stooq puis Yahoo Finance. La couverture est partielle et les cours ne sont pas en direct.','Pesquise empresas por nome ou ticker, veja gráficos de fechamento diário e confira o mercado. O catálogo vem do arquivo público da SEC; o histórico é consultado no Stooq e depois no Yahoo Finance. A cobertura é parcial e as cotações não são em tempo real.','Ищите компании по названию или тикеру, просматривайте графики дневных цен закрытия и проверяйте биржу. Каталог основан на открытом файле SEC; история цен запрашивается у Stooq, затем у Yahoo Finance. Охват неполный, котировки не в реальном времени.','会社名やティッカーで検索し、日次終値チャートと上場市場を確認できます。企業一覧はSEC公開ファイルに基づき、価格履歴はStooq、次にYahoo Financeから取得します。対象は全企業ではなく、リアルタイム価格ではありません。','Cerca aziende per nome o ticker, visualizza grafici dei prezzi di chiusura giornalieri e controlla il mercato. L’elenco proviene dal file pubblico SEC; lo storico viene richiesto a Stooq e poi a Yahoo Finance. La copertura è parziale e le quotazioni non sono in tempo reale.','ابحث عن الشركات بالاسم أو الرمز، واعرض مخططات أسعار الإغلاق اليومية وتحقق من السوق. يأتي الدليل من ملف SEC العام، ويحاول التطبيق جلب سجل الأسعار من Stooq ثم Yahoo Finance. التغطية غير كاملة والأسعار ليست مباشرة.']);
addUI('Witaj w M&E-AI. Wybierz państwo z listy i zadaj pytanie o dostępne dane publiczne.',['Welcome to M&E-AI. Select a country and ask about available public data.','Willkommen bei M&E-AI. Wähle ein Land und frage nach verfügbaren öffentlichen Daten.','Bienvenido a M&E-AI. Selecciona un país y pregunta por los datos públicos disponibles.','欢迎使用 M&E-AI。选择一个国家并询问可用的公开数据。','Bienvenue dans M&E-AI. Choisissez un pays et posez une question sur les données publiques disponibles.','Bem-vindo ao M&E-AI. Escolha um país e pergunte sobre os dados públicos disponíveis.','Добро пожаловать в M&E-AI. Выберите страну и задайте вопрос об открытых данных.','M&E-AIへようこそ。国を選択し、利用可能な公開データについて質問してください。','Benvenuto in M&E-AI. Seleziona un paese e chiedi informazioni sui dati pubblici disponibili.','مرحباً بك في M&E-AI. اختر دولة واسأل عن البيانات العامة المتاحة.']);
addUI('Załóż konto lub zaloguj się, aby korzystać z giełdy, wyszukiwania internetowego i własnej historii.',['Create an account or log in to use markets, web search and your personal history.','Erstelle ein Konto oder melde dich an, um Börsen, Websuche und deinen Verlauf zu nutzen.','Crea una cuenta o inicia sesión para usar los mercados, la búsqueda web y tu historial.','注册或登录以使用股市、网络搜索和个人历史记录。','Créez un compte ou connectez-vous pour utiliser les marchés, la recherche web et votre historique.','Crie uma conta ou entre para usar os mercados, a pesquisa na web e seu histórico.','Создайте аккаунт или войдите, чтобы пользоваться биржами, веб-поиском и историей.','市場、ウェブ検索、個人履歴を利用するにはアカウントを作成するかログインしてください。','Crea un account o accedi per usare i mercati, la ricerca web e la cronologia personale.','أنشئ حساباً أو سجّل الدخول لاستخدام الأسواق والبحث على الويب وسجلك الشخصي.']);
addUI('Projekt edukacyjny • dane mogą być niepełne lub opóźnione',['Educational project • data may be incomplete or delayed','Bildungsprojekt • Daten können unvollständig oder verzögert sein','Proyecto educativo • los datos pueden estar incompletos o retrasados','教育项目 • 数据可能不完整或有延迟','Projet éducatif • les données peuvent être incomplètes ou retardées','Projeto educativo • os dados podem estar incompletos ou atrasados','Учебный проект • данные могут быть неполными или запаздывать','教育プロジェクト • データが不完全または遅延する場合があります','Progetto educativo • i dati potrebbero essere incompleti o in ritardo','مشروع تعليمي • قد تكون البيانات غير مكتملة أو متأخرة']);
function setLocalizedPlaceholders(){const p={pl:['Wpisz nazwę firmy lub ticker, np. Apple / AAPL','Czego mam poszukać w internecie?','Zapytaj M&E-AI o dane lub informacje...'],en:['Enter company name or ticker, e.g. Apple / AAPL','What should I search for on the web?','Ask M&E-AI about data or information...'],de:['Firmennamen oder Ticker eingeben, z. B. Apple / AAPL','Wonach soll ich im Internet suchen?','Frage M&E-AI nach Daten oder Informationen...'],es:['Escribe el nombre o símbolo, p. ej. Apple / AAPL','¿Qué debo buscar en internet?','Pregunta a M&E-AI sobre datos o información...'],zh:['输入公司名称或股票代码，例如 Apple / AAPL','你想在网上搜索什么？','向 M&E-AI 询问数据或信息…'],fr:['Saisissez le nom ou le symbole, ex. Apple / AAPL','Que dois-je rechercher sur Internet ?','Demandez des données ou des informations à M&E-AI…'],pt:['Digite o nome ou ticker, ex. Apple / AAPL','O que devo pesquisar na internet?','Pergunte ao M&E-AI sobre dados ou informações…'],ru:['Введите название компании или тикер, например Apple / AAPL','Что искать в интернете?','Спросите M&E-AI о данных или информации…'],ja:['会社名またはティッカーを入力（例：Apple / AAPL）','ウェブで何を検索しますか？','データや情報について M&E-AI に質問…'],it:['Inserisci nome o ticker, es. Apple / AAPL','Che cosa devo cercare sul web?','Chiedi a M&E-AI dati o informazioni…'],ar:['أدخل اسم الشركة أو رمزها، مثل Apple / AAPL','ما الذي تريد البحث عنه على الإنترنت؟','اسأل M&E-AI عن البيانات أو المعلومات…']};const a=p[currentLanguage]||p.pl;$('stock-query').placeholder=a[0];$('question').placeholder=a[2];const counterNames={pl:'Np. PlayStation 5 Slim 1 TB',en:'E.g. PlayStation 5 Slim 1 TB',de:'Z. B. PlayStation 5 Slim 1 TB',es:'P. ej. PlayStation 5 Slim 1 TB',zh:'例如 PlayStation 5 Slim 1 TB',fr:'Ex. PlayStation 5 Slim 1 TB',pt:'Ex.: PlayStation 5 Slim 1 TB',ru:'Напр. PlayStation 5 Slim 1 TB',ja:'例：PlayStation 5 Slim 1 TB',it:'Es. PlayStation 5 Slim 1 TB',ar:'مثال: PlayStation 5 Slim 1 TB'};$('counter-name').placeholder=counterNames[currentLanguage]||counterNames.pl;const fx=currentLanguage==='en'?['Base currency or country','Target currency or country']:currentLanguage==='de'?['Basiswährung oder Land','Zielwährung oder Land']:['Waluta lub kraj bazowy','Waluta lub kraj docelowy'];$('currency-base-search').placeholder=fx[0];$('currency-quote-search').placeholder=fx[1];const cp={pl:['Wpisz nazwę państwa, np. Polska','Wpisz nazwę państwa, np. Niemcy'],en:['Type a country, e.g. Poland','Type a country, e.g. Germany'],de:['Land eingeben, z. B. Polen','Land eingeben, z. B. Deutschland'],es:['Escribe un país, p. ej. Polonia','Escribe un país, p. ej. Alemania'],zh:['输入国家，例如波兰','输入国家，例如德国'],fr:['Saisissez un pays, ex. Pologne','Saisissez un pays, ex. Allemagne'],pt:['Digite um país, ex. Polônia','Digite um país, ex. Alemanha'],ru:['Введите страну, например Польша','Введите страну, например Германия'],ja:['国名を入力（例：ポーランド）','国名を入力（例：ドイツ）'],it:['Inserisci un paese, es. Polonia','Inserisci un paese, es. Germania'],ar:['أدخل دولة، مثل بولندا','أدخل دولة، مثل ألمانيا']};const c=cp[currentLanguage]||cp.pl;$('compare-country-a-search').placeholder=c[0];$('compare-country-b-search').placeholder=c[1];}
let currentLanguage=localStorage.getItem('mai-language')||'pl';
function tr(text){return (UI_TEXT[text]&&UI_TEXT[text][currentLanguage])||text;}
function applyLanguage(lang){currentLanguage=LANGUAGE_NAMES[lang]?lang:'pl';localStorage.setItem('mai-language',currentLanguage);$('language-select').value=currentLanguage;if($('language-select-modal'))$('language-select-modal').value=currentLanguage;document.documentElement.lang=currentLanguage;document.documentElement.dir=currentLanguage==='ar'?'rtl':'ltr';
 const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);let node;while(node=walker.nextNode()){if(node.__maiOriginalText===undefined)node.__maiOriginalText=node.nodeValue;const raw=node.__maiOriginalText,trimmed=raw.trim();if(UI_TEXT[trimmed])node.nodeValue=raw.replace(trimmed,tr(trimmed));}
 $('country-search').placeholder=tr('Wpisz nazwę kraju…');$('country-search').setAttribute('aria-label',tr('Wyszukaj kraj'));setLocalizedPlaceholders();renderCountryOptions();fillCompareCountries();if(document.querySelector('.page-view[data-view="country"].active'))loadCountry();if(document.querySelector('.page-view[data-view="comparison"].active'))loadComparison();
}
$('language-select').addEventListener('change',e=>applyLanguage(e.target.value));
const fmt=n=>n==null?tr('Brak danych'):new Intl.NumberFormat(currentLanguage==='zh'?'zh-CN':currentLanguage,{maximumFractionDigits:0}).format(n);
const money=n=>n==null?tr('Brak danych'):'$'+new Intl.NumberFormat(currentLanguage==='zh'?'zh-CN':currentLanguage,{notation:'compact',maximumFractionDigits:2}).format(n);
const economyMeta={gdp_growth:['Wzrost PKB','percent'],gdp_per_capita:['PKB na mieszkańca','money'],inflation:['Inflacja CPI','percent'],unemployment:['Bezrobocie','percent'],exports:['Eksport towarów i usług','money'],imports:['Import towarów i usług','money'],exports_pct:['Eksport / PKB','percent'],imports_pct:['Import / PKB','percent'],fdi:['Inwestycje zagraniczne netto','money'],government_debt:['Dług publiczny / PKB','percent'],agriculture:['Rolnictwo / PKB','percent'],industry:['Przemysł / PKB','percent'],services:['Usługi / PKB','percent'],exchange_rate:['Kurs walutowy','number'],reserves:['Rezerwy międzynarodowe','money'],population_growth:['Przyrost ludności','percent'],urban_population:['Ludność miejska','percent']};
function renderEconomy(data){const root=$('economy-grid');root.innerHTML='';const indicators=data.indicators||{};Object.entries(economyMeta).forEach(([key,meta])=>{const item=indicators[key];const card=document.createElement('article');card.className='economy-card panel';const label=document.createElement('small');label.textContent=tr(meta[0]);const value=document.createElement('strong');let shown=tr('Brak danych');if(item&&item.value!==null){if(meta[1]==='money')shown=money(item.value);else if(meta[1]==='percent')shown=Number(item.value).toLocaleString(currentLanguage==='zh'?'zh-CN':currentLanguage,{maximumFractionDigits:2})+'%';else shown=Number(item.value).toLocaleString(currentLanguage==='zh'?'zh-CN':currentLanguage,{maximumFractionDigits:4});}value.textContent=shown;const year=document.createElement('span');year.className='muted';year.textContent=item?tr('Rok obserwacji:')+' '+item.year:tr('Brak obserwacji w źródle');card.append(label,value,year);const code=document.createElement('span');code.className='muted';code.textContent=tr('Kod wskaźnika:')+' '+((data.indicator_codes||{})[key]||'—');card.appendChild(code);if((data.indicator_codes||{})[key]){const link=document.createElement('a');link.href='https://data.worldbank.org/indicator/'+data.indicator_codes[key]+'?locations='+encodeURIComponent(data.iso3||data.code);link.target='_blank';link.rel='noopener';link.textContent=tr('Otwórz źródło ↗');link.style='display:inline-block;margin-top:8px;color:var(--mint);font-size:10px';card.appendChild(link);}root.appendChild(card);});const balance=document.createElement('article');balance.className='economy-card panel';const bLabel=document.createElement('small');bLabel.textContent='Saldo eksportu i importu';const bValue=document.createElement('strong');bValue.textContent=data.trade_balance===null?'Brak danych':money(data.trade_balance);const bYear=document.createElement('span');bYear.className='muted';const exp=indicators.exports,imp=indicators.imports;bYear.textContent=exp&&imp?'Obliczenie z eksportu ('+exp.year+') i importu ('+imp.year+')':'Nie można obliczyć bez obu wartości';balance.append(bLabel,bValue,bYear);root.appendChild(balance);}
let countryRows=[];
function countryLabel(item){
 try{const display=new Intl.DisplayNames([currentLanguage],{type:'region'});const label=display.of(item.code);if(label&&label!==item.code)return label;}catch(e){}
 return item.name;
}
function renderCountryOptions(){
 const selected=country.value||'PL';country.innerHTML='';
 countryRows.forEach(item=>{const option=document.createElement('option');option.value=item.code;option.textContent=countryLabel(item);country.appendChild(option);});
 country.value=countryRows.some(item=>item.code===selected)?selected:(countryRows.some(item=>item.code==='PL')?'PL':(countryRows[0]?.code||''));
 if(country.value)$('country-title').textContent=country.options[country.selectedIndex]?.text||'';
 $('country-search').value=country.options[country.selectedIndex]?.text||'';
}
function showCountrySuggestions(query){
 const box=$('country-suggestions');box.innerHTML='';const q=query.trim().toLocaleLowerCase();
 if(!q){box.hidden=true;return;}
 const matches=countryRows.filter(item=>[item.name,countryLabel(item),item.code].some(value=>String(value||'').toLocaleLowerCase().includes(q))).slice(0,12);
 matches.forEach(item=>{const el=document.createElement('div');el.className='country-suggestion';el.textContent=countryLabel(item)+' ('+item.code+')';el.addEventListener('click',()=>{country.value=item.code;$('country-search').value=countryLabel(item);box.hidden=true;loadCountry();loadCatalog();});box.appendChild(el);});box.hidden=!matches.length;
}
$('country-search').addEventListener('input',e=>showCountrySuggestions(e.target.value));
$('country-search').addEventListener('keydown',e=>{if(e.key==='Escape')$('country-suggestions').hidden=true;if(e.key==='Enter'){const first=$('country-suggestions').firstElementChild;if(first){e.preventDefault();first.click();}}});
document.addEventListener('click',e=>{if(!e.target.closest('.country-autocomplete'))$('country-suggestions').hidden=true;});
async function loadCountries(){
 try{
  const response=await fetch('/api/countries'); if(!response.ok)throw Error('countries');
  const rows=await response.json();if(!Array.isArray(rows)||!rows.length)throw Error('empty country list');
  countryRows=rows;renderCountryOptions();fillCompareCountries();
  $('country-count').textContent=(currentLanguage==='pl'?'Państwa i gospodarki w katalogu World Bank: ':currentLanguage==='en'?'Countries and economies in World Bank catalog: ':'Countries in World Bank catalog: ')+rows.length;
 }catch(error){$('country-count').textContent=currentLanguage==='en'?'Could not load the World Bank country list. Please try again.':'Nie można pobrać pełnego katalogu państw z World Bank API. Odśwież stronę za chwilę.';}
}

function fillCompareCountries(){
 const a=$('compare-country-a'),b=$('compare-country-b');if(!a||!b||!countryRows.length)return;
 const oldA=a.value||country.value||'PL',oldB=b.value||'US';
 const pairs=[['a',a,oldA],['b',b,oldB]];
 pairs.forEach(([side,select,oldCode])=>{
  select.innerHTML='';const list=$('compare-country-'+side+'-options');list.innerHTML='';
  countryRows.forEach(item=>{const op=document.createElement('option');op.value=item.code;op.textContent=countryLabel(item)+' ('+item.code+')';select.appendChild(op);
   const suggestion=document.createElement('option');suggestion.value=countryLabel(item);suggestion.label=item.code+' · '+item.name;list.appendChild(suggestion);
  });
  select.value=countryRows.some(x=>x.code===oldCode)?oldCode:(countryRows[0]?.code||'');
  $('compare-country-'+side+'-search').value=countryLabel(countryRows.find(x=>x.code===select.value)||countryRows[0]);
 });
}
function resolveCompareCountry(side){
 const input=$('compare-country-'+side+'-search'),select=$('compare-country-'+side),raw=input.value.trim().toLocaleLowerCase();
 if(!raw)return false;
 const match=countryRows.find(item=>[item.name,countryLabel(item),item.code].some(value=>String(value||'').toLocaleLowerCase()===raw));
 if(!match){$('comparison-status').textContent=tr('Wybierz państwo z podpowiedzi listy lub wpisz pełną nazwę.');return false;}
 select.value=match.code;input.value=countryLabel(match);return true;
}
function handleCompareCountryInput(side){
 const input=$('compare-country-'+side+'-search');
 input.addEventListener('change',()=>{if(resolveCompareCountry(side))loadComparison();});
 input.addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();if(resolveCompareCountry(side))loadComparison();}});
}
const compareMetricSpecs=[
 {group:'Informacje ogólne',key:'population',label:'Populacja',type:'number',direction:'neutral'},
 {group:'Informacje ogólne',key:'land_area',label:'Powierzchnia (km²)',type:'number',direction:'neutral'},
 {group:'Gospodarka',key:'gdp',label:'PKB (USD)',type:'money',direction:'higher'},
 {group:'Gospodarka',key:'gdp_growth',label:'Wzrost PKB',type:'percent',direction:'higher'},
 {group:'Gospodarka',key:'gdp_per_capita',label:'PKB na mieszkańca',type:'money',direction:'higher'},
 {group:'Gospodarka',key:'inflation',label:'Inflacja CPI',type:'percent',direction:'lower'},
 {group:'Gospodarka',key:'unemployment',label:'Bezrobocie',type:'percent',direction:'lower'},
 {group:'Gospodarka',key:'exports',label:'Eksport',type:'money',direction:'higher'},
 {group:'Gospodarka',key:'imports',label:'Import',type:'money',direction:'neutral'},
 {group:'Gospodarka',key:'trade_balance',label:'Saldo eksportu i importu',type:'money',direction:'higher'},
 {group:'Gospodarka',key:'exports_pct',label:'Eksport / PKB',type:'percent',direction:'higher'},
 {group:'Gospodarka',key:'imports_pct',label:'Import / PKB',type:'percent',direction:'neutral'},
 {group:'Gospodarka',key:'government_debt',label:'Dług publiczny / PKB',type:'percent',direction:'lower'},
 {group:'Gospodarka',key:'fdi',label:'Inwestycje zagraniczne netto',type:'money',direction:'higher'},
 {group:'Gospodarka',key:'agriculture',label:'Rolnictwo / PKB',type:'percent',direction:'neutral'},
 {group:'Gospodarka',key:'industry',label:'Przemysł / PKB',type:'percent',direction:'neutral'},
 {group:'Gospodarka',key:'services',label:'Usługi / PKB',type:'percent',direction:'neutral'},
 {group:'Gospodarka',key:'exchange_rate',label:'Kurs walutowy',type:'number',direction:'neutral'},
 {group:'Gospodarka',key:'reserves',label:'Rezerwy międzynarodowe',type:'money',direction:'higher'},
 {group:'Gospodarka',key:'population_growth',label:'Przyrost ludności',type:'percent',direction:'neutral'},
 {group:'Gospodarka',key:'urban_population',label:'Ludność miejska',type:'percent',direction:'neutral'},
 {group:'Militaria',key:'military_expenditure',label:'Wydatki wojskowe (USD)',type:'money',direction:'neutral'},
 {group:'Militaria',key:'defense_share',label:'Wydatki wojskowe / PKB',type:'percent',direction:'neutral'},
 {group:'Militaria',key:'personnel',label:'Personel w czynnej służbie',type:'number',direction:'neutral'},
 {group:'Militaria',key:'personnel_per_1000',label:'Personel / 1000 mieszkańców',type:'number',direction:'neutral'}
];
function compareMetricValue(data,key){
 if(key==='trade_balance')return data.trade_balance==null?null:{value:data.trade_balance,year:'—'};
 if(key==='personnel_per_1000')return data.personnel_per_1000==null?null:{value:data.personnel_per_1000,year:data.personnel?.year||'—'};
 return data[key]!==undefined&&data[key]!==null?data[key]:(data.indicators?.[key]??null);
}
function formatCompareValue(item,type){
 if(!item||item.value==null)return tr('Brak danych');
 const n=Number(item.value);if(!Number.isFinite(n))return tr('Brak danych');
 if(type==='money')return money(n);
 if(type==='percent')return n.toLocaleString(currentLanguage==='zh'?'zh-CN':currentLanguage,{maximumFractionDigits:2})+'%';
 return n.toLocaleString(currentLanguage==='zh'?'zh-CN':currentLanguage,{maximumFractionDigits:2});
}
function compareWinner(a,b,direction){
 if(!a||a.value==null||!b||b.value==null)return 'missing';
 const av=Number(a.value),bv=Number(b.value);if(!Number.isFinite(av)||!Number.isFinite(bv))return 'missing';
 if(Math.abs(av-bv)<Math.max(1e-9,Math.max(Math.abs(av),Math.abs(bv))*1e-9))return 'tie';
 if(direction==='higher')return av>bv?'a':'b';
 if(direction==='lower')return av<bv?'a':'b';
 return av>bv?'a-higher':'b-higher';
}
function compareStatus(which,winner,direction){
 // compareWinner() zawsze zwraca wynik względem pierwszej wartości,
 // czyli kraju aktualnie renderowanego w tej kolumnie. Nie wolno
 // porównywać tego wyniku z globalnym oznaczeniem kolumny A/B —
 // powodowało to identyczne etykiety po obu stronach.
 if(winner==='missing')return '';
 if(winner==='tie')return tr('Remis');
 if(direction==='neutral'){
  if(winner==='a-higher')return tr('Większa wartość');
  if(winner==='b-higher')return tr('Mniejsza wartość');
 }
 return winner==='a' ? tr('Przewaga') : '';
}
function renderComparisonCard(root,data,which,other){
 const card=document.createElement('article');card.className='compare-country panel';
 const title=document.createElement('h4');const countryEntry=countryRows.find(x=>x.code===data.code);title.textContent=countryEntry?countryLabel(countryEntry):data.name;card.appendChild(title);
 const cap=document.createElement('div');cap.className='compare-capital';cap.textContent=tr('Stolica:')+' '+(data.capital||tr('Brak danych'));card.appendChild(cap);
 const context=document.createElement('div');context.className='muted';context.textContent=[data.region?tr(data.region):'',data.income_level?tr(data.income_level):''].filter(Boolean).join(' · ');card.appendChild(context);
 let lastGroup='';
 compareMetricSpecs.forEach(spec=>{
  const item=compareMetricValue(data,spec.key),otherItem=compareMetricValue(other,spec.key);
  if(spec.group!==lastGroup){lastGroup=spec.group;const group=document.createElement('div');group.className='compare-group-title';group.textContent=tr(spec.group);card.appendChild(group);}
  const row=document.createElement('div');row.className='compare-metric';
  const label=document.createElement('span');label.textContent=tr(spec.label);row.appendChild(label);
  const valueWrap=document.createElement('div');const val=document.createElement('strong');val.textContent=formatCompareValue(item,spec.type);valueWrap.appendChild(val);
  if(item&&item.year){const year=document.createElement('small');year.textContent=tr('Rok obserwacji:')+' '+item.year;valueWrap.appendChild(year);}
  const winner=compareWinner(item,otherItem,spec.direction),status=compareStatus(which,winner,spec.direction);
  if(status){const badge=document.createElement('span');badge.className='compare-badge'+(status===tr('Remis')?' neutral':'');badge.textContent=status;valueWrap.appendChild(badge);}
  row.appendChild(valueWrap);card.appendChild(row);
 });
 root.appendChild(card);
}
let compareRequestToken=0;
async function loadComparison(forceRefresh=false){
 const a=$('compare-country-a')?.value,b=$('compare-country-b')?.value;if(!a||!b)return;
 const token=++compareRequestToken;$('comparison-status').textContent=currentLanguage==='en'?'Refreshing country data…':'Odświeżanie danych obu państw…';
 try{
  const suffix=forceRefresh?'?refresh=1':'';const [ra,rb]=await Promise.all([fetch('/api/country/'+encodeURIComponent(a)+suffix),fetch('/api/country/'+encodeURIComponent(b)+suffix)]);
  const [da,db]=await Promise.all([ra.json(),rb.json()]);if(!ra.ok||!rb.ok)throw Error(da.error||db.error||'Nie udało się pobrać danych państw.');if(token!==compareRequestToken)return;
  const root=$('comparison-columns');root.innerHTML='';renderComparisonCard(root,da,'a',db);renderComparisonCard(root,db,'b',da);
  const updated={pl:'Porównanie zaktualizowane.',en:'Comparison updated.',de:'Vergleich aktualisiert.',es:'Comparación actualizada.',zh:'比较已更新。',fr:'Comparaison mise à jour.',pt:'Comparação atualizada.',ru:'Сравнение обновлено.',ja:'比較を更新しました。',it:'Confronto aggiornato.',ar:'تم تحديث المقارنة.'};const qa=da.data_quality||{},qb=db.data_quality||{};const quality=currentLanguage==='en'?` Data availability: ${qa.available??'—'}/${qa.total??'—'} and ${qb.available??'—'}/${qb.total??'—'} indicators.`:` Dostępność: ${qa.available??'—'}/${qa.total??'—'} i ${qb.available??'—'}/${qb.total??'—'} wskaźników.`;$('comparison-status').textContent=updated[currentLanguage]+quality+' '+tr('Stolica jest pod nazwą każdego państwa i nie jest punktowana.');
 }catch(e){if(token===compareRequestToken)$('comparison-status').textContent=e.message;}
}
$('compare-country-a').addEventListener('change',loadComparison);$('compare-country-b').addEventListener('change',loadComparison);$('comparison-refresh').addEventListener('click',()=>loadComparison(true));handleCompareCountryInput('a');handleCompareCountryInput('b');

let authMode='login';
function setAuthMode(mode){authMode=mode;$('auth-confirm').classList.toggle('auth-hidden',mode!=='register');$('auth-submit').textContent=mode==='register'?tr('STWÓRZ KONTO'):tr('ZALOGUJ SIĘ');$('auth-error').textContent='';$('auth-password').autocomplete=mode==='register'?'new-password':'current-password';}
$('show-login').addEventListener('click',()=>setAuthMode('login'));
$('show-register').addEventListener('click',()=>setAuthMode('register'));
async function checkSession(){try{const r=await fetch('/api/me');const d=await r.json();if(r.ok&&d.user){$('auth-cover').classList.add('auth-hidden');activeUsername=d.user;$('profile-label').textContent='Zalogowano: '+d.user;if(d.avatar)$('avatar-preview').src=d.avatar;loadHistory();loadMovers();loadSimulationHistory();loadImageHistory();}else{$('auth-cover').classList.remove('auth-hidden');}}catch(e){$('auth-error').textContent='Nie można połączyć się z serwerem.';}}
$('auth-form').addEventListener('submit',async e=>{e.preventDefault();$('auth-error').textContent='';const username=$('auth-username').value.trim(),password=$('auth-password').value,confirm=$('auth-confirm').value;if(authMode==='register'&&password!==confirm){$('auth-error').textContent='Hasła nie są identyczne.';return;}try{const r=await fetch('/api/'+(authMode==='register'?'register':'login'),{credentials:'same-origin',method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username,password,confirm})});const d=await r.json();if(!r.ok)throw Error(d.error||'Nie udało się zalogować.');$('auth-cover').classList.add('auth-hidden');activeUsername=d.user;$('profile-label').textContent='Zalogowano: '+d.user;loadHistory();loadMovers();loadSimulationHistory();loadImageHistory();}catch(err){$('auth-error').textContent=err.message;}});
$('logout-button').addEventListener('click',async()=>{await fetch('/api/logout',{method:'POST'});$('auth-cover').classList.remove('auth-hidden');activeUsername='';$('profile-label').textContent='Nie zalogowano';});
const counterPhoto=$('counter-photo');let counterOcrText='';
counterPhoto.addEventListener('change',async()=>{const f=counterPhoto.files[0];counterOcrText='';if(!f){$('counter-preview').hidden=true;return;}if(f.size>1500000){alert('Maksymalny rozmiar zdjęcia to 1,5 MB.');counterPhoto.value='';return;}const reader=new FileReader();reader.onload=async()=>{$('counter-preview').src=reader.result;$('counter-preview').hidden=false;$('counter-ocr-status').textContent='Odczytuję tekst ze zdjęcia…';try{if(!window.Tesseract)throw Error('Biblioteka OCR jest niedostępna.');const result=await Tesseract.recognize(reader.result,'eng+pol');counterOcrText=(result.data.text||'').replace(/\s+/g,' ').trim().slice(0,900);$('counter-ocr-status').textContent=counterOcrText?'Odczytany tekst: '+counterOcrText:'Nie znaleziono czytelnego tekstu. Wpisz nazwę ręcznie.';if(!$('counter-name').value.trim()&&counterOcrText){$('counter-name').value=counterOcrText.split(/[,;|]/)[0].slice(0,180);}}catch(e){$('counter-ocr-status').textContent='OCR niedostępny: '+e.message+' Wpisz nazwę ręcznie.';}};reader.readAsDataURL(f);});
$('counter-estimate').addEventListener('click',async()=>{let name=$('counter-name').value.trim(),condition=$('counter-condition').value,notes=$('counter-notes').value.trim(),file=counterPhoto.files[0];if(name.length<3&&counterOcrText.length>=3){name=counterOcrText.slice(0,180);$('counter-name').value=name;}if(name.length<3){alert('Wpisz nazwę lub model przedmiotu.');return;}const out=$('counter-result');out.textContent='Wyszukiwanie porównywalnych ofert z wielu serwisów…';$('counter-estimate').disabled=true;try{let photo='';if(file){photo=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=reject;reader.readAsDataURL(file);});}const combinedNotes=[notes,counterOcrText?'Tekst odczytany ze zdjęcia (OCR): '+counterOcrText:''].filter(Boolean).join(' | ');const r=await fetch('/api/counter/estimate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name,condition,notes:combinedNotes,photo,language:currentLanguage})});const d=await r.json();if(!r.ok)throw Error(d.error||'Nie udało się przygotować wyceny.');out.textContent=d.answer;}catch(e){out.textContent=e.message;}finally{$('counter-estimate').disabled=false;}});

$('country-refresh').addEventListener('click',()=>loadCountry(true));
checkSession();
async function loadCountry(forceRefresh=false){
 if(!country.value)return;
 $('country-title').textContent=country.options[country.selectedIndex]?.text||'';
 try{
  const response=await fetch('/api/country/'+country.value+(forceRefresh?'?refresh=1':'')),data=await response.json();if(!response.ok)throw Error(data.error||'country');
  const quality=data.data_quality||{};const qText=currentLanguage==='en'?`Data loaded: ${quality.available??'—'}/${quality.total??'—'} indicators.`:`Pobrano: ${quality.available??'—'}/${quality.total??'—'} wskaźników.`;$('country-data-status').textContent=qText+(quality.fetch_errors?.length?(currentLanguage==='en'?' Some sources timed out; cached values are used where available.':' Część źródeł nie odpowiedziała; wykorzystano ostatnie dostępne wartości.'):'');
  $('population').textContent=data.population?fmt(data.population.value):'Brak danych';$('population-year').textContent=data.population?tr('Rok:')+' '+data.population.year+(data.population.source?' · '+data.population.source:''):tr('Brak danych');
  $('gdp').textContent=data.gdp?money(data.gdp.value):'Brak danych';$('gdp-year').textContent=data.gdp?tr('Rok:')+' '+data.gdp.year:tr('Brak danych');
  $('defense').textContent=data.defense_share?Number(data.defense_share.value).toFixed(2)+'%':'Brak danych';$('defense-year').textContent=data.defense_share?tr('Rok:')+' '+data.defense_share.year+' · '+(data.defense_share_source||'public source'):tr('Brak obserwacji w źródle');
  $('personnel-label').textContent=tr('Personel w czynnej służbie');
  $('personnel').textContent=data.personnel?fmt(data.personnel.value):'Brak danych';$('personnel-year').textContent=data.personnel?tr('Rok:')+' '+data.personnel.year+' · '+(data.personnel_source||'public source'):tr('Brak obserwacji w źródle');
  $('personnel-definition').textContent=data.personnel_scope==='active_regular'?tr('Regularne siły zbrojne; rezerwy nie są wliczane.'):data.personnel_scope==='active_with_paramilitary'?tr('Czynne siły i kwalifikowane formacje paramilitarne; rezerwy nie są wliczane.'):tr('Brak porównywalnej obserwacji.');
  $('military-spending').textContent=data.reported_spending!=null?money(data.reported_spending):'Brak danych';
  $('military-spending-year').textContent=data.military_expenditure?tr('Rok:')+' '+data.military_expenditure.year+' · '+(data.military_expenditure_source||'public source'):tr('Brak obserwacji w źródle');
  $('personnel-ratio').textContent=data.personnel_per_1000!=null?Number(data.personnel_per_1000).toFixed(2):'Brak danych';
  $('capital').textContent=data.capital||'Brak danych';$('region').textContent=data.region||'Brak danych';$('income-level').textContent=data.income_level||'Brak danych';
  $('land-area').textContent=data.land_area?fmt(data.land_area.value):'Brak danych';$('land-area-year').textContent=data.land_area?tr('Rok:')+' '+data.land_area.year:tr('Brak danych');
  
  renderEconomy(data);
 }catch(error){$('country-data-status').textContent=(error.message||tr('Nie udało się pobrać danych. Spróbuj ponownie.'))+' · '+tr('Poprzednio wyświetlone wartości pozostają widoczne.');}
}
country.addEventListener('change',()=>{$('country-search').value=country.options[country.selectedIndex]?.text||'';loadCountry();loadCatalog();});
$('chatform').addEventListener('submit',async event=>{event.preventDefault();const message=$('question').value.trim();if(!message)return;$('question').value='';await askAssistant(message);});
async function askAssistant(message){
 addBubble(message,'user');
 try{const response=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({country:country.value,country_name:country.options[country.selectedIndex]?.text||'',language:currentLanguage,message,web_search:true})});const data=await response.json();addBubble(data.answer,'bot');}
 catch(error){addBubble('Nie udało się połączyć z serwerem. Sprawdź internet.','bot');}
}
function addBubble(message,who){const element=document.createElement('div');element.className='bubble '+who;element.textContent=message;$('chatlog').appendChild(element);$('chatlog').scrollTop=$('chatlog').scrollHeight;}

// M&E-AI profile, currency and market widgets
let currencyChartState=null;function drawSimpleChart(canvasId, points, label){const c=$(canvasId);if(!c)return;const ctx=c.getContext('2d'),w=c.clientWidth||700,h=c.clientHeight||320,dpr=window.devicePixelRatio||1;c.width=w*dpr;c.height=h*dpr;ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h);if(!points.length){ctx.fillStyle='#9aabb5';ctx.fillText('Brak danych wykresu',12,24);currencyChartState=null;return;}const vals=points.map(x=>Number(x.close)).filter(Number.isFinite),min=Math.min(...vals),max=Math.max(...vals),span=max-min||Math.max(Math.abs(max)*.01,1),plot={left:64,right:w-18,top:22,bottom:h-48};const xAt=i=>plot.left+i*(plot.right-plot.left)/Math.max(1,points.length-1),yAt=v=>plot.bottom-(v-min)/span*(plot.bottom-plot.top);ctx.font='10px sans-serif';ctx.strokeStyle='#293a44';ctx.fillStyle='#a9bac4';ctx.lineWidth=1;for(let i=0;i<5;i++){const y=plot.top+i*(plot.bottom-plot.top)/4;ctx.beginPath();ctx.moveTo(plot.left,y);ctx.lineTo(plot.right,y);ctx.stroke();ctx.fillText((max-span*i/4).toLocaleString(currentLanguage,{maximumFractionDigits:5}),3,y+3);}for(let i=0;i<5;i++){const index=Math.round(i*(points.length-1)/4),x=xAt(index);ctx.beginPath();ctx.moveTo(x,plot.top);ctx.lineTo(x,plot.bottom);ctx.stroke();ctx.fillText(String(points[index].date||'').slice(0,10),Math.max(plot.left,x-22),plot.bottom+17);}ctx.strokeStyle='#69e0bd';ctx.lineWidth=2;ctx.beginPath();points.forEach((p,i)=>{const x=xAt(i),y=yAt(Number(p.close));i?ctx.lineTo(x,y):ctx.moveTo(x,y)});ctx.stroke();ctx.fillStyle='#eaf1f5';ctx.fillText(label,plot.left,13);currencyChartState={points,plot,xAt,yAt};}const currencyCanvas=$('currency-chart');currencyCanvas.addEventListener('mousemove',e=>{if(!currencyChartState)return;const g=currencyChartState,rect=currencyCanvas.getBoundingClientRect(),x=e.clientX-rect.left;if(x<g.plot.left||x>g.plot.right)return;const idx=Math.max(0,Math.min(g.points.length-1,Math.round((x-g.plot.left)/(g.plot.right-g.plot.left)*(g.points.length-1)))),p=g.points[idx],ctx=currencyCanvas.getContext('2d'),dpr=devicePixelRatio||1;ctx.save();ctx.setTransform(dpr,0,0,dpr,0,0);drawSimpleChart('currency-chart',g.points,'');const now=currencyChartState,px=now.xAt(idx),py=now.yAt(Number(p.close));ctx.strokeStyle='#d5e5e9';ctx.setLineDash([4,4]);ctx.beginPath();ctx.moveTo(px,now.plot.top);ctx.lineTo(px,now.plot.bottom);ctx.moveTo(now.plot.left,py);ctx.lineTo(now.plot.right,py);ctx.stroke();ctx.setLineDash([]);ctx.fillStyle='#eaf1f5';ctx.fillText((p.date||'')+' · '+Number(p.close).toLocaleString(currentLanguage,{maximumFractionDigits:6}),Math.min(now.plot.right-170,Math.max(now.plot.left,px+8)),Math.max(now.plot.top+12,py-8));ctx.restore();});currencyCanvas.addEventListener('mouseleave',()=>{if(currencyChartState)drawSimpleChart('currency-chart',currencyChartState.points,'');});
async function loadCurrencies(){try{const r=await fetch('/api/currencies');const a=await r.json();['base','quote'].forEach((which,i)=>{const el=$('currency-'+which);el.innerHTML='';a.forEach(x=>{const o=document.createElement('option');o.value=x.code;o.textContent=x.code+' — '+x.name;el.append(o)});el.value=i?'PLN':'EUR';const dl=$('currency-options-'+which);dl.innerHTML='';a.forEach(x=>{const o=document.createElement('option');o.value=x.code+' — '+x.name;dl.append(o);});});}catch(e){}}
function matchCurrency(text){const q=text.trim().toLowerCase();if(!q)return '';const aliases={'polska':'PLN','poland':'PLN','niemcy':'EUR','germany':'EUR','deutschland':'EUR','francja':'EUR','france':'EUR','hiszpania':'EUR','spain':'EUR','españa':'EUR','włochy':'EUR','italy':'EUR','niderlandy':'EUR','netherlands':'EUR','belgia':'EUR','belgium':'EUR','austria':'EUR','portugalia':'EUR','portugal':'EUR','irlandia':'EUR','ireland':'EUR','grecja':'EUR','greece':'EUR','finlandia':'EUR','finland':'EUR','usa':'USD','united states':'USD','stany zjednoczone':'USD','wielka brytania':'GBP','united kingdom':'GBP','uk':'GBP','japonia':'JPY','japan':'JPY','chiny':'CNY','china':'CNY','kanada':'CAD','canada':'CAD','szwajcaria':'CHF','switzerland':'CHF','australia':'AUD','nowa zelandia':'NZD','new zealand':'NZD','norwegia':'NOK','norway':'NOK','szwecja':'SEK','sweden':'SEK','dania':'DKK','denmark':'DKK','czechy':'CZK','czechia':'CZK','węgry':'HUF','hungary':'HUF','rumunia':'RON','romania':'RON','indie':'INR','india':'INR','brazylia':'BRL','brazil':'BRL','meksyk':'MXN','mexico':'MXN','korea południowa':'KRW','south korea':'KRW','turcja':'TRY','turkey':'TRY','republika południowej afryki':'ZAR','south africa':'ZAR','singapur':'SGD','singapore':'SGD','hong kong':'HKD'};if(aliases[q])return aliases[q];const opts=[...$('currency-base').options];const found=opts.find(o=>o.value.toLowerCase()===q||o.text.toLowerCase().includes(q));return found?.value||'';}
['base','quote'].forEach(which=>{const input=$('currency-'+which+'-search');const apply=()=>{const code=matchCurrency(input.value);if(code){$('currency-'+which).value=code;input.setCustomValidity('');}else if(input.value.trim()){input.setCustomValidity('Wybierz walutę z podpowiedzi lub wpisz poprawny kod, np. USD.');}else input.setCustomValidity('');};input.addEventListener('input',apply);input.addEventListener('change',apply);input.addEventListener('keydown',e=>{if(e.key==='Enter'){apply();input.blur();}});});
async function loadCurrency(){const base=$('currency-base').value,quote=$('currency-quote').value;$('currency-value').textContent='Pobieranie danych…';try{const r=await fetch('/api/currency/history?base='+base+'&quote='+quote);const d=await r.json();if(!r.ok)throw Error(d.error);$('currency-detail').style.display='block';$('currency-value').textContent='1 '+base+' = '+Number(d.rate).toLocaleString(currentLanguage,{maximumFractionDigits:6})+' '+quote+' · '+d.last_updated+' · '+d.source;drawSimpleChart('currency-chart',d.history||[],base+'/'+quote);}catch(e){$('currency-value').textContent=e.message;}}
$('currency-load').addEventListener('click',loadCurrency);loadCurrencies();
function renderMoverRows(id,items,field){const root=$(id);root.innerHTML='';(items||[]).forEach(x=>{const row=document.createElement('div');row.className='mover-row';row.style.cursor='pointer';row.title='Otwórz szczegóły i wykres';row.addEventListener('click',()=>{if(id==='stock-gainers'||id==='stock-losers'){searchStocks(x.symbol,true);}else if(x.code){$('currency-base').value='EUR';$('currency-quote').value=x.code;loadCurrency();}});const a=document.createElement('span');a.textContent=(x.symbol||x.code)+' · '+(x.name||'');const b=document.createElement('b');b.textContent=(x.change_pct>0?'+':'')+x.change_pct+'%';row.append(a,b);root.append(row);});if(!items?.length)root.textContent='Brak dostępnych danych.';}
async function loadMovers(){try{const r=await fetch('/api/markets/movers');const d=await r.json();if(!r.ok)throw Error(d.error);renderMoverRows('fx-gainers',d.gainers);renderMoverRows('fx-losers',d.losers);}catch(e){['fx-gainers','fx-losers'].forEach(id=>$(id).textContent='Dane chwilowo niedostępne.');}try{const r=await fetch('/api/markets/stock-movers');const d=await r.json();if(!r.ok)throw Error(d.error);renderMoverRows('stock-gainers',d.gainers);renderMoverRows('stock-losers',d.losers);document.querySelector('#stock-gainers').parentElement.querySelector('b').textContent='Największe wzrosty · '+(d.period||'ostatnie dane');document.querySelector('#stock-losers').parentElement.querySelector('b').textContent='Największe spadki · '+(d.period||'ostatnie dane');$('stock-movers-updated').textContent=d.market_time||d.updated_at||'czas niedostępny';}catch(e){['stock-gainers','stock-losers'].forEach(id=>$(id).textContent='Dane chwilowo niedostępne.');}}
loadMovers();
$('device-mode').value=localStorage.getItem('meai-device')||'auto';function setDevice(){const v=$('device-mode').value;localStorage.setItem('meai-device',v);document.body.dataset.device=v==='auto'?(innerWidth<600?'phone':innerWidth<1000?'tablet':'computer'):v;}$('device-save').addEventListener('click',setDevice);window.addEventListener('resize',()=>{if($('device-mode').value==='auto')setDevice();});setDevice();
$('avatar-save').addEventListener('click',async()=>{const f=$('avatar-file').files[0];if(!f)return alert('Wybierz plik graficzny.');if(f.size>1500000)return alert('Maksymalny rozmiar zdjęcia to 1,5 MB.');const reader=new FileReader();reader.onload=async()=>{const r=await fetch('/api/profile/avatar',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({data:reader.result})});const d=await r.json();if(!r.ok)alert(d.error||'Błąd zapisu');else $('avatar-preview').src=d.avatar;};reader.readAsDataURL(f);});


applyLanguage(currentLanguage);
const initialView=location.hash.replace('#','');if(['dashboard','country','comparison','markets','currency','history','settings'].includes(initialView))showPage(initialView);
loadCountries().then(loadCountry);

// Giełda: sugestie z serwera, wykres cen dziennych.
let stockTimer=null, activeStock=null;
$('stock-query').addEventListener('input',()=>{clearTimeout(stockTimer);const q=$('stock-query').value.trim();if(q.length<2){$('stock-suggestions').hidden=true;return;}stockTimer=setTimeout(()=>searchStocks(q,false),550);});
$('stock-search-button').addEventListener('click',()=>searchStocks($('stock-query').value,true));
async function searchStocks(q,openFirst){if(q.trim().length<2)return;$('stock-status').textContent='Wyszukiwanie spółek na wielu giełdach…';try{const r=await fetch('/api/stocks/search?q='+encodeURIComponent(q));const d=await r.json();if(!r.ok)throw Error(d.error||'Błąd wyszukiwania');const box=$('stock-suggestions');box.innerHTML='';(d.results||[]).forEach(item=>{const el=document.createElement('div');el.className='suggestion';const name=document.createElement('b');name.textContent=item.name+' ('+item.symbol+')';const meta=document.createElement('small');meta.textContent=[item.exchange,item.country].filter(Boolean).join(' · ');el.append(name,meta);el.addEventListener('click',()=>openStock(item));box.appendChild(el);});box.hidden=!(d.results||[]).length;$('stock-status').textContent=d.results?.length?'Znaleziono '+d.results.length+' wyników. Wybierz firmę.':'Nie znaleziono spółki w dostępnych publicznych katalogach.';if(openFirst&&d.results?.length)openStock(d.results[0]);}catch(e){$('stock-status').textContent=e.message;}}
let activeStockPoints=[];
async function openStock(item){
 activeStock=item;
 $('stock-suggestions').hidden=true;
 const detail=$('stock-detail');
 detail.style.display='block';
 detail.classList.remove('modal-stock');
 // Keep the detail panel in the markets page, immediately below the company search.
 const marketsRoot=$('markets');
 if(detail.parentElement!==marketsRoot)marketsRoot.insertBefore(detail, marketsRoot.querySelector('.market-panels'));
 $('stock-title').textContent=item.name;
 $('stock-symbol').textContent=item.symbol;
 $('stock-meta').textContent=[item.exchange,item.country].filter(Boolean).join(' · ')||'Szczegóły spółki';
 $('stock-chart-note').textContent='Pobieranie historii…';
 activeStockPoints=[];
 drawStockChart([]);
 try{
  const r=await fetch('/api/stocks/history?symbol='+encodeURIComponent(item.symbol));
  const d=await r.json();if(!r.ok)throw Error(d.error||'Brak historii');
  activeStockPoints=d.history||[];
  requestAnimationFrame(()=>drawStockChart(activeStockPoints));
  if(activeStockPoints.length){const last=activeStockPoints[activeStockPoints.length-1];$('stock-meta').textContent+=' · Cena zamknięcia '+last.close+' '+(last.currency||'')+' ('+last.date+')';}
  $('stock-chart-note').textContent=(d.note||'')+' Ostatni dostępny dzień: '+(d.last_updated||'brak danych')+'.';
 }catch(e){activeStockPoints=[];$('stock-chart-note').textContent=e.message;drawStockChart([]);}
}
let stockChartGeometry=null;
function drawStockChart(points){
 const canvas=$('stock-chart'),tooltip=$('stock-tooltip');if(!canvas)return;
 const rect=canvas.getBoundingClientRect(),ratio=Math.max(1,window.devicePixelRatio||1);
 const w=Math.max(300,rect.width||canvas.parentElement?.clientWidth||700),h=Math.max(200,rect.height||320);
 canvas.width=Math.round(w*ratio);canvas.height=Math.round(h*ratio);
 const ctx=canvas.getContext('2d');ctx.setTransform(ratio,0,0,ratio,0,0);ctx.clearRect(0,0,w,h);
 const locale=currentLanguage==='zh'?'zh-CN':currentLanguage;
 ctx.font='10px Manrope, sans-serif';ctx.fillStyle='#91a2ac';
 const valid=(points||[]).filter(p=>p&&Number.isFinite(Number(p.close))&&p.date).map(p=>({...p,close:Number(p.close)})).sort((a,b)=>String(a.date).localeCompare(String(b.date)));
 if(!valid.length){ctx.textAlign='left';ctx.fillText(tr('Brak historii do narysowania'),12,25);stockChartGeometry=null;tooltip.hidden=true;return;}
 const values=valid.map(p=>p.close),rawMin=Math.min(...values),rawMax=Math.max(...values),rawRange=rawMax-rawMin;
 const pad=rawRange?rawRange*.08:Math.max(Math.abs(rawMax)*.015,.01),min=rawMin-pad,max=rawMax+pad,range=max-min;
 const plot={left:76,right:w-18,top:24,bottom:h-48};
 const xAt=i=>plot.left+(plot.right-plot.left)*(i/Math.max(1,valid.length-1));
 const yAt=v=>plot.bottom-(v-min)/range*(plot.bottom-plot.top);
 ctx.strokeStyle='#263640';ctx.lineWidth=1;
 for(let i=0;i<5;i++){
  const y=plot.top+(plot.bottom-plot.top)*i/4,value=max-(max-min)*i/4;
  ctx.beginPath();ctx.moveTo(plot.left,y);ctx.lineTo(plot.right,y);ctx.stroke();
  ctx.fillStyle='#91a2ac';ctx.textAlign='right';ctx.fillText(value.toLocaleString(locale,{maximumFractionDigits:2}),plot.left-9,y+3);
 }
 const dateIndexes=[0,Math.floor((valid.length-1)/2),valid.length-1].filter((v,i,a)=>a.indexOf(v)===i);
 ctx.textAlign='center';ctx.fillStyle='#91a2ac';
 dateIndexes.forEach(i=>{const d=String(valid[i].date);const label=d.length>=10?d.slice(8,10)+'.'+d.slice(5,7)+'.'+d.slice(2,4):d;ctx.fillText(label,xAt(i),h-16);});
 // Delikatne wypełnienie pod linią ułatwia odczyt trendu.
 const gradient=ctx.createLinearGradient(0,plot.top,0,plot.bottom);gradient.addColorStop(0,'rgba(105,224,189,.20)');gradient.addColorStop(1,'rgba(105,224,189,0)');
 ctx.beginPath();valid.forEach((point,i)=>{const x=xAt(i),y=yAt(point.close);i?ctx.lineTo(x,y):ctx.moveTo(x,y);});ctx.lineTo(xAt(valid.length-1),plot.bottom);ctx.lineTo(xAt(0),plot.bottom);ctx.closePath();ctx.fillStyle=gradient;ctx.fill();
 ctx.beginPath();valid.forEach((point,i)=>{const x=xAt(i),y=yAt(point.close);i?ctx.lineTo(x,y):ctx.moveTo(x,y);});
 ctx.strokeStyle='#69e0bd';ctx.lineWidth=2;ctx.lineJoin='round';ctx.lineCap='round';ctx.stroke();
 const last=valid[valid.length-1];ctx.beginPath();ctx.arc(xAt(valid.length-1),yAt(last.close),3.5,0,Math.PI*2);ctx.fillStyle='#eaf1f5';ctx.fill();
 stockChartGeometry={points:valid,plot,xAt,yAt,w,h,min,max};tooltip.hidden=true;
}
const stockCanvas=$('stock-chart');
stockCanvas.addEventListener('mousemove',event=>{
 if(!stockChartGeometry)return;
 const g=stockChartGeometry,rect=stockCanvas.getBoundingClientRect(),x=event.clientX-rect.left;
 if(x<g.plot.left||x>g.plot.right){$('stock-tooltip').hidden=true;return;}
 drawStockChart(g.points);
 const fraction=(x-g.plot.left)/(g.plot.right-g.plot.left);
 const index=Math.max(0,Math.min(g.points.length-1,Math.round(fraction*(g.points.length-1))));
 const point=g.points[index],px=g.xAt(index),py=g.yAt(point.close),tip=$('stock-tooltip');
 const locale=currentLanguage==='zh'?'zh-CN':currentLanguage;
 const price=point.close.toLocaleString(locale,{minimumFractionDigits:2,maximumFractionDigits:4});
 tip.textContent=point.date+' · '+price+(point.currency?' '+point.currency:'');tip.hidden=false;
 const left=Math.max(4,Math.min(rect.width-195,px+12));const top=Math.max(4,Math.min(rect.height-48,py-42));
 tip.style.left=left+'px';tip.style.top=top+'px';
 const ctx=stockCanvas.getContext('2d'),ratio=Math.max(1,window.devicePixelRatio||1);ctx.save();ctx.setTransform(ratio,0,0,ratio,0,0);
 ctx.strokeStyle='rgba(213,229,233,.55)';ctx.lineWidth=1;ctx.setLineDash([4,4]);ctx.beginPath();ctx.moveTo(px,g.plot.top);ctx.lineTo(px,g.plot.bottom);ctx.moveTo(g.plot.left,py);ctx.lineTo(g.plot.right,py);ctx.stroke();ctx.setLineDash([]);ctx.beginPath();ctx.arc(px,py,4,0,Math.PI*2);ctx.fillStyle='#eaf1f5';ctx.fill();ctx.restore();
});
stockCanvas.addEventListener('mouseleave',()=>{$('stock-tooltip').hidden=true;});
window.addEventListener('resize',()=>{if(activeStockPoints.length)drawStockChart(activeStockPoints);});
if('ResizeObserver' in window){const stockChartObserver=new ResizeObserver(()=>{if(activeStockPoints.length&&$('stock-detail').style.display!=='none')drawStockChart(activeStockPoints);});stockChartObserver.observe($('stock-chart').parentElement);}


// AI Studio: symulacje zapisane w SQLite i historia z możliwością ponownego otwarcia.
let activeSimulation=null;
function drawSimulationChart(result){const canvas=$('simulation-chart');canvas.hidden=false;const ctx=canvas.getContext('2d'),w=canvas.clientWidth||700,h=220,ratio=devicePixelRatio||1;canvas.width=w*ratio;canvas.height=h*ratio;ctx.setTransform(ratio,0,0,ratio,0,0);ctx.clearRect(0,0,w,h);const vals=result.values||[],all=[...vals,...(result.secondary||[])];if(!vals.length)return;const min=Math.min(...all),max=Math.max(...all),span=max-min||1,left=52,right=w-16,top=18,bottom=h-32;ctx.strokeStyle='#263640';ctx.fillStyle='#91a2ac';ctx.font='10px Arial';for(let i=0;i<5;i++){const y=top+(bottom-top)*i/4;ctx.beginPath();ctx.moveTo(left,y);ctx.lineTo(right,y);ctx.stroke();ctx.fillText((max-(max-min)*i/4).toLocaleString('pl-PL',{maximumFractionDigits:0}),2,y+3);}function line(data,dash){ctx.beginPath();data.forEach((v,i)=>{const x=left+(right-left)*i/Math.max(1,data.length-1),y=bottom-(v-min)/span*(bottom-top);if(i===0)ctx.moveTo(x,y);else ctx.lineTo(x,y);});ctx.strokeStyle=dash?'#d4a7ff':'#69e0bd';ctx.lineWidth=2;ctx.stroke();}line(vals,false);if(result.secondary)line(result.secondary,true);ctx.fillStyle='#91a2ac';ctx.fillText('Rok 0',left,bottom+18);ctx.fillText('Rok '+(vals.length-1),right-42,bottom+18);}
function saveSimulationLocal(item){try{if(!activeUsername)return;const key='meai-simulations:'+activeUsername,items=JSON.parse(localStorage.getItem(key)||'[]');if(!items.some(x=>x.local_id===item.local_id))items.unshift(item);localStorage.setItem(key,JSON.stringify(items.slice(0,100)));}catch(e){}}
async function loadSimulationHistory(){const root=$('simulation-history');try{let remote=[];const r=await fetch('/api/simulations');const d=await r.json();if(r.ok)remote=d.items||[];let local=[];try{local=JSON.parse(localStorage.getItem('meai-simulations:'+activeUsername)||'[]');}catch(e){}const all=[...remote,...local.filter(x=>!remote.some(y=>y.id===x.id))].sort((a,b)=>b.created_at-a.created_at).slice(0,100);root.innerHTML='';if(!all.length){root.textContent='Brak zapisanych symulacji.';return;}all.forEach(item=>{const row=document.createElement('div');row.className='sim-row';const info=document.createElement('div');const title=document.createElement('b');title.textContent=item.title;const meta=document.createElement('div');meta.className='muted';meta.textContent=item.type+' · '+new Date(item.created_at*1000).toLocaleString(currentLanguage)+(item.local_id?' · kopia w tej przeglądarce':'');info.append(title,meta);const open=document.createElement('button');open.textContent='OTWÓRZ';open.onclick=()=>showSimulation(item);row.append(info,open);root.append(row);});}catch(e){root.textContent=e.message;}}
function showSimulation(item){activeSimulation=item;$('simulation-output').hidden=false;$('simulation-output').textContent=item.result.summary+'\n\nZapisano: '+new Date(item.created_at*1000).toLocaleString(currentLanguage);if(item.type==='aero'){showPage('studio');$('aero-speed').value=item.parameters.speed;$('aero-wing').value=item.parameters.wing;updateAero();$('simulation-chart').hidden=true;}else{$('simulation-chart').hidden=false;$('simulation-output').textContent+='\n\nZałożenia: wartość początkowa '+item.parameters.start+', zmiana roczna '+item.parameters.rate+'%, okres '+item.parameters.years+' lat.';drawSimulationChart(item.result);}}
$('run-simulation').addEventListener('click',async()=>{const type=$('sim-type').value,start=Number($('sim-start').value),rate=Number($('sim-rate').value),years=Number($('sim-years').value),title=$('sim-title').value.trim()||$('sim-type').selectedOptions[0].text+' · '+new Date().toLocaleDateString();$('run-simulation').disabled=true;$('simulation-output').hidden=false;$('simulation-output').textContent='Obliczanie i zapisywanie symulacji…';try{const r=await fetch('/api/simulations',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({type,start,rate,years,title})});const d=await r.json();if(!r.ok)throw Error(d.error||'Nie udało się zapisać symulacji.');showSimulation(d);saveSimulationLocal({...d,local_id:'sim-'+d.id+'-'+d.created_at});loadSimulationHistory();}catch(e){if(activeUsername&&start>0&&Number.isFinite(start)&&Number.isFinite(rate)&&years>=1){const values=Array.from({length:years+1},(_,i)=>Number((start*Math.pow(1+rate/100,i)).toFixed(2)));const result={labels:values.map((_,i)=>'Rok '+i),values,summary:'Kopia lokalna — '+(rate>=0?'wzrost':'spadek')+' '+Math.abs(rate).toFixed(2)+'% rocznie. Wartość końcowa: '+values.at(-1).toLocaleString('pl-PL')+'. To scenariusz matematyczny, nie prognoza.'};if(type==='inflation'){result.secondary=values.map((_,i)=>Number((start/Math.pow(1+rate/100,i)).toFixed(2)));result.summary='Kopia lokalna — indeks cen: '+values.at(-1).toLocaleString('pl-PL')+'; siła nabywcza: '+result.secondary.at(-1).toLocaleString('pl-PL')+'.'}const item={id:null,local_id:'local-'+Date.now(),type,title,parameters:{start,rate,years},result,created_at:Math.floor(Date.now()/1000)};saveSimulationLocal(item);showSimulation(item);loadSimulationHistory();$('simulation-output').textContent+='\n\nSerwer chwilowo nie zapisał wyniku; zachowano kopię w tej przeglądarce.';}else{$('simulation-output').textContent=e.message;}}finally{$('run-simulation').disabled=false;}});

// Uproszczona, regulowana symulacja aerodynamiczna bolidu F1.
function updateAero(){
 const speed=Number($('aero-speed').value),wing=Number($('aero-wing').value),v=speed/3.6,rho=1.225;
 const q=.5*rho*v*v,drag=q*(1.15+wing*.018),down=q*(3.0+wing*.105);
 $('aero-speed-value').textContent=speed+' km/h';$('aero-wing-value').textContent=wing+'°';
 $('aero-drag').textContent=(drag/1000).toFixed(2)+' kN';$('aero-downforce').textContent=(down/1000).toFixed(2)+' kN';$('aero-pressure').textContent=Math.round(q)+' Pa';
 const scale=.65+speed/360,streams=$('aero-streams');streams.style.transformOrigin='center';streams.style.transform='translateX('+Math.round((scale-1)*35)+'px) scaleY('+(0.85+speed/1000)+')';
 $('aero-wing-shape').setAttribute('transform','rotate('+(-wing*.55)+' 630 120)');
 $('aero-status').textContent='Model uproszczony: siły rosną w przybliżeniu proporcjonalnie do kwadratu prędkości. Zmieniaj suwaki, aby porównać warianty.';
 return {speed,wing,drag_n:Math.round(drag),downforce_n:Math.round(down),dynamic_pressure_pa:Math.round(q)};
}
$('aero-speed').addEventListener('input',updateAero);$('aero-wing').addEventListener('input',updateAero);updateAero();
$('aero-save').addEventListener('click',()=>{const parameters=updateAero(),item={id:null,local_id:'aero-'+Date.now(),type:'aero',title:'Aerodynamika F1 · '+parameters.speed+' km/h',parameters,result:{summary:'Uproszczona symulacja aerodynamiki Formuły 1. Prędkość: '+parameters.speed+' km/h; kąt skrzydła: '+parameters.wing+'°. Opór: '+(parameters.drag_n/1000).toFixed(2)+' kN; docisk: '+(parameters.downforce_n/1000).toFixed(2)+' kN; ciśnienie dynamiczne: '+parameters.dynamic_pressure_pa+' Pa. Model poglądowy, nie CFD.',aero:true},created_at:Math.floor(Date.now()/1000)};saveSimulationLocal(item);loadSimulationHistory();$('aero-status').textContent='Zapisano w historii symulacji. Możesz otworzyć zapis z listy poniżej.';});
$('sim-history-refresh').addEventListener('click',loadSimulationHistory);
function saveGeneratedImage(item){try{const key='meai-images:'+activeUsername,items=JSON.parse(localStorage.getItem(key)||'[]');items.unshift(item);localStorage.setItem(key,JSON.stringify(items.slice(0,50)));}catch(e){$('image-generation-status').textContent='Obraz powstał, ale przeglądarka nie mogła zapisać go w historii (brak miejsca).';}}
function loadImageHistory(){const root=$('image-history');if(!root)return;root.innerHTML='<h3>Historia wygenerowanych obrazów</h3>';let items=[];try{items=JSON.parse(localStorage.getItem('meai-images:'+activeUsername)||'[]');}catch(e){}if(!items.length){const empty=document.createElement('p');empty.className='muted';empty.textContent='Nie ma jeszcze zapisanych obrazów.';root.append(empty);return;}items.forEach(item=>{const row=document.createElement('div');row.className='sim-row';const info=document.createElement('div');const title=document.createElement('b');title.textContent=item.prompt;const meta=document.createElement('div');meta.className='muted';meta.textContent=new Date(item.created_at).toLocaleString(currentLanguage);const image=document.createElement('img');image.src=item.url;image.alt=item.prompt;image.className='generated-image';image.style.maxWidth='180px';image.style.maxHeight='130px';info.append(title,meta,image);const open=document.createElement('button');open.textContent='OTWÓRZ';open.onclick=()=>{showPage('studio');$('generated-image').src=item.url;$('generated-image').hidden=false;$('image-prompt').value=item.prompt;};row.append(info,open);root.append(row);});}
$('generate-site-image').addEventListener('click',()=>{const prompt=$('image-prompt').value.trim();if(prompt.length<5){alert('Opisz dokładniej obraz.');return;}if(/\b(gun|firearm|rifle|pistol|weapon|ammunition|ammo|explosion|bomb|attack|combat|gore|blood|nude|nudity|porn|sexual|self.?harm|suicide|drug|cocaine|meth|broń|karabin|pistolet|amunicj|eksploz|bomba|atak|walka|krew|nagość|pornograf|samookalecz|samobój|narkotyk)\w*/i.test(prompt)){alert('Ten generator nie obsługuje próśb o obrazy związane z bronią, przemocą, treściami seksualnymi, samookaleczaniem ani narkotykami.');return;}const status=$('image-generation-status'),img=$('generated-image');$('generate-site-image').disabled=true;status.textContent='Przygotowuję obraz…';img.hidden=true;const full=prompt+', '+$('image-style').value+', high detail';const url='https://image.pollinations.ai/prompt/'+encodeURIComponent(full)+'?width=1024&height=1024&model=flux&nologo=true';img.onload=()=>{img.hidden=false;status.textContent='Obraz wygenerowany. Zapisano go w historii tej przeglądarki.';saveGeneratedImage({prompt,url,created_at:Date.now()});$('generate-site-image').disabled=false;};img.onerror=()=>{status.textContent='Usługa generowania obrazu jest niedostępna lub ograniczyła żądania. Spróbuj później.';$('generate-site-image').disabled=false;};img.src=url;});

// Wyszukiwanie internetowe i historia konta.
$('history-refresh').addEventListener('click',loadHistory);
async function loadHistory(){try{const r=await fetch('/api/history');const d=await r.json();if(!r.ok)throw Error(d.error||'Zaloguj się');const root=$('history-list');root.innerHTML='';if(!d.items?.length){root.textContent='Brak wcześniejszych wyszukiwań.';return;}d.items.forEach(item=>{const row=document.createElement('div');row.className='history-row';const q=document.createElement('span');q.textContent=item.query;const meta=document.createElement('small');meta.textContent=item.category+' · '+new Date(item.created_at*1000).toLocaleString('pl-PL');row.append(q,meta);root.appendChild(row);});}catch(e){$('history-list').textContent=e.message;}}
</script></body></html>'''


def json_response(handler, payload, status=200):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    if getattr(handler, "response_cookie", None):
        handler.send_header("Set-Cookie", handler.response_cookie)
    handler.end_headers()
    handler.wfile.write(body)


# --- Kalkulator i wykrywanie potrzeby wyszukiwania ---
def calculate_expression(text):
    raw = text.strip().replace("×", "*").replace("÷", "/").replace(",", ".")
    raw = re.sub(r"\b(plus|dodać|dodaj)\b", "+", raw, flags=re.I)
    raw = re.sub(r"\b(minus|odjąć|odejmij)\b", "-", raw, flags=re.I)
    raw = re.sub(r"\b(razy|pomnożyć|pomnóż|times|multiplied by)\b", "*", raw, flags=re.I)
    raw = re.sub(r"\b(podzielić przez|podziel przez|divided by|divide by)\b", "/", raw, flags=re.I)
    raw = re.sub(r"^(ile to|oblicz|policz|calculate|compute|what is|how much is)\s*", "", raw, flags=re.I).strip().rstrip("?=")
    if not raw or len(raw) > 100 or not re.fullmatch(r"[0-9+*/().%\s\-^]+", raw):
        return None
    if not re.search(r"[+*/^%]|\d\s*-\s*\d", raw):
        return None
    expr = raw.replace("^", "**")
    if "**" in expr and re.search(r"\*{3,}", expr): return None
    try:
        import ast, operator
        ops={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv,ast.Pow:operator.pow,ast.USub:operator.neg,ast.UAdd:operator.pos,ast.Mod:operator.mod}
        def ev(node):
            if isinstance(node,ast.Expression): return ev(node.body)
            if isinstance(node,ast.Constant) and type(node.value) in (int,float): return node.value
            if isinstance(node,ast.BinOp) and type(node.op) in ops:
                a,b=ev(node.left),ev(node.right)
                if isinstance(node.op,ast.Pow) and abs(b)>8: raise ValueError()
                return ops[type(node.op)](a,b)
            if isinstance(node,ast.UnaryOp) and type(node.op) in ops:return ops[type(node.op)](ev(node.operand))
            raise ValueError()
        result=ev(ast.parse(expr,mode="eval"))
        if not isinstance(result,(int,float)) or abs(result)>1e100: raise ValueError()
        return f"Wynik: {result:,.10g}".replace(",", " ")
    except Exception:
        return "Nie można obliczyć tego działania. Sprawdź zapis i unikaj dzielenia przez zero."

def should_search_web(q):
    t=q.casefold()
    markers=("dzisiaj","obecnie","aktualnie","najnowsz","teraz","w tym tygodniu","2026","latest","today","current","currently","recent","this week","neueste","heute","actualmente","hoy","最新","aujourd'hui")
    return any(x in t for x in markers) or len(t.split())>=5

CURRENCIES = {"USD":"Dolar amerykański","EUR":"Euro","PLN":"Złoty polski","GBP":"Funt brytyjski","CHF":"Frank szwajcarski","JPY":"Jen japoński","CNY":"Juan chiński","CAD":"Dolar kanadyjski","AUD":"Dolar australijski","SEK":"Korona szwedzka","NOK":"Korona norweska","DKK":"Korona duńska","CZK":"Korona czeska","HUF":"Forint węgierski","INR":"Rupia indyjska","KRW":"Won południowokoreański","TRY":"Lira turecka","BRL":"Real brazylijski","MXN":"Peso meksykańskie","NZD":"Dolar nowozelandzki","SGD":"Dolar singapurski","HKD":"Dolar hongkoński","ZAR":"Rand południowoafrykański","RON":"Lej rumuński","BGN":"Lew bułgarski","ISK":"Korona islandzka"}
FX_CACHE={}
CURRENCY_CATALOG_CACHE=None
CURRENCY_CATALOG_AT=0
def currency_catalog():
    global CURRENCY_CATALOG_CACHE,CURRENCY_CATALOG_AT
    if CURRENCY_CATALOG_CACHE is not None and time.time()-CURRENCY_CATALOG_AT<86400:return CURRENCY_CATALOG_CACHE
    try:
        rows=fetch_json("https://api.frankfurter.dev/v2/currencies",timeout=12)
        remote={}
        for item in rows:
            code=str(item.get("iso_code") or item.get("code") or "").upper()
            name=str(item.get("name") or item.get("currency") or code)
            if code and len(code)==3:remote[code]=name
        if remote:CURRENCIES.update(remote)
    except Exception:pass
    CURRENCY_CATALOG_CACHE=[{"code":k,"name":v} for k,v in sorted(CURRENCIES.items())]
    CURRENCY_CATALOG_AT=time.time();return CURRENCY_CATALOG_CACHE

def fx_history(base, quote, days=30):
    import datetime
    base,quote=base.upper(),quote.upper()
    if base not in CURRENCIES or quote not in CURRENCIES: raise ValueError("Nieobsługiwany kod waluty.")
    if base==quote: return {"base":base,"quote":quote,"history":[],"rate":1,"last_updated":datetime.date.today().isoformat(),"source":"Frankfurter / ECB"}
    key=(base,quote,days)
    if key in FX_CACHE and time.time()-FX_CACHE[key][0]<900:return FX_CACHE[key][1]
    end=datetime.date.today();start=end-datetime.timedelta(days=days*2)
    url="https://api.frankfurter.dev/v2/rates?"+urlencode({"from":start.isoformat(),"to":end.isoformat(),"base":base,"quotes":quote})
    data=fetch_json(url,timeout=15); hist=[{"date":row.get("date"),"close":float(row.get("rate")),"currency":quote} for row in data if row.get("quote")==quote and row.get("rate") is not None]
    if not hist: raise RuntimeError("Dostawca nie zwrócił kursu dla tej pary.")
    out={"base":base,"quote":quote,"history":hist[-90:],"rate":hist[-1]["close"],"last_updated":hist[-1]["date"],"source":"Frankfurter API / European Central Bank"}
    FX_CACHE[key]=(time.time(),out);return out


MARKET_MOVERS_CACHE = {}
def stock_movers():
    """Ranking z rzeczywistych dziennych zmian rynkowych, niezależny od historii wyszukiwania."""
    import datetime
    cached = MARKET_MOVERS_CACHE.get("stocks")
    if cached and time.time() - cached[0] < 180:
        return cached[1]

    errors = []
    def screen(screen_id):
        last_error = None
        for host in ("query1.finance.yahoo.com", "query2.finance.yahoo.com"):
            try:
                url = f"https://{host}/v1/finance/screener/predefined/saved?" + urlencode({"count": 100, "scrIds": screen_id})
                request = Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36", "Accept": "application/json"})
                payload = fetch_json_request(request, timeout=14)
                result = (payload.get("finance") or {}).get("result") or []
                quotes = (result[0].get("quotes") or []) if result else []
                rows = []
                for q in quotes:
                    symbol = str(q.get("symbol") or "").strip().upper()
                    change = q.get("regularMarketChangePercent")
                    price = q.get("regularMarketPrice")
                    if not symbol or change is None or price is None:
                        continue
                    try:
                        change = float(change)
                        price = float(price)
                    except (TypeError, ValueError):
                        continue
                    if not (-100 < change < 1000) or price <= 0:
                        continue
                    stamp = q.get("regularMarketTime")
                    rows.append({
                        "symbol": symbol,
                        "name": q.get("shortName") or q.get("longName") or symbol,
                        "change_pct": round(change, 2),
                        "price": price,
                        "currency": q.get("currency") or "",
                        "exchange": q.get("fullExchangeName") or q.get("exchange") or "",
                        "market_time": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(stamp)) if isinstance(stamp, (int, float)) and stamp > 0 else None,
                        "market_state": q.get("marketState") or "",
                    })
                # Usuwamy ewentualne duplikaty i sortujemy po faktycznej dziennej zmianie procentowej.
                deduped = {row["symbol"]: row for row in rows}
                return list(deduped.values())
            except Exception as exc:
                last_error = exc
        if last_error:
            raise last_error
        return []

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            fg = pool.submit(screen, "day_gainers")
            fl = pool.submit(screen, "day_losers")
            try:
                gainers = fg.result(timeout=32)
            except Exception as exc:
                gainers = []
                errors.append("day_gainers: " + str(exc)[:120])
            try:
                losers = fl.result(timeout=32)
            except Exception as exc:
                losers = []
                errors.append("day_losers: " + str(exc)[:120])
        gainers = sorted((x for x in gainers if x["change_pct"] > 0), key=lambda x: x["change_pct"], reverse=True)[:20]
        losers = sorted((x for x in losers if x["change_pct"] < 0), key=lambda x: x["change_pct"])[:20]
        if not gainers and not losers:
            raise RuntimeError("Dostawca nie zwrócił aktualnego rankingu dziennych zmian.")
        observed = sorted({x.get("market_time") for x in gainers + losers if x.get("market_time")})
        result = {
            "gainers": gainers,
            "losers": losers,
            "period": "rzeczywista zmiana dzienna — ranking rynku USA",
            "source": "Yahoo Finance — publiczny ranking day_gainers / day_losers",
            "market_time": observed[-1] if observed else None,
            "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
            "note": "Ranking jest liczony z faktycznej dziennej zmiany kursu względem poprzedniego zamknięcia, a nie z historii wyszukiwania. Obejmuje rynek USA; dane mogą być opóźnione i zależą od dostępności publicznego źródła.",
        }
        MARKET_MOVERS_CACHE["stocks"] = (time.time(), result)
        return result
    except Exception as exc:
        # Nie pokazujemy starego koszyka ani zmian policzonych z ostatnich wyszukiwań.
        raise RuntimeError("Nie udało się pobrać rzeczywistego rankingu zmian rynkowych. Spróbuj ponownie później. Szczegóły: " + str(exc)[:180])


def currency_movers():
    cached=MARKET_MOVERS_CACHE.get("currencies")
    if cached and time.time()-cached[0]<900:return cached[1]
    import datetime
    end=datetime.date.today();start=end-datetime.timedelta(days=9)
    currency_catalog()
    quotes=",".join(code for code in CURRENCIES if code!="EUR")
    url="https://api.frankfurter.dev/v2/rates?"+urlencode({"from":start.isoformat(),"to":end.isoformat(),"base":"EUR","quotes":quotes})
    data=fetch_json(url,timeout=15); by_code={}
    for row in data:
        code=row.get("quote");date=row.get("date");rate=row.get("rate")
        if code and date and rate is not None:by_code.setdefault(code,[]).append((date,float(rate)))
    changes=[]
    for code,series in by_code.items():
        series.sort()
        if len(series)<2:continue
        # Quote currency per EUR: decrease means quote currency strengthened against EUR.
        pct=(series[-1][1]/series[0][1]-1)*100
        changes.append({"code":code,"name":CURRENCIES.get(code,code),"change_pct":round(pct,3)})
    changes.sort(key=lambda x:x["change_pct"])
    dates=sorted({row.get("date") for row in data if row.get("date")})
    gainers=changes[:5]
    losers=changes[-5:][::-1] if len(changes)>5 else []
    result={"gainers":gainers,"losers":losers,"period":f"{dates[0]} – {dates[-1]}" if dates else "ostatnie dostępne obserwacje","source":"Frankfurter API / banki centralne"}
    MARKET_MOVERS_CACHE["currencies"]=(time.time(),result);return result




class MilitaryAIHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)
        if parsed.path == "/":
            body = PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if parsed.path == "/api/profile/avatar":
            user=require_user(self)
            if not user:return
            json_response(self,{"error":"Użyj metody POST."},405);return
        if parsed.path == "/api/me":
            user = current_user(self)
            
            avatar=None
            if user:
                with db_connect() as conn:
                    row=conn.execute("SELECT avatar_data FROM users WHERE username=?",(user,)).fetchone();avatar=row["avatar_data"] if row else None
            json_response(self, {"user": user,"avatar":avatar})
            return
        if parsed.path == "/api/history":
            user = require_user(self)
            if not user:
                return
            with db_connect() as conn:
                rows = conn.execute("SELECT category, query, created_at FROM search_history WHERE username=? ORDER BY id DESC LIMIT 50", (user,)).fetchall()
            json_response(self, {"items": [dict(row) for row in rows]})
            return
        if parsed.path == "/api/simulations":
            user=require_user(self)
            if not user:return
            with db_connect() as conn:
                rows=conn.execute("SELECT id,sim_type,title,parameters_json,result_json,created_at FROM simulations WHERE username=? ORDER BY id DESC LIMIT 100",(user,)).fetchall()
            json_response(self,{"items":[{"id":r["id"],"type":r["sim_type"],"title":r["title"],"parameters":json.loads(r["parameters_json"]),"result":json.loads(r["result_json"]),"created_at":r["created_at"]} for r in rows]});return
        if parsed.path == "/api/countries":
            countries = get_countries()
            if not countries:
                json_response(self, {"error": "World Bank API jest chwilowo niedostępne"}, 503)
            else:
                json_response(self, countries)
            return
        if parsed.path.startswith("/api/country/"):
            code = parsed.path.rsplit("/", 1)[-1].upper()
            if params.get("refresh", ["0"])[0] == "1":
                COUNTRY_DATA_CACHE.pop(code, None)
                for indicator in INDICATORS.values():
                    INDICATOR_VALUE_CACHE.pop((code, indicator), None)
                    INDICATOR_FETCH_ERRORS.pop((code, indicator), None)
            data = country_data(code)
            if data is None:
                json_response(self, {"error": "Nieznane państwo"}, 404)
            else:
                json_response(self, data)
            return
        if parsed.path == "/api/currencies":
            json_response(self, currency_catalog()); return
        if parsed.path == "/api/currency/history":
            try: json_response(self,fx_history(params.get("base",["EUR"])[0],params.get("quote",["PLN"])[0]))
            except Exception as exc: json_response(self,{"error":str(exc)},503)
            return
        if parsed.path == "/api/markets/stock-movers":
            try: json_response(self,stock_movers())
            except Exception as exc: json_response(self,{"error":str(exc)},503)
            return
        if parsed.path == "/api/markets/movers":
            try: json_response(self,currency_movers())
            except Exception as exc: json_response(self,{"error":str(exc)},503)
            return
        if parsed.path == "/api/stocks/search":
            user = current_user(self)
            query = params.get("q", [""])[0].strip()
            if len(query) < 2:
                json_response(self, {"results": []})
                return
            try:
                results = stock_search(query)
                if user: save_history(user, "Giełda", query)
                json_response(self, {"results": results})
            except Exception as exc:
                json_response(self, {"error": str(exc)}, 503)
            return
        if parsed.path == "/api/stocks/history":
            symbol = params.get("symbol", [""])[0].strip()
            if not re.fullmatch(r"[A-Za-z0-9.\-_^]{1,30}", symbol):
                json_response(self, {"error": "Nieprawidłowy symbol spółki."}, 400)
                return
            try:
                json_response(self, stock_history(symbol))
            except Exception as exc:
                json_response(self, {"error": str(exc)}, 503)
            return
        if parsed.path == "/api/web/search":
            user = require_user(self)
            if not user:
                return
            query = params.get("q", [""])[0].strip()
            if len(query) < 2:
                json_response(self, {"error": "Wpisz dłuższe zapytanie."}, 400)
                return
            if is_restricted_search(query):
                json_response(self, {"error": "M&E-AI nie wyszukuje instrukcji, zakupu ani używania broni lub treści ułatwiających przemoc. Możesz pytać o ogólną historię, bezpieczeństwo i publiczne dane państw."}, 403)
                return
            try:
                result = brave_context(query)
                save_history(user, "Internet", query)
                json_response(self, result)
            except Exception as exc:
                json_response(self, {"error": str(exc)}, 503)
            return
        json_response(self, {"error": "Nie znaleziono strony"}, 404)

    def _read_json(self, max_bytes=100_000):
        length = int(self.headers.get("Content-Length", "0"))
        if length < 0 or length > max_bytes:
            raise ValueError("Nieprawidłowy rozmiar danych.")
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_POST(self):
        path = urlparse(self.path).path
        if path in ("/api/register", "/api/login"):
            try:
                body = self._read_json()
            except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
                json_response(self, {"error": "Nieprawidłowe dane."}, 400)
                return
            username = str(body.get("username", "")).strip()
            password = str(body.get("password", ""))
            confirm = str(body.get("confirm", ""))
            if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", username):
                json_response(self, {"error": "Nazwa musi mieć 3–32 znaki: litery, cyfry, kropka, myślnik lub podkreślenie."}, 400)
                return
            if len(password) < 10 or len(password) > 128:
                json_response(self, {"error": "Hasło musi mieć od 10 do 128 znaków."}, 400)
                return
            try:
                with db_connect() as conn:
                    if path == "/api/register":
                        if password != confirm:
                            json_response(self, {"error": "Hasła nie są identyczne."}, 400)
                            return
                        salt = secrets.token_hex(16)
                        digest = password_digest(password, salt)
                        conn.execute("INSERT INTO users(username, salt, password_hash, created_at) VALUES(?,?,?,?)", (username, salt, digest, int(time.time())))
                    else:
                        row = conn.execute("SELECT username, salt, password_hash FROM users WHERE username=? COLLATE NOCASE", (username,)).fetchone()
                        if not row or not hmac.compare_digest(password_digest(password, row["salt"]), row["password_hash"]):
                            json_response(self, {"error": "Nieprawidłowa nazwa użytkownika lub hasło."}, 401)
                            return
                        username = row["username"]
                create_session(self, username)
                json_response(self, {"user": username})
            except sqlite3.IntegrityError:
                json_response(self, {"error": "Ta nazwa użytkownika jest już zajęta."}, 409)
            except sqlite3.Error:
                json_response(self, {"error": "Błąd bazy danych. Sprawdź konfigurację pamięci trwałej."}, 500)
            return
        if path == "/api/simulations":
            user=require_user(self)
            if not user:return
            try:
                body=self._read_json(20000); kind=str(body.get("type","gdp")); title=re.sub(r"\s+"," ",str(body.get("title") or "Symulacja")).strip()[:100]
                start=float(body.get("start",0)); rate=float(body.get("rate",0)); years=int(body.get("years",5))
                if kind not in {"gdp","stock","inflation","defense"}:raise ValueError("Nieznany rodzaj symulacji.")
                if not (0<start<=1e15 and -99.9<=rate<=100 and 1<=years<=50):raise ValueError("Sprawdź wartość początkową, zmianę roczną i liczbę lat.")
                values=[round(start*((1+rate/100)**year),2) for year in range(years+1)]
                labels=[f"Rok {i}" for i in range(years+1)]
                if kind=="inflation":
                    purchasing=[round(start/((1+rate/100)**year),2) for year in range(years+1)]
                    result={"summary":f"Przy założeniu inflacji {rate:.2f}% rocznie indeks cen rośnie z {start:,.2f} do {values[-1]:,.2f}. Siła nabywcza tej samej kwoty spada do około {purchasing[-1]:,.2f} w wartościach początkowego roku.","labels":labels,"values":values,"secondary":purchasing,"secondary_label":"Siła nabywcza"}
                elif kind=="stock":
                    result={"summary":f"Scenariusz matematyczny: przy stałej zmianie {rate:.2f}% rocznie wartość początkowa {start:,.2f} zmieniłaby się do {values[-1]:,.2f} po {years} latach. Nie uwzględnia zmienności, opłat, podatków ani dywidend i nie jest prognozą.","labels":labels,"values":values}
                elif kind=="defense":
                    result={"summary":f"Scenariusz zagregowanego budżetu: przy stałej zmianie {rate:.2f}% rocznie kwota {start:,.2f} osiągnęłaby {values[-1]:,.2f} po {years} latach. To wyłącznie symulacja budżetowa; nie obejmuje taktyki, uzbrojenia ani planowania operacyjnego.","labels":labels,"values":values}
                else:
                    result={"summary":f"Przy stałym tempie wzrostu {rate:.2f}% rocznie wartość {start:,.2f} zmieniłaby się do {values[-1]:,.2f} po {years} latach.","labels":labels,"values":values}
                params={"start":start,"rate":rate,"years":years}; now=int(time.time())
                with db_connect() as conn:cur=conn.execute("INSERT INTO simulations(username,sim_type,title,parameters_json,result_json,created_at) VALUES(?,?,?,?,?,?)",(user,kind,title,json.dumps(params),json.dumps(result,ensure_ascii=False),now));sim_id=cur.lastrowid
                save_history(user,"AI Studio",title)
                json_response(self,{"id":sim_id,"type":kind,"title":title,"parameters":params,"result":result,"created_at":now})
            except Exception as exc:json_response(self,{"error":str(exc)},400)
            return
        if path == "/api/counter/estimate":
            user=require_user(self)
            if not user:return
            try:
                body=self._read_json(2_300_000)
                name=re.sub(r"\s+"," ",str(body.get("name", "")).strip())[:180]
                condition=str(body.get("condition", "dobry"))[:40]
                notes=re.sub(r"\s+"," ",str(body.get("notes", "")).strip())[:1000]
                language=str(body.get("language", "pl")).lower()
                if language not in {"pl","en","de","es","zh","fr","pt","ru","ja","it","ar"}:language="pl"
                photo=str(body.get("photo", ""))
                if len(name)<3:raise ValueError("Wpisz nazwę przedmiotu.")
                if photo:
                    if len(photo)>2_100_000 or not re.fullmatch(r"data:image/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+",photo):raise ValueError("Zdjęcie musi być plikiem PNG, JPG lub WebP do 1,5 MB.")
                    raw=base64.b64decode(photo.split(",",1)[1],validate=True)
                    valid=(raw.startswith(b"\x89PNG\r\n\x1a\n") or raw.startswith(b"\xff\xd8\xff") or (raw.startswith(b"RIFF") and raw[8:12]==b"WEBP"))
                    if not valid:raise ValueError("Nieprawidłowy plik graficzny.")
                restricted=re.search(r"\b(weapon|firearm|gun|ammunition|ammo|alcohol|vodka|beer|wine|cigarette|tobacco|vape|nicotine|drug|cannabis|marijuana|medicine|medication|lek|leki|broń|amunicj|alkohol|papieros|tytoń|narkotyk)\w*",(name+" "+notes).casefold())
                if restricted:raise ValueError("Counter nie wycenia broni, amunicji, alkoholu, tytoniu, narkotyków ani leków.")
                base_query=f'"{name}" {condition} {notes} cena używany'
                queries=[f'"{name}" cena używany site:allegro.pl',f'"{name}" cena używany site:olx.pl',f'"{name}" used price site:ebay.com',f'"{name}" cena opinie ceneo.pl',base_query, f'{name} model cena sprzedaż używany']
                jobs=[]
                for query in queries:
                    jobs.extend([lambda q=query:_ddg_results(q,"html.duckduckgo.com","/html/"),lambda q=query:_ddg_results(q,"lite.duckduckgo.com","/lite/"),lambda q=query:_bing_rss_results(q)])
                collected=[]
                with ThreadPoolExecutor(max_workers=min(8,len(jobs))) as pool:
                    futures=[pool.submit(fn) for fn in jobs]
                    for future in futures:
                        try:
                            for item in future.result(timeout=7):
                                host=urlparse(item.get("url","")).netloc.casefold().removeprefix("www.")
                                if host and not any(x.get("url")==item.get("url") for x in collected):collected.append(item)
                        except Exception:pass
                collected=collected[:18]
                if collected:
                    with ThreadPoolExecutor(max_workers=min(4,len(collected))) as pool:
                        fetched=list(pool.map(_fetch_article,collected[:12]))
                    for i,item in enumerate(fetched):collected[i]=item
                price_values=[]
                price_pattern=re.compile(r"(?<![\w])(?:PLN\s*)?(\d{1,3}(?:[ .\u00a0]\d{3})+(?:[,.]\d{1,2})?|\d{2,6}(?:[,.]\d{1,2})?)\s*(zł|PLN|PLN\b|\u20ac|EUR|€)",re.I)
                for item in collected:
                    text=" ".join([item.get("title", ""),item.get("snippet", ""),item.get("content", "")])
                    for match in price_pattern.finditer(text):
                        raw_price=match.group(1).replace(" ","").replace("\u00a0","")
                        if "." in raw_price and "," in raw_price:raw_price=raw_price.replace(".","").replace(",", ".")
                        elif "," in raw_price:raw_price=raw_price.replace(",", ".")
                        elif "." in raw_price and len(raw_price.rsplit(".",1)[-1])==3:raw_price=raw_price.replace(".","")
                        elif raw_price.count(".")>1:raw_price=raw_price.replace(".","")
                        try:
                            value=float(raw_price)
                            if 5<=value<=2_000_000:price_values.append((value,match.group(2).upper()))
                        except ValueError:pass
                pln=[v for v,c in price_values if c in {"ZŁ","PLN"}]
                eur=[v for v,c in price_values if c in {"€","EUR"}]
                values=pln if len(pln)>=2 else eur
                unit="zł" if values is pln else "€"
                if len(values)>=2:
                    values=sorted(values)
                    median=values[len(values)//2]
                    values=[v for v in values if median*0.25 <= v <= median*4]
                    values=sorted(values)
                    low=values[max(0,int((len(values)-1)*0.2))];high=values[min(len(values)-1,int((len(values)-1)*0.8))]
                    if high<low:low,high=high,low
                    if condition=="nowy":low*=1.05;high*=1.1
                    elif condition=="bardzo dobry":low*=0.95;high*=1.02
                    elif condition=="zadowalający":low*=0.75;high*=0.9
                    elif condition=="uszkodzony":low*=0.25;high*=0.55
                    sources=sorted({urlparse(x.get("url","")).netloc for x in collected if x.get("url")})
                    answer=f"Orientacyjny przedział cen ofertowych: {low:,.0f}–{high:,.0f} {unit}.\n\nPorównano {len(values)} odczytanych wartości z publicznych ofert. Stan przedmiotu: {condition}.\n\nTo przybliżenie cen ofertowych, a nie potwierdzonych cen sprzedaży. Wyniki mogą zawierać nieidealne porównania, dlatego sprawdź dokładny model i stan przedmiotu."
                else:
                    answer="Nie udało się znaleźć wystarczającej liczby wiarygodnych cen porównawczych, aby podać uczciwy przedział. Doprecyzuj markę, model, rocznik, pojemność lub wersję i spróbuj ponownie. Nie będę zgadywać ceny na podstawie samego zdjęcia."
                if not collected:answer+="\n\nBezpłatne wyszukiwarki są chwilowo niedostępne."
                if photo:answer+="\n\nZdjęcie zostało wykorzystane do odczytu widocznych napisów w przeglądarce (OCR). OCR nie rozpoznaje niezawodnie samego rodzaju przedmiotu ani jego stanu."
                answer=translate_for_language(answer,language)
                save_history(user,"Counter",name+" — "+condition)
                json_response(self,{"answer":answer,"comparables":len(values) if 'values' in locals() else 0})
            except Exception as exc:json_response(self,{"error":str(exc)},400)
            return
        if path == "/api/profile/avatar":
            user=require_user(self)
            if not user:return
            try:
                body=self._read_json(); data=str(body.get("data", ""))
                if not re.fullmatch(r"data:image/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+",data) or len(data)>2_100_000:
                    raise ValueError("Dozwolone są obrazy PNG, JPG lub WebP do 1,5 MB.")
                image_bytes=base64.b64decode(data.split(",",1)[1],validate=True)
                valid_image=(image_bytes.startswith(b"\x89PNG\r\n\x1a\n") or image_bytes.startswith(b"\xff\xd8\xff") or (image_bytes.startswith(b"RIFF") and image_bytes[8:12]==b"WEBP"))
                if not valid_image:raise ValueError("Plik nie jest prawidłowym obrazem PNG, JPG lub WebP.")
                with db_connect() as conn: conn.execute("UPDATE users SET avatar_data=? WHERE username=?",(data,user))
                json_response(self,{"ok":True,"avatar":data})
            except Exception as exc: json_response(self,{"error":str(exc)},400)
            return
        if path == "/api/logout":
            cookie = SimpleCookie()
            cookie.load(self.headers.get("Cookie", ""))
            morsel = cookie.get("mai_session")
            if morsel:
                token_hash = hashlib.sha256(morsel.value.encode("utf-8")).hexdigest()
                with db_connect() as conn:
                    conn.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash,))
            secure = "; Secure" if self.headers.get("X-Forwarded-Proto", "").lower() == "https" else ""
            self.response_cookie = "mai_session=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0" + secure
            json_response(self, {"ok": True})
            return
        if path != "/api/chat":
            json_response(self, {"error": "Nie znaleziono endpointu"}, 404)
            return
        user = require_user(self)
        if not user:
            return
        try:
            body = self._read_json()
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
            json_response(self, {"answer": "Nieprawidłowe dane wysłane do czatu."}, 400)
            return

        code = str(body.get("country", "PL")).upper()
        language = str(body.get("language", "pl")).lower()
        if language not in {"pl", "en", "de", "es", "zh", "fr", "pt", "ru", "ja", "it", "ar"}:
            language = "pl"
        country_display = str(body.get("country_name", "")).strip()[:100]
        question_original = str(body.get("message", "")).strip()[:500]
        question = question_original.lower()
        if not question_original:
            json_response(self, {"answer": "Wpisz pytanie."}, 400)
            return
        save_history(user, "Asystent", question_original)

        # Kalkulator: bezpieczne działania arytmetyczne bez eval/exec.
        calc = calculate_expression(question_original)
        if calc is not None:
            json_response(self, {"answer": calc})
            return
        # Wspólny asystent sam korzysta z sieci dla pytań o aktualne fakty.
        if should_search_web(question_original) or body.get("web_search"):
            if is_restricted_search(question_original):
                json_response(self, {"answer": "M&E-AI nie wyszukuje instrukcji, zakupu ani używania broni lub treści ułatwiających przemoc. Mogę pomóc w ogólnej historii, bezpieczeństwie i publicznych danych państw."}, 403)
                return
            try:
                result = brave_context(question_original, language)
                answer = result.get("answer") or "Wyszukiwarka nie zwróciła podsumowania."
                answer += "\n\nDane z internetu mogą być niepełne lub opóźnione. To informacja edukacyjna, nie porada inwestycyjna."
                json_response(self, {"answer": answer})
            except Exception as exc:
                json_response(self, {"answer": str(exc)}, 503)
            return

        data = country_data(code)
        if data is None:
            messages = {"pl":"Wybierz państwo z listy.","en":"Select a country from the list.","de":"Wähle ein Land aus der Liste.","es":"Selecciona un país de la lista.","fr":"Choisissez un pays dans la liste.","zh":"请从列表中选择一个国家。","pt":"Escolha um país da lista.","ru":"Выберите страну из списка.","ja":"リストから国を選択してください。","it":"Seleziona un paese dall'elenco.","ar":"اختر دولة من القائمة."}
            json_response(self, {"answer": messages[language]})
            return

        country_name = country_display or data["name"]
        labels = {
            "pl": {"no":"Brak danych w World Bank","year":"rok","population":"Ludność","gdp":"PKB","growth":"Wzrost PKB","gdp_pc":"PKB na mieszkańca","inflation":"Inflacja CPI","unemployment":"Bezrobocie","exports":"Eksport towarów i usług","imports":"Import towarów i usług","debt":"Dług publiczny","fdi":"Inwestycje zagraniczne netto","agriculture":"Rolnictwo — udział w PKB","industry":"Przemysł — udział w PKB","services":"Usługi — udział w PKB","military":"Wydatki wojskowe","military_usd":"Wydatki wojskowe w USD","personnel":"Personel wojskowy","area":"Powierzchnia","capital":"Stolica","region":"Region","ratio":"Personel na 1000 mieszkańców","economy":"GOSPODARKA","source":"Źródło: World Bank. Każdy wskaźnik ma swój rok obserwacji.","missing":"Brakujące obserwacje są oznaczone jako brak danych.","help":"M&E-AI może pokazać publiczne dane o ludności, PKB, gospodarce, wydatkach wojskowych i personelu. Włącz opcję wyszukiwania internetowego, aby sprawdzić informacje spoza bazy danych."},
            "en": {"no":"No data in World Bank","year":"year","population":"Population","gdp":"GDP","growth":"GDP growth","gdp_pc":"GDP per capita","inflation":"CPI inflation","unemployment":"Unemployment","exports":"Exports of goods and services","imports":"Imports of goods and services","debt":"Public debt","fdi":"Net foreign investment","agriculture":"Agriculture share of GDP","industry":"Industry share of GDP","services":"Services share of GDP","military":"Military spending","military_usd":"Military spending in USD","personnel":"Military personnel","area":"Land area","capital":"Capital","region":"Region","ratio":"Personnel per 1,000 residents","economy":"ECONOMY","source":"Source: World Bank. Each indicator has its own observation year.","missing":"Missing observations are marked as no data.","help":"M&E-AI can show public data on population, GDP, the economy, military spending and personnel. Enable web search to look beyond the database."},
            "de": {"no":"Keine Daten bei der Weltbank","year":"Jahr","population":"Bevölkerung","gdp":"BIP","growth":"BIP-Wachstum","gdp_pc":"BIP pro Kopf","inflation":"CPI-Inflation","unemployment":"Arbeitslosigkeit","exports":"Waren- und Dienstleistungsexporte","imports":"Waren- und Dienstleistungsimporte","debt":"Staatsverschuldung","fdi":"Nettoauslandsinvestitionen","agriculture":"Landwirtschaftsanteil am BIP","industry":"Industrieanteil am BIP","services":"Dienstleistungsanteil am BIP","military":"Militärausgaben","military_usd":"Militärausgaben in USD","personnel":"Militärpersonal","area":"Fläche","capital":"Hauptstadt","region":"Region","ratio":"Personal je 1.000 Einwohner","economy":"WIRTSCHAFT","source":"Quelle: Weltbank. Jeder Indikator hat ein eigenes Beobachtungsjahr.","missing":"Fehlende Beobachtungen sind als keine Daten markiert.","help":"M&E-AI zeigt öffentliche Daten zu Bevölkerung, BIP, Wirtschaft, Militärausgaben und Personal. Aktiviere die Websuche für weitere Informationen."},
            "es": {"no":"Sin datos en el Banco Mundial","year":"año","population":"Población","gdp":"PIB","growth":"Crecimiento del PIB","gdp_pc":"PIB per cápita","inflation":"Inflación IPC","unemployment":"Desempleo","exports":"Exportaciones de bienes y servicios","imports":"Importaciones de bienes y servicios","debt":"Deuda pública","fdi":"Inversión extranjera neta","agriculture":"Agricultura / PIB","industry":"Industria / PIB","services":"Servicios / PIB","military":"Gasto militar","military_usd":"Gasto militar en USD","personnel":"Personal militar","area":"Superficie","capital":"Capital","region":"Región","ratio":"Personal por cada 1.000 habitantes","economy":"ECONOMÍA","source":"Fuente: Banco Mundial. Cada indicador tiene su propio año de observación.","missing":"Los datos no disponibles se indican como tales.","help":"M&E-AI muestra datos públicos de población, PIB, economía, gasto militar y personal. Activa la búsqueda web para consultar más información."},
            "fr": {"no":"Aucune donnée dans la Banque mondiale","year":"année","population":"Population","gdp":"PIB","growth":"Croissance du PIB","gdp_pc":"PIB par habitant","inflation":"Inflation IPC","unemployment":"Chômage","exports":"Exportations de biens et services","imports":"Importations de biens et services","debt":"Dette publique","fdi":"Investissements étrangers nets","agriculture":"Agriculture / PIB","industry":"Industrie / PIB","services":"Services / PIB","military":"Dépenses militaires","military_usd":"Dépenses militaires en USD","personnel":"Personnel militaire","area":"Superficie","capital":"Capitale","region":"Région","ratio":"Personnel pour 1 000 habitants","economy":"ÉCONOMIE","source":"Source : Banque mondiale. Chaque indicateur possède sa propre année d’observation.","missing":"Les observations manquantes sont indiquées comme données absentes.","help":"M&E-AI présente des données publiques sur la population, le PIB, l’économie, les dépenses militaires et le personnel. Activez la recherche web pour aller plus loin."},
            "zh": {"no":"世界银行暂无数据","year":"年份","population":"人口","gdp":"国内生产总值","growth":"GDP增长","gdp_pc":"人均GDP","inflation":"CPI通胀","unemployment":"失业率","exports":"商品和服务出口","imports":"商品和服务进口","debt":"公共债务","fdi":"净外国投资","agriculture":"农业占GDP比重","industry":"工业占GDP比重","services":"服务业占GDP比重","military":"军事支出","military_usd":"军事支出（美元）","personnel":"军事人员","area":"国土面积","capital":"首都","region":"地区","ratio":"每千名居民对应人员","economy":"经济","source":"来源：世界银行。每项指标均有自己的观测年份。","missing":"缺失的观测值标记为暂无数据。","help":"M&E-AI可显示人口、GDP、经济、军事支出和人员的公开数据。启用网络搜索可查询数据库以外的信息。"},
            "pt": {"no":"Sem dados no Banco Mundial","year":"ano","population":"População","gdp":"PIB","growth":"Crescimento do PIB","gdp_pc":"PIB per capita","inflation":"Inflação IPC","unemployment":"Desemprego","exports":"Exportações de bens e serviços","imports":"Importações de bens e serviços","debt":"Dívida pública","fdi":"Investimento estrangeiro líquido","agriculture":"Agricultura / PIB","industry":"Indústria / PIB","services":"Serviços / PIB","military":"Gastos militares","military_usd":"Gastos militares em USD","personnel":"Pessoal militar","area":"Área territorial","capital":"Capital","region":"Região","ratio":"Pessoal por 1.000 habitantes","economy":"ECONOMIA","source":"Fonte: Banco Mundial. Cada indicador tem seu próprio ano de observação.","missing":"Observações ausentes são marcadas como sem dados.","help":"M&E-AI apresenta dados públicos sobre população, PIB, economia, gastos militares e pessoal. Ative a pesquisa na web para consultar outras informações."},
            "ru": {"no":"Нет данных Всемирного банка","year":"год","population":"Население","gdp":"ВВП","growth":"Рост ВВП","gdp_pc":"ВВП на душу населения","inflation":"Инфляция ИПЦ","unemployment":"Безработица","exports":"Экспорт товаров и услуг","imports":"Импорт товаров и услуг","debt":"Государственный долг","fdi":"Чистые иностранные инвестиции","agriculture":"Сельское хозяйство / ВВП","industry":"Промышленность / ВВП","services":"Услуги / ВВП","military":"Военные расходы","military_usd":"Военные расходы в USD","personnel":"Военный персонал","area":"Площадь","capital":"Столица","region":"Регион","ratio":"Персонал на 1000 жителей","economy":"ЭКОНОМИКА","source":"Источник: Всемирный банк. Для каждого показателя указан свой год наблюдения.","missing":"Отсутствующие наблюдения отмечены как нет данных.","help":"M&E-AI показывает открытые данные о населении, ВВП, экономике, военных расходах и персонале. Включите веб-поиск для дополнительной информации."},
            "ja": {"no":"世界銀行のデータなし","year":"年","population":"人口","gdp":"GDP","growth":"GDP成長率","gdp_pc":"一人当たりGDP","inflation":"CPIインフレ率","unemployment":"失業率","exports":"財・サービスの輸出","imports":"財・サービスの輸入","debt":"公的債務","fdi":"純対外投資","agriculture":"農業 / GDP","industry":"産業 / GDP","services":"サービス / GDP","military":"軍事支出","military_usd":"軍事支出（USD）","personnel":"軍人","area":"面積","capital":"首都","region":"地域","ratio":"住民1,000人あたりの人員","economy":"経済","source":"出典：世界銀行。各指標には個別の観測年があります。","missing":"欠損している観測値はデータなしと表示されます。","help":"M&E-AIは人口、GDP、経済、軍事支出、人員の公開データを表示します。追加情報にはウェブ検索を有効にしてください。"},
            "it": {"no":"Nessun dato nella Banca Mondiale","year":"anno","population":"Popolazione","gdp":"PIL","growth":"Crescita del PIL","gdp_pc":"PIL pro capite","inflation":"Inflazione IPC","unemployment":"Disoccupazione","exports":"Esportazioni di beni e servizi","imports":"Importazioni di beni e servizi","debt":"Debito pubblico","fdi":"Investimenti esteri netti","agriculture":"Agricoltura / PIL","industry":"Industria / PIL","services":"Servizi / PIL","military":"Spesa militare","military_usd":"Spesa militare in USD","personnel":"Personale militare","area":"Superficie","capital":"Capitale","region":"Regione","ratio":"Personale per 1.000 abitanti","economy":"ECONOMIA","source":"Fonte: Banca Mondiale. Ogni indicatore ha il proprio anno di osservazione.","missing":"Le osservazioni mancanti sono indicate come dati assenti.","help":"M&E-AI mostra dati pubblici su popolazione, PIL, economia, spesa militare e personale. Attiva la ricerca web per ulteriori informazioni."},
            "ar": {"no":"لا توجد بيانات في البنك الدولي","year":"السنة","population":"السكان","gdp":"الناتج المحلي الإجمالي","growth":"نمو الناتج المحلي","gdp_pc":"الناتج للفرد","inflation":"تضخم أسعار المستهلك","unemployment":"البطالة","exports":"صادرات السلع والخدمات","imports":"واردات السلع والخدمات","debt":"الدين العام","fdi":"صافي الاستثمار الأجنبي","agriculture":"الزراعة / الناتج المحلي","industry":"الصناعة / الناتج المحلي","services":"الخدمات / الناتج المحلي","military":"الإنفاق العسكري","military_usd":"الإنفاق العسكري بالدولار","personnel":"الأفراد العسكريون","area":"المساحة","capital":"العاصمة","region":"المنطقة","ratio":"الأفراد لكل ١٠٠٠ نسمة","economy":"الاقتصاد","source":"المصدر: البنك الدولي. لكل مؤشر سنة رصد خاصة به.","missing":"تُعرض البيانات غير المتاحة على أنها غير متوفرة.","help":"يعرض M&E-AI بيانات عامة عن السكان والناتج المحلي والاقتصاد والإنفاق العسكري والأفراد. فعّل البحث على الويب للحصول على معلومات إضافية."}
        }
        L = labels[language]
        def show(item, suffix=""):
            return L["no"] if not item else f"{item['value']:,.2f}{suffix} ({L['year']} {item['year']})"

        indicators = data.get("indicators", {})
        economy_items = [("gdp_growth","growth","%"),("gdp_per_capita","gdp_pc"," USD"),("inflation","inflation","%"),("unemployment","unemployment","%"),("exports","exports"," USD"),("imports","imports"," USD"),("government_debt","debt","% GDP"),("fdi","fdi"," USD"),("agriculture","agriculture","%"),("industry","industry","%"),("services","services","%")]
        economy_report = "\n".join(f"{L[label]}: {show(indicators.get(key), suffix)}" for key,label,suffix in economy_items)
        q = question
        intents = {
            "full": ["pełny", "raport", "wszystkie", "full report", "country report", "report", "overview", "summary", "bericht", "vollständig", "informe completo", "reporte", "resumen", "rapport complet", "rapport", "résumé", "完整报告", "relatório completo", "полный отчет", "отчёт", "概要", "レポート", "rapporto completo", "تقرير كامل", "تقرير"],
            "economy": ["inflac", "bezroboc", "eksport", "import", "dług", "inwestyc", "przemysł", "rolnictw", "usług", "wzrost", "gospodar", "ekonom", "inflation", "inflación", "inflazione", "unemployment", "exports", "imports", "economy", "econom", "wirtschaft", "desempleo", "economía", "économie", "chômage", "économie", "经济", "инфляц", "эконом", "経済", "economia", "الاقتصاد"],
            "population": ["ludność", "popul", "mieszkań", "population", "people", "bevölkerung", "población", "population", "人口", "населени", "população", "popolazione", "السكان"],
            "personnel": ["żołnier", "personel", "wojsko", "wojskowych", "military personnel", "armed forces personnel", "soldiers", "troops", "militärpersonal", "personal militar", "personnel militaire", "военный персонал", "軍人", "pessoal militar", "personale militare", "الأفراد العسكريون"],
            "military": ["budżet", "wydatk", "pieni", "obron", "military spending", "military budget", "defence budget", "defense budget", "defence spending", "defense spending", "militärausgaben", "verteidigungsausgaben", "gasto militar", "dépenses militaires", "военные расходы", "軍事支出", "gastos militares", "spesa militare", "الإنفاق العسكري"],
            "gdp": ["pkb", "gdp", "bip", "pib", "ввп", "国内生产总值", "pilar", "pil", "الناتج المحلي"]
        }
        def has_intent(name):
            return any(term in q for term in intents[name])
        if has_intent("full"):
            ratio = f"{data['personnel_per_1000']:.2f}" if data["personnel_per_1000"] is not None else L["no"]
            answer = (f"{country_name} — {L['source']}\n\n{L['population']}: {show(data['population'])}\n{L['gdp']}: {show(data['gdp'], ' USD')}\n"
                      f"{L['military']}: {show(data['defense_share'], '%')}\n{L['military_usd']}: {show(data['military_expenditure'], ' USD')}\n"
                      f"{L['personnel']}: {show(data['personnel'])}\n{L['area']}: {show(data['land_area'], ' km²')}\n{L['capital']}: {data['capital']}\n{L['region']}: {data['region']}\n"
                      f"{L['ratio']}: {ratio}\n\n{L['economy']}\n{economy_report}\n\n{L['source']}")
        elif has_intent("economy"):
            answer = f"{L['economy']} — {country_name}\n{economy_report}\n\n{L['source']} {L['missing']}"
        elif has_intent("population"):
            answer = f"{L['population']} — {country_name}: {show(data['population'])}."
        elif has_intent("personnel"):
            answer = f"{L['personnel']}: {show(data['personnel'])}."
        elif has_intent("military"):
            answer = f"{L['military']}: {show(data['military_expenditure'], ' USD')}; {L['military']} / GDP: {show(data['defense_share'], '%')}."
        elif has_intent("gdp"):
            answer = f"{L['gdp']}: {show(data['gdp'], ' USD')}\n{L['gdp_pc']}: {show(indicators.get('gdp_per_capita'), ' USD')}\n{L['growth']}: {show(indicators.get('gdp_growth'), '%')}."
        else:
            answer = f"{country_name}. {L['help']}"
        json_response(self, {"answer": answer})

    def log_message(self, log_format, *args):
        print("[M&E-AI]", log_format % args)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    print(f"M&E-AI — Military & Economy AI uruchomione na porcie {port}")
    server = ThreadingHTTPServer(("0.0.0.0", port), MilitaryAIHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Zamykanie serwera...")
    finally:
        server.server_close()
