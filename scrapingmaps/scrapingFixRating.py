import time, random, re, os
import pandas as pd
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager

FINAL_FILE = "balibites_master_bali.xlsx"

# Chips navigasi Maps yang BUKAN ulasan tempat — harus di-filter
NAV_CHIPS = {
    "restoran terdekat", "hotel", "rekomendasi aktivitas", "bar",
    "kopi", "bawa pulang", "minimarket", "semua filter",
    "semua", "rating", "masakan", "jam buka",
}

def is_nav_mood(mood_str: str) -> bool:
    """Return True kalau mood_str isinya chips navigasi Maps (bukan ulasan)."""
    if not mood_str or pd.isna(mood_str):
        return True
    tags = [t.strip().lower() for t in str(mood_str).split("|")]
    nav_count = sum(1 for t in tags if t in NAV_CHIPS)
    # Kalau lebih dari separuh adalah nav chip → mood salah
    return nav_count > len(tags) * 0.4

# ─────────────────────────────────────────────
# DRIVER
# ─────────────────────────────────────────────
def make_driver():
    opts = Options()
    opts.add_argument("--disable-blink-features=AutomationControlled")
    opts.add_argument("--start-maximized")
    opts.add_argument("--lang=id-ID")
    opts.add_experimental_option("excludeSwitches", ["enable-automation"])
    opts.add_experimental_option("useAutomationExtension", False)
    drv = webdriver.Chrome(
        service=Service(ChromeDriverManager().install()), options=opts
    )
    drv.execute_script(
        "Object.defineProperty(navigator,'webdriver',{get:()=>undefined})"
    )
    return drv

# ─────────────────────────────────────────────
# SCRAPE RATING & REVIEW COUNT
# ─────────────────────────────────────────────
def scrape_rating_reviews(driver, wait):
    """
    Ambil rating dan jumlah review dari halaman place Maps.
    Sudah di-load sebelum fungsi ini dipanggil.
    """
    rating, n_reviews = 0.0, 0

    # ── Rating ──────────────────────────────────
    rating_selectors = [
        # Selector utama: angka besar di header
        "div.F7nice span[aria-hidden='true']",
        "div.F7nice span",
        "span.Aq14fc",
        "div.jANrlb div.fontDisplayLarge",
        "span[aria-label*='bintang'] ",
        "div[jsaction*='rating'] span",
    ]
    for sel in rating_selectors:
        try:
            els = driver.find_elements(By.CSS_SELECTOR, sel)
            for el in els:
                txt = el.text.strip().replace(',', '.')
                if re.match(r'^[1-5]\.[0-9]$', txt):
                    rating = float(txt)
                    break
            if rating > 0:
                break
        except Exception:
            pass

    # Fallback: cari di aria-label
    if rating == 0:
        try:
            el = driver.find_element(By.XPATH,
                '//*[contains(@aria-label,"bintang") or contains(@aria-label,"stars")]')
            m = re.search(r'([1-5][.,]\d)', el.get_attribute("aria-label") or "")
            if m:
                rating = float(m.group(1).replace(',', '.'))
        except Exception:
            pass

    # ── Review count ───────────────────────────
    review_selectors = [
        "div.F7nice span[aria-label*='ulasan']",
        "span[aria-label*='ulasan']",
        "span[aria-label*='review']",
        "div.F7nice span:last-child",
        "button[jsaction*='review'] span",
    ]
    for sel in review_selectors:
        try:
            els = driver.find_elements(By.CSS_SELECTOR, sel)
            for el in els:
                txt = el.text.strip()
                # Format: "(1.234)" atau "1.234 ulasan"
                nums = re.findall(r'\d+', txt.replace('.', '').replace(',', ''))
                if nums:
                    v = int(nums[0])
                    if v > n_reviews:
                        n_reviews = v
            if n_reviews > 0:
                break
        except Exception:
            pass

    # Fallback aria-label
    if n_reviews == 0:
        try:
            el = driver.find_element(By.XPATH,
                '//*[contains(@aria-label,"ulasan") or contains(@aria-label,"review")]')
            m = re.search(r'([\d,.]+)\s*(ulasan|review)', el.get_attribute("aria-label") or "", re.I)
            if m:
                n_reviews = int(re.sub(r'[^\d]', '', m.group(1)))
        except Exception:
            pass

    return rating, n_reviews

