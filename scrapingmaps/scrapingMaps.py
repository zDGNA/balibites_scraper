import time
import random
import re
import os
import pandas as pd
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager

FINAL_FILE      = "balibites_master_bali.xlsx"
TARGET_PER_KAB  = 50       # tambah berapa per kabupaten
MIN_RATING      = 0.0      # 0 = jangan filter rating (ubah ke 4.0 kalau mau filter)
MIN_REVIEWS     = 0        # 0 = jangan filter review count
SCROLL_TIMES    = 30       # makin banyak = makin banyak hasil (tapi lambat)
SCROLL_PAUSE    = 2.5      # detik antar scroll
DEBUG           = True     # True = print info mentah tiap card

KABUPATEN_LIST = [
    "Badung", "Gianyar", "Denpasar", "Tabanan",
    "Buleleng", "Bangli", "Karangasem", "Klungkung", "Jembrana"
]

SEARCH_QUERIES = [
    "restoran {kab} Bali",
    "restaurant {kab} Bali",
    "cafe {kab} Bali",
    "tempat makan {kab} Bali",
    "warung makan {kab} Bali",
    "kuliner {kab} Bali",
    "seafood {kab} Bali",
    "coffee shop {kab} Bali",
    "fine dining {kab} Bali",
    "warung lokal {kab} Bali",
]


# SELENIUM SETUP
# ─────────────────────────────────────────────
def make_driver():
    options = Options()
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--start-maximized")
    options.add_argument("--lang=id-ID")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)
    drv = webdriver.Chrome(
        service=Service(ChromeDriverManager().install()), options=options
    )
    drv.execute_script(
        "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
    )
    return drv

def normalize_name(name: str) -> str:
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\s]', '', str(name).lower())).strip()

def extract_place_id(url: str) -> str:
    m = re.search(r'0x[0-9a-f]+:0x[0-9a-f]+', str(url))
    return m.group(0) if m else ""

def build_existing_sets(df):
    names = set(df['Nama'].dropna().apply(normalize_name))
    links = set(df['Link'].dropna().astype(str))
    pids  = set(df['Link'].dropna().astype(str).apply(extract_place_id)) - {""}
    return names, links, pids

def is_duplicate(name, link, ex_names, ex_links, ex_pids):
    if normalize_name(name) in ex_names:
        return True
    if str(link) in ex_links:
        return True
    pid = extract_place_id(str(link))
    if pid and pid in ex_pids:
        return True
    return False

def scroll_results(driver):
    """Scroll panel kiri hasil search Maps."""
    panel_selectors = [
        '//div[@role="feed"]',
        '//div[contains(@aria-label,"Hasil untuk")]',
        '//div[contains(@aria-label,"Results for")]',
        '//div[@id="QA0Szd"]//div[@role="main"]',
    ]
    panel = None
    for sel in panel_selectors:
        try:
            panel = driver.find_element(By.XPATH, sel)
            if panel:
                break
        except Exception:
            continue

    for i in range(SCROLL_TIMES):
        try:
            if panel:
                driver.execute_script("arguments[0].scrollTop += 800;", panel)
            else:
                driver.execute_script("window.scrollBy(0, 800);")
        except Exception:
            driver.execute_script("window.scrollBy(0, 800);")
        time.sleep(SCROLL_PAUSE)

        try:
            driver.find_element(By.XPATH, '//*[contains(text(),"Anda telah mencapai akhir")]')
            print(f"    Akhir daftar tercapai di scroll ke-{i+1}")
            break
        except Exception:
            pass

def parse_rating_reviews(card_text: str):
    """
    Extract dari teks mentah card, contoh:
    "Warung Bu Made\n4.5\n(1,234)\nWarung · Jl. ..."
    """
    rating    = 0.0
    n_reviews = 0

    lines = [l.strip() for l in card_text.split('\n') if l.strip()]

    for line in lines:
        # Rating: angka seperti "4.5" atau "4,5"
        if re.match(r'^[45]\.[0-9]$', line) or re.match(r'^[45],[0-9]$', line):
            try:
                rating = float(line.replace(',', '.'))
            except Exception:
                pass

        # Review count: "(1.234)" atau "(1,234)" atau "1234 ulasan"
        m = re.search(r'\(?([\d][.\d,]*[\d])\)?', line)
        if m and ('(' in line or 'ulasan' in line.lower() or 'review' in line.lower()):
            try:
                n_reviews = int(re.sub(r'[^\d]', '', m.group(1)))
            except Exception:
                pass

    return rating, n_reviews

