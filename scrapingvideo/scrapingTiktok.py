import time
import json
import os
import pandas as pd
from DrissionPage import ChromiumPage, ChromiumOptions
import urllib.parse

# --- KONFIGURASI ---
INPUT_FILE = "balibites_enriched.json" # Kembali menggunakan JSON asli
OUTPUT_FILE = "balibites_tiktok_results.xlsx"
PROGRESS_FILE = "tiktok_progress.txt"

def load_progress():
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE, 'r', encoding='utf-8') as f:
            return set(line.strip().lower() for line in f if line.strip())
    return set()

def save_progress(resto_name):
    with open(PROGRESS_FILE, 'a', encoding='utf-8') as f:
        f.write(f"{resto_name.strip().lower()}\n")

def is_flexible_match(target_name, text_source):
    target_words = [w.lower() for w in str(target_name).split() if len(w) > 2]
    text_source = text_source.lower()
    if not target_words: return False
    match_count = sum(1 for word in target_words if word in text_source)
    if len(target_words) >= 3:
        return match_count >= 2
    return match_count == len(target_words)

def main():
    co = ChromiumOptions()
    co.set_paths(local_port=9444) # Jalur TikTok
    page = ChromiumPage(co)
    
    if not os.path.exists(INPUT_FILE):
        print(f"[ERROR] {INPUT_FILE} tidak ditemukan!")
        return
    
    # BACA DATA DARI JSON
    with open(INPUT_FILE, 'r', encoding='utf-8') as f:
        data_json = json.load(f)
    
    df = pd.DataFrame(data_json)
    
    # Inisialisasi kolom TikTok
    for n in range(1, 4):
        col_name = f'tiktok_link_{n}'
        if col_name not in df.columns:
            df[col_name] = ""

    scraped_list = load_progress()
    print(f"[INFO] TikTok Deep Scan Started - Source: JSON")

    for i, row in df.iterrows():
        # Gunakan key "nama" dari JSON
        nama_resto = row.get('nama')
        if not nama_resto or str(nama_resto).strip().lower() in scraped_list:
            continue

        print(f"\n" + "="*60)
        print(f"[{i+1}/{len(df)}] TARGET TIKTOK: {nama_resto}")
        
        encoded_query = urllib.parse.quote(f"{nama_resto} bali")
        page.get(f"https://www.tiktok.com/search?q={encoded_query}")
        # page.get(f"https://www.tiktok.com/search/video?q={encoded_query}")
        
        print("      [WAIT] Search Loading (15 detik)...")
        time.sleep(15) 
        page.scroll.down(600)

        collected_links = []
        # Mengambil container video
        containers = page.eles('xpath://div[contains(@class, "DivItemContainerV2")]')

        for container in containers:
            if len(collected_links) >= 3: break
            
            try:
                # TRIPLE CHECK LOGIC dari elemen yang kamu kasih
                user_text = container.ele('xpath:.//p[contains(@class, "PUniqueId")]').text
                caption_text = container.ele('xpath:.//div[@data-e2e="search-card-video-caption"]').text
                img_alt = container.ele('xpath:.//img').attr('alt')
                
                full_text = f"{user_text} {caption_text} {img_alt}".lower()
                
                if is_flexible_match(nama_resto, full_text):
                    link_ele = container.ele('xpath:.//a[contains(@href, "/video/")]')
                    link_raw = link_ele.attr('href')
                    clean_url = link_raw.split('?')[0]

                    if clean_url not in collected_links:
                        print(f"      [MATCH] Found: {user_text} | {caption_text[:30]}...")
                        
                        link_ele.click()
                        print(f"      [PROCESS] Ambil URL TikTok (10 detik)...")
                        time.sleep(10)
                        
                        collected_links.append(page.url.split('?')[0])
                        print(f"      [{len(collected_links)}/3] TERSIMPAN.")

                        page.back()
                        print("      [BACK] Kembali (10 detik)...")
                        time.sleep(10)
            except:
                continue

        # Simpan link ke DataFrame
        for idx, link in enumerate(collected_links):
            df.at[i, f'tiktok_link_{idx+1}'] = link
        
        # Simpan Progres
        df.to_excel(OUTPUT_FILE, index=False)
        save_progress(str(nama_resto))
        print(f"      [V] EXCEL TIKTOK UPDATED.")

    print("\n[FINISH] Scraping TikTok selesai!")

if __name__ == "__main__":
    main()