# ─────────────────────────────────────────────
# SCRAPE MOOD (versi bersih — filter nav chips)
# ─────────────────────────────────────────────
CHIP_SEL = [
    "button.OA3ub", "div.UaQhfb button",
    "button.e2moi", "button.KNFek",
]
SNIP_SEL = [
    "span.wiI76", "div.MyEned span",
    "span[data-expandable-section]", "div.jJc9Ad",
]

def clean_tag(t):
    return re.sub(r'\d+', '', t).replace('+', '').replace('\n', ' ').strip().lower()

def classify(tags):
    cats, blob = [], " ".join(tags).lower()
    if any(w in blob for w in ['sunset','view','pemandangan','pantai','mountain','gunung',
                                'outdoor','rooftop','alam','sawah','rice field','nature']):
        cats.append("Sunset & View")
    if any(w in blob for w in ['anak','keluarga','family','kids','playground','luas','child']):
        cats.append("Family Friendly")
    if any(w in blob for w in ['laptop','wifi','wi-fi','kerja','work','tenang','kopi',
                                'coffee','colokan','outlet','coworking','remote']):
        cats.append("Work from Cafe")
    if any(w in blob for w in ['night','musik','music','dj','party','bar','gaul','vibrant',
                                'live','cocktail','nightlife','club','drinks']):
        cats.append("Vibrant Nightlife")
    if any(w in blob for w in ['romantic','romantis','date','couple','candle','intimate','cozy','chill']):
        cats.append("Romantic & Cozy")
    if any(w in blob for w in ['murah','cheap','affordable','budget','terjangkau','harga','worth']):
        cats.append("Budget Friendly")
    return " | ".join(cats) if cats else "General Chill"

def scrape_mood_clean(driver, wait):
    """
    Ambil mood dari halaman place yang sudah di-load.
    Filter chips navigasi Maps.
    """
    # Klik tab ulasan
    for sel in ['//button[contains(@aria-label,"Ulasan")]',
                '//button[contains(@aria-label,"Review")]',
                '//button[@data-tab-index="1"]']:
        try:
            wait.until(EC.element_to_be_clickable((By.XPATH, sel))).click()
            time.sleep(3)
            break
        except Exception:
            pass

    # Scroll panel
    try:
        p = driver.find_element(By.XPATH, '//div[@role="main"]')
        for _ in range(3):
            driver.execute_script("arguments[0].scrollTop+=500;", p)
            time.sleep(1)
    except Exception:
        pass

    tags = []

    # Chips ulasan
    for sel in CHIP_SEL:
        try:
            chips = driver.find_elements(By.CSS_SELECTOR, sel)
            raw = [clean_tag(c.text) for c in chips[:25]
                   if c.text.strip() and len(c.text.strip()) > 2
                   and not c.text.strip().isdigit()]
            # Filter nav chips
            filtered = [t for t in raw if t not in NAV_CHIPS and len(t) > 3]
            if filtered:
                tags = filtered
                break
        except Exception:
            pass

    # Fallback: snippet ulasan
    if not tags:
        for sel in SNIP_SEL:
            try:
                els = driver.find_elements(By.CSS_SELECTOR, sel)
                s = [e.text.strip()[:100] for e in els[:8] if e.text.strip()]
                if s:
                    tags = s
                    break
            except Exception:
                pass

    # Fallback body text (tapi filter nav words)
    if not tags:
        try:
            body = driver.find_element(By.XPATH, '//div[@role="main"]').text
            words = list(set(re.findall(r'\b\w{5,}\b', body.lower())))
            tags = [w for w in words if w not in NAV_CHIPS][:20]
        except Exception:
            pass

    if not tags:
        return "Review Kosong", "Uncategorized"

    return " | ".join(tags), classify(tags)