def search_places(driver, wait, query, kabupaten,
                  ex_names, ex_links, ex_pids, target):

    url = f"https://www.google.com/maps/search/{query.replace(' ', '+')}"
    driver.get(url)
    time.sleep(5)  # tunggu lebih lama

    scroll_results(driver)
    time.sleep(2)

    # Selector utama Google Maps (class Nv2PK = card container)
    cards = driver.find_elements(By.CSS_SELECTOR, "div.Nv2PK")

    if not cards:
        # Fallback: ambil semua link /maps/place/
        cards = driver.find_elements(By.CSS_SELECTOR, 'a.hfpxzc')

    if DEBUG:
        print(f"    DEBUG: {len(cards)} cards ditemukan")

    found       = []
    seen_norms  = set()

    for card in cards:
        try:
            card_text = card.text.strip()

            # ── Ambil nama ──
            name = ""
            for name_sel in [
                ".fontHeadlineSmall",
                ".qBF1Pd",
                "div[class*='fontHeadline']",
                "div[class*='NrDZNb']",
            ]:
                try:
                    name = card.find_element(By.CSS_SELECTOR, name_sel).text.strip()
                    if name:
                        break
                except Exception:
                    pass

            # Fallback: aria-label dari link
            if not name:
                try:
                    a = card.find_element(By.CSS_SELECTOR, 'a.hfpxzc')
                    name = a.get_attribute("aria-label") or ""
                except Exception:
                    pass

            name = name.strip()
            if not name or len(name) < 2:
                if DEBUG:
                    print(f"     Card skip: nama kosong | teks: {card_text[:60]}")
                continue

            # Ambil link 
            link = ""
            try:
                a = card.find_element(By.CSS_SELECTOR, 'a.hfpxzc')
                link = a.get_attribute("href") or ""
            except Exception:
                pass

            if not link:
                try:
                    link = card.get_attribute("href") or ""
                except Exception:
                    pass

            if "/maps/place/" not in str(link):
                if DEBUG:
                    print(f"     Card skip: no maps link | {name}")
                continue

            # Dedup dalam run ini 
            norm = normalize_name(name)
            if norm in seen_norms:
                continue
            seen_norms.add(norm)

            # Rating & reviews
            rating, n_reviews = parse_rating_reviews(card_text)

            if DEBUG:
                print(f"    {name} | {rating} | {n_reviews} | dup?{is_duplicate(name, link, ex_names, ex_links, ex_pids)}")

            # Filter & dedup global
            if rating < MIN_RATING:
                continue
            if n_reviews < MIN_REVIEWS:
                continue
            if is_duplicate(name, link, ex_names, ex_links, ex_pids):
                print(f"   ⏭️  Skip duplikat: {name}")
                continue

            found.append({
                "Nama"        : name,
                "Kabupaten"   : kabupaten,
                "Rating"      : rating,
                "Total_Review": n_reviews,
                "Link"        : link,
                "Total_Rev"   : None,
                "Mood_Review" : "",
                "Kategori"    : "Uncategorized",
            })
            print(f"    BARU: {name} ({rating} {n_reviews} reviews)")

            if len(found) >= target:
                break

        except Exception as e:
            if DEBUG:
                print(f"    Card error: {e}")
            continue

    return found

CHIP_SELECTORS = [
    "button.OA3ub", "div.UaQhfb button",
    "button.e2moi", "button.KNFek",
]
REVIEW_TEXT_SELECTORS = [
    "span.wiI76", "div.MyEned span",
    "span[data-expandable-section]", "div.jJc9Ad",
]

def clean_mood_text(text):
    return re.sub(r'\d+', '', text).replace('+','').replace('\n',' ').strip().lower()

def classify_mood(tags):
    cats = []
    blob = " ".join(tags).lower()
    if any(w in blob for w in ['sunset','view','pemandangan','pantai','mountain','gunung',
                                'outdoor','rooftop','alam','sawah','rice field','nature']):
        cats.append("Sunset & View")
    if any(w in blob for w in ['anak','keluarga','family','kids','playground','luas',
                                'ramah anak','child']):
        cats.append("Family Friendly")
    if any(w in blob for w in ['laptop','wifi','wi-fi','kerja','work','tenang','kopi',
                                'coffee','colokan','outlet','coworking','remote']):
        cats.append("Work from Cafe")
    if any(w in blob for w in ['night','musik','music','dj','party','bar','gaul','vibrant',
                                'live','cocktail','nightlife','club','drinks']):
        cats.append("Vibrant Nightlife")
    if any(w in blob for w in ['romantic','romantis','date','couple','candle','intimate',
                                'cozy','chill']):
        cats.append("Romantic & Cozy")
    if any(w in blob for w in ['murah','cheap','affordable','budget','terjangkau','harga','worth']):
        cats.append("Budget Friendly")
    return " | ".join(cats) if cats else "General Chill"

