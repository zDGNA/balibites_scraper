"""
fix_review_count.py
===================
Khusus fix 24 baris yang Total_Review = 0
(rating dan mood sudah bener, tinggal jumlah review-nya)

Run: python fix_review_count.py
"""

import time, random, re, os
import pandas as pd
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from webdriver_manager.chrome import ChromeDriverManager

FINAL_FILE = "balibites_master_bali.xlsx"

def make_driver():
    opts = Options()
    opts.add_argument("--disable-blink-features=AutomationControlled")
    opts.add_argument("--start-maximized")
    opts.add_argument("--lang=id-ID")
    opts.add_experimental_option("excludeSwitches", ["enable-automation"])
    opts.add_experimental_option("useAutomationExtension", False)
    drv = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=opts)
    drv.execute_script("Object.defineProperty(navigator,'webdriver',{get:()=>undefined})")
    return drv

def scrape_review_count(driver):
    """Ambil rating + jumlah review dari halaman place yang sudah di-load."""
    rating, n_reviews = 0.0, 0

    # ── Rating ──
    for sel in [
        "div.F7nice span[aria-hidden='true']",
        "div.F7nice span",
        "span.Aq14fc",
        "div.jANrlb div.fontDisplayLarge",
    ]:
        try:
            for el in driver.find_elements(By.CSS_SELECTOR, sel):
                txt = el.text.strip().replace(',', '.')
                if re.match(r'^[1-5]\.[0-9]$', txt):
                    rating = float(txt)
                    break
            if rating > 0:
                break
        except Exception:
            pass

    # Fallback rating dari aria-label
    if rating == 0:
        try:
            el = driver.find_element(By.XPATH,
                '//*[contains(@aria-label,"bintang") or contains(@aria-label,"stars")]')
            m = re.search(r'([1-5][.,]\d)', el.get_attribute("aria-label") or "")
            if m:
                rating = float(m.group(1).replace(',', '.'))
        except Exception:
            pass

    # ── Review count ──
    for sel in [
        "div.F7nice span[aria-label*='ulasan']",
        "span[aria-label*='ulasan']",
        "span[aria-label*='review']",
        "button[jsaction*='review'] span",
        "div.F7nice span:last-child",
    ]:
        try:
            for el in driver.find_elements(By.CSS_SELECTOR, sel):
                txt = el.text.strip()
                nums = re.findall(r'\d+', txt.replace('.', '').replace(',', ''))
                if nums:
                    v = max(int(n) for n in nums)
                    if v > n_reviews:
                        n_reviews = v
            if n_reviews > 0:
                break
        except Exception:
            pass

    # Fallback dari aria-label
    if n_reviews == 0:
        try:
            el = driver.find_element(By.XPATH,
                '//*[contains(@aria-label,"ulasan") or contains(@aria-label,"review")]')
            m = re.search(r'([\d.]+)\s*(ulasan|review)', el.get_attribute("aria-label") or "", re.I)
            if m:
                n_reviews = int(re.sub(r'[^\d]', '', m.group(1)))
        except Exception:
            pass

    # Fallback: ambil dari teks page source
    if n_reviews == 0:
        try:
            page = driver.find_element(By.XPATH, '//div[@role="main"]').text
            matches = re.findall(r'([\d,\.]+)\s*ulasan', page, re.I)
            for m in matches:
                v = int(re.sub(r'[^\d]', '', m))
                if v > n_reviews:
                    n_reviews = v
        except Exception:
            pass

    return rating, n_reviews

def safe_save(df, filename):
    for i in range(3):
        try:
            df.to_excel(filename, index=False)
            print(f"    Tersimpan ({len(df)} baris)")
            return
        except PermissionError:
            print(f"     Tutup Excel! (retry {i+1}/3)")
            time.sleep(8)

def main():
    if not os.path.exists(FINAL_FILE):
        print(f" {FINAL_FILE} tidak ditemukan!")
        return

    df = pd.read_excel(FINAL_FILE)

    # Target: Total_Review = 0 (bukan null)
    mask = df['Total_Review'] == 0
    to_fix = df[mask].copy()

    print(f" Total baris    : {len(df)}")
    print(f" Total_Review=0 : {len(to_fix)} baris")

    if len(to_fix) == 0:
        print(" Semua review count sudah bersih!")
        return

    print(to_fix[['Nama', 'Kabupaten', 'Rating', 'Total_Review']].to_string())
    print()

    driver = make_driver()
    wait   = WebDriverWait(driver, 20)
    fixed  = 0
    still_zero = []

    try:
        for idx, row in to_fix.iterrows():
            nama = row['Nama']
            link = row['Link']

            if not link or pd.isna(link):
                print(f"  Skip {nama} — link kosong")
                continue

            print(f"\n[{fixed+1}/{len(to_fix)}] {nama}")

            try:
                driver.get(link)
                time.sleep(4)

                rating, n_rev = scrape_review_count(driver)

                # Update rating juga kalau berubah
                if rating > 0 and rating != row['Rating']:
                    df.at[idx, 'Rating'] = rating
                    print(f"    Rating update: {row['Rating']} → {rating}")

                df.at[idx, 'Total_Review'] = n_rev

                if n_rev > 0:
                    print(f"    Review count: {n_rev}")
                    fixed += 1
                else:
                    print(f"     Masih 0 — mungkin tempat baru / review private")
                    still_zero.append(nama)

            except Exception as e:
                print(f"    Error: {e}")
                continue

            # Save tiap 5 baris
            if (fixed) % 5 == 0:
                safe_save(df, FINAL_FILE)

            time.sleep(random.uniform(2, 4))

    finally:
        safe_save(df, FINAL_FILE)
        driver.quit()

    # ── Ringkasan ──
    print(f"\n{'='*50}")
    print(f" Selesai!")
    print(f"   Berhasil fix : {fixed}")
    print(f"   Masih 0      : {len(still_zero)}")
    if still_zero:
        print(f"   Nama yg masih 0:")
        for n in still_zero:
            print(f"     - {n}")

    df2 = pd.read_excel(FINAL_FILE)
    remaining = (df2['Total_Review'] == 0).sum()
    print(f"\nTotal_Review=0 tersisa: {remaining}")

if __name__ == "__main__":
    main()