# ─────────────────────────────────────────────
# SAVE
# ─────────────────────────────────────────────
def safe_save(df, filename):
    for i in range(3):
        try:
            df.to_excel(filename, index=False)
            print(f"     Tersimpan ({len(df)} baris)")
            return
        except PermissionError:
            print(f"      Tutup Excel! (retry {i+1}/3)")
            time.sleep(8)

# ─────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────
def main():
    if not os.path.exists(FINAL_FILE):
        print(f"  {FINAL_FILE} tidak ditemukan!")
        return

    df = pd.read_excel(FINAL_FILE)
    print(f"  Total baris: {len(df)}")

    # Tentukan baris yang perlu di-repair
    need_rating = df['Rating'] == 0
    need_mood   = df['Mood_Review'].apply(is_nav_mood)

    mask = need_rating | need_mood
    to_fix = df[mask].copy()

    print(f"  Perlu repair:")
    print(f"   Rating = 0          : {need_rating.sum()}")
    print(f"   Mood salah/nav chip : {need_mood.sum()}")
    print(f"   Total unik          : {mask.sum()}")

    if mask.sum() == 0:
        print("  Semua data sudah bersih!")
        return

    driver = make_driver()
    wait   = WebDriverWait(driver, 20)
    fixed  = 0
    errors = 0

    try:
        for idx, row in to_fix.iterrows():
            nama = row['Nama']
            link = row['Link']

            if not link or pd.isna(link):
                print(f"\n   Skip {nama} — link kosong")
                continue

            print(f"\n{'─'*55}")
            print(f"  [{fixed+1}/{mask.sum()}] {nama}")

            try:
                driver.get(link)
                time.sleep(4)

                # ── Repair Rating & Review ──
                if need_rating[idx]:
                    rating, n_rev = scrape_rating_reviews(driver, wait)
                    df.at[idx, 'Rating']       = rating
                    df.at[idx, 'Total_Review'] = n_rev
                    print(f"     Rating: {rating} |   Reviews: {n_rev}")
                else:
                    print(f"     Rating OK ({row['Rating']}) — skip re-scrape")

                # ── Repair Mood ──
                if need_mood[idx]:
                    mood_str, cat = scrape_mood_clean(driver, wait)
                    df.at[idx, 'Mood_Review'] = mood_str
                    df.at[idx, 'Kategori']    = cat
                    print(f"      Kategori: {cat}")
                    print(f"     Mood: {mood_str[:60]}...")
                else:
                    print(f"     Mood OK — skip re-scrape")

                fixed += 1

            except Exception as e:
                print(f"     Error: {e}")
                errors += 1
                continue

            # Save tiap 5 baris
            if fixed % 5 == 0:
                safe_save(df, FINAL_FILE)

            time.sleep(random.uniform(3, 5))

    finally:
        safe_save(df, FINAL_FILE)
        driver.quit()

    # ── Ringkasan ──
    print(f"\n{'='*55}")
    print(f"  Repair selesai!")
    print(f"   Berhasil difix : {fixed}")
    print(f"   Error          : {errors}")
    print(f"\nCek kondisi akhir:")
    df2 = pd.read_excel(FINAL_FILE)
    print(f"  Rating = 0     : {(df2['Rating']==0).sum()}")
    bad_mood_left = df2['Mood_Review'].apply(is_nav_mood).sum()
    print(f"  Mood salah     : {bad_mood_left}")
    print(f"\nPer Kabupaten:\n{df2['Kabupaten'].value_counts().to_string()}")
    print(f"\nPer Kategori:\n{df2['Kategori'].value_counts().to_string()}")

if __name__ == "__main__":
    main()