def scrape_mood(driver, wait, link):
    driver.get(link)
    time.sleep(4)

    # Klik tab ulasan
    for sel in ['//button[contains(@aria-label,"Ulasan")]',
                '//button[contains(@aria-label,"Review")]',
                '//button[@data-tab-index="1"]']:
        try:
            btn = wait.until(EC.element_to_be_clickable((By.XPATH, sel)))
            btn.click()
            time.sleep(3)
            break
        except Exception:
            pass

    # Scroll panel
    try:
        panel = driver.find_element(By.XPATH, '//div[@role="main"]')
        for _ in range(3):
            driver.execute_script("arguments[0].scrollTop += 500;", panel)
            time.sleep(1)
    except Exception:
        pass

    # Coba chips
    mood_tags = []
    for sel in CHIP_SELECTORS:
        try:
            chips = driver.find_elements(By.CSS_SELECTOR, sel)
            texts = [clean_mood_text(c.text) for c in chips[:20]
                     if c.text.strip() and len(c.text.strip()) > 2 and not c.text.strip().isdigit()]
            if texts:
                mood_tags = texts
                break
        except Exception:
            pass

    # Fallback snippets
    if not mood_tags:
        for sel in REVIEW_TEXT_SELECTORS:
            try:
                els = driver.find_elements(By.CSS_SELECTOR, sel)
                snips = [e.text.strip()[:100] for e in els[:8] if e.text.strip()]
                if snips:
                    mood_tags = snips
                    break
            except Exception:
                pass

    # Fallback body text
    if not mood_tags:
        try:
            body = driver.find_element(By.XPATH, '//div[@role="main"]').text
            mood_tags = list(set(re.findall(r'\b\w{4,}\b', body.lower())))[:20]
        except Exception:
            pass

    if not mood_tags:
        return "Review Kosong", "Uncategorized"

    return " | ".join(mood_tags), classify_mood(mood_tags)

def safe_save(df, filename):
    for attempt in range(3):
        try:
            df.to_excel(filename, index=False)
            print(f"    Tersimpan ({len(df)} baris)")
            return
        except PermissionError:
            print(f"     Tutup Excel dulu! (retry {attempt+1}/3)")
            time.sleep(8)

def main():
    if not os.path.exists(FINAL_FILE):
        print(f" {FINAL_FILE} tidak ditemukan!")
        return

    df = pd.read_excel(FINAL_FILE)
    df = df[df['Nama'] != 'Hasil'].drop_duplicates(subset=['Nama'], keep='first')

    for col in ['Nama','Kabupaten','Rating','Total_Review','Mood_Review','Link','Total_Rev','Kategori']:
        if col not in df.columns:
            df[col] = ""

    print(f" Data existing: {len(df)} baris")
    print(df['Kabupaten'].value_counts().to_string())

    driver    = make_driver()
    wait      = WebDriverWait(driver, 20)
    new_total = 0

    try:
        for kabupaten in KABUPATEN_LIST:
            exist_count = len(df[df['Kabupaten'] == kabupaten])
            print(f"\n{'='*55}")
            print(f" {kabupaten} — existing: {exist_count} | target tambah: {TARGET_PER_KAB}")
            print(f"{'='*55}")

            ex_names, ex_links, ex_pids = build_existing_sets(df)
            new_places   = []
            seen_in_kab  = set()

            for query_tpl in SEARCH_QUERIES:
                if len(new_places) >= TARGET_PER_KAB:
                    break

                query     = query_tpl.format(kab=kabupaten)
                remaining = TARGET_PER_KAB - len(new_places)
                print(f"\n🔍 \"{query}\" (butuh {remaining} lagi)")

                try:
                    batch = search_places(driver, wait, query, kabupaten,
                                          ex_names, ex_links, ex_pids, remaining)

                    # Update dedup realtime
                    for p in batch:
                        nn = normalize_name(p['Nama'])
                        if nn not in seen_in_kab:
                            seen_in_kab.add(nn)
                            ex_names.add(nn)
                            ex_links.add(p['Link'])
                            pid = extract_place_id(p['Link'])
                            if pid:
                                ex_pids.add(pid)
                            new_places.append(p)

                except Exception as e:
                    print(f"    Error search: {e}")

                time.sleep(random.uniform(2, 4))

            print(f"\n {kabupaten}: {len(new_places)} tempat baru ditemukan")

            # Scrape mood
            for i, place in enumerate(new_places):
                print(f"\n [{i+1}/{len(new_places)}] Mood → {place['Nama']}")
                try:
                    mood_str, cat_label = scrape_mood(driver, wait, place['Link'])
                    place['Mood_Review'] = mood_str
                    place['Kategori']    = cat_label
                    print(f"     {cat_label}")
                except Exception as e:
                    print(f"    {e}")
                    place['Mood_Review'] = "Error saat scraping"
                    place['Kategori']    = "Uncategorized"

                df = pd.concat([df, pd.DataFrame([place])], ignore_index=True)
                safe_save(df, FINAL_FILE)
                new_total += 1
                time.sleep(random.uniform(3, 6))

    finally:
        df.to_excel(FINAL_FILE, index=False)
        driver.quit()

    print(f"\n{'='*55}")
    print(f" SELESAI! Total: {len(df)} baris | Baru: {new_total}")
    print(f"\nPer Kabupaten:\n{df['Kabupaten'].value_counts().to_string()}")
    print(f"\nPer Kategori:\n{df['Kategori'].value_counts().to_string()}")

if __name__ == "__main__":
    main()