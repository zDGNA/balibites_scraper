import time
import json
import os
import pandas as pd
from DrissionPage import ChromiumPage, ChromiumOptions
import urllib.parse

# --- KONFIGURASI ---
INPUT_FILE = "balibites_enriched.json" 
OUTPUT_FILE = "balibites_with_yt_multi.xlsx"
PROGRESS_FILE = "yt_progress.txt"

def load_progress():
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE, 'r', encoding='utf-8') as f:
            return set(line.strip().lower() for line in f if line.strip())
    return set()

def save_progress(resto_name):
    with open(PROGRESS_FILE, 'a', encoding='utf-8') as f:
        f.write(f"{resto_name.strip().lower()}\n")

def is_flexible_match(target_name, found_text):
    """
    Logika: Jika nama resto > 2 kata, minimal 2 kata cocok sudah dianggap valid.
    Jika hanya 1-2 kata, semua kata harus ada.
    """
    target_words = [w.lower() for w in str(target_name).split() if len(w) > 2]
    found_text = found_text.lower()
    
    if not target_words: return False
    
    match_count = sum(1 for word in target_words if word in found_text)
    
    if len(target_words) >= 3:
        return match_count >= 2 # Minimal 2 kata cocok
    return match_count == len(target_words) # Harus cocok semua kalau kata sedikit

def main():
    co = ChromiumOptions()
    co.set_paths(local_port=9222) 
    page = ChromiumPage(co)
    
    if not os.path.exists(INPUT_FILE):
        print(f"[ERROR] {INPUT_FILE} tidak ditemukan!")
        return
    
    with open(INPUT_FILE, 'r', encoding='utf-8') as f:
        data_json = json.load(f)
    
    df = pd.DataFrame(data_json)
    for n in range(1, 4):
        if f'yt_link_{n}' not in df.columns: df[f'yt_link_{n}'] = ""

    scraped_list = load_progress()
    print(f"[INFO] Running Deep Scan Mode - Target: {len(df)} resto.")

    for i, row in df.iterrows():
        nama_resto = row.get('nama')
        if not nama_resto or str(nama_resto).strip().lower() in scraped_list:
            continue

        print(f"\n" + "="*60)
        print(f"[{i+1}/{len(df)}] TARGET: {nama_resto}")
        
        query = urllib.parse.quote(f"{nama_resto} bali review")
        page.get(f"https://www.youtube.com/results?search_query={query}")
        
        print("      [WAIT] Search Loading (8 detik)...")
        time.sleep(8) 
        page.scroll.down(600)

        collected_links = []

        # Loop pencarian sampai dapat 3 atau kehabisan kandidat
        for attempt in range(1, 10): # Cek maksimal 10 kandidat teratas
            if len(collected_links) >= 3: break

            print(f"      [SCAN] Classification Video ke-{len(collected_links)+1} (12 detik)...")
            time.sleep(12) 

            # Refresh list kandidat setiap kali balik dari video
            candidates = page.eles('xpath://a[@id="video-title"] | //a[contains(@href, "/shorts/")]')
            
            found_new = False
            for item in candidates:
                try:
                    title_text = item.text.strip().lower()
                    link_raw = item.attr('href')
                    if not link_raw: continue
                    
                    full_url = f"https://www.youtube.com{link_raw}" if link_raw.startswith('/') else link_raw
                    clean_url = full_url.split('&')[0]

                    # Cek Relevansi (2 dari 3 kata) & Pastikan belum pernah diambil
                    if is_flexible_match(nama_resto, title_text) and clean_url not in collected_links:
                        print(f"      [MATCH] Judul: '{title_text[:40]}...'")
                        
                        # Processing: Masuk ke video
                        item.click()
                        print(f"      [PROCESS] Ambil URL (6 detik)...")
                        time.sleep(6)
                        
                        collected_links.append(page.url.split('&')[0])
                        print(f"      [{len(collected_links)}/3] TERSIMPAN.")

                        # Balik ke Searching sebelumnya
                        print("      [BACK] Kembali ke pencarian (4 detik)...")
                        page.back()
                        time.sleep(4)
                        found_new = True
                        break # Keluar dari loop candidates untuk refresh pencarian
                except:
                    continue
            
            if not found_new:
                print("      [SKIP] Tidak ditemukan kandidat cocok lainnya.")
                break

        # Simpan ke Excel
        for idx, link in enumerate(collected_links):
            df.at[i, f'yt_link_{idx+1}'] = link
        
        df.to_excel(OUTPUT_FILE, index=False)
        save_progress(nama_resto)
        print(f"      [V] EXCEL UPDATED.")

    print("\n[FINISH] Proses Deep Scan Selesai!")

if __name__ == "__main__":
    main()