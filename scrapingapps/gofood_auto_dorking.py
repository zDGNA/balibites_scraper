import time
import json
import os
import pandas as pd
from DrissionPage import ChromiumPage
import msvcrt
import urllib.parse

# --- KONFIGURASI ---
INPUT_JSON = "balibites_enriched.json"
OUTPUT_FILE = "balibitesgrabfood_final_results.xlsx"
PROGRESS_FILE = "scraped_progress_grabfood.txt"
DELAY_BUAT_KLIK = 8 

def load_progress():
    """Mengambil list resto yang sudah sukses dari TXT dan Excel (Double Check)"""
    progress = set()
    # Cek dari file TXT
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE, 'r', encoding='utf-8') as f:
            progress.update(line.strip().lower() for line in f if line.strip())
    
    # Cek dari file Excel (biar sinkron kalau TXT kehapus)
    if os.path.exists(OUTPUT_FILE):
        try:
            df = pd.read_excel(OUTPUT_FILE)
            if 'Nama Asli JSON' in df.columns:
                progress.update(df['Nama Asli JSON'].astype(str).str.lower().str.strip().tolist())
        except:
            pass
    return progress

def save_progress(resto_name):
    with open(PROGRESS_FILE, 'a', encoding='utf-8') as f:
        f.write(f"{resto_name.strip().lower()}\n")

def main():
    print("\n" + "="*60)
    print("    GRABFOOD COLLECTOR - SMART MEMORY MODE")
    print("="*60)
    
    if not os.path.exists(INPUT_JSON):
        print(f"[ERROR] File '{INPUT_JSON}' tidak ditemukan!")
        return

    # Load Data JSON
    with open(INPUT_JSON, 'r', encoding='utf-8') as f:
        restos = json.load(f)

    # Filter data yang belum diproses
    scraped_list = load_progress()
    todo_list = [r for r in restos if r.get("nama", "").strip().lower() not in scraped_list]
    
    print(f"[MEMORY] Ditemukan {len(scraped_list)} resto sudah tersimpan.")
    print(f"[STATUS] Sisa yang harus dikerjakan: {len(todo_list)} resto.")

    if not todo_list:
        print("[DONE] Semua data sudah lengkap di memory!")
        return

    page = ChromiumPage()

    for i, resto in enumerate(todo_list):
        nama_resto = resto.get("nama", "").strip()
        lat = resto.get("lat", "N/A")
        long = resto.get("long", "N/A")
        
        # Search Langsung ke Grab
        encoded_name = urllib.parse.quote(nama_resto)
        grab_url = f"https://food.grab.com/id/id/restaurants?search={encoded_name}"
        
        print(f"\n[{len(todo_list)-i}] >>> SEARCHING: {nama_resto}")
        page.get(grab_url)

        print(f"      [WAIT] {DELAY_BUAT_KLIK}s buat kamu pilih resto...")
        time.sleep(DELAY_BUAT_KLIK)

        target_found = False
        start_time = time.time()
        
        while True:
            # Deteksi halaman resto
            if "/restaurant/" in page.url and "search=" not in page.url:
                target_found = True
                break
            
            # Kontrol Terminal
            if msvcrt.kbhit():
                char = msvcrt.getch().decode('utf-8').lower()
                if char == 's': 
                    print(f"      [SKIP] Dilewati manual.")
                    save_progress(nama_resto)
                    break
                elif char == 'q':
                    print("\n[STOP] Program dihentikan.")
                    return
            
            if time.time() - start_time > 60: 
                print("      [TIMEOUT] Tidak ada aksi, lanjut...")
                break
            time.sleep(0.5)

        if target_found:
            try:
                time.sleep(2)
                
                # Scraping Data
                rating = page.ele('.rating___1ZywF').text if page.ele('.rating___1ZywF') else "N/A"
                cat = page.ele('.cuisine___3sorn').text if page.ele('.cuisine___3sorn') else "N/A"
                nama_grab = page.ele('t:h1').text if page.ele('t:h1') else nama_resto
                
                new_row = {
                    "Nama Asli JSON": nama_resto,
                    "Nama Grab": nama_grab,
                    "Latitude": lat,
                    "Longitude": long,
                    "Rating": rating,
                    "Kategori": cat,
                    "URL": page.url,
                    "Status": "Success"
                }
                
                # Save & Update Memory
                current_data = []
                if os.path.exists(OUTPUT_FILE):
                    try: current_data = pd.read_excel(OUTPUT_FILE).to_dict('records')
                    except: pass
                
                current_data.append(new_row)
                pd.DataFrame(current_data).to_excel(OUTPUT_FILE, index=False)
                
                save_progress(nama_resto)
                print(f"      [SAVED] {nama_grab} (Lat: {lat}, Long: {long})")
                
            except Exception as e:
                print(f"      [ERROR] Gagal: {e}")

    print("\n[FINISH] Memory diperbarui. Cek file Excel-mu!")

if __name__ == "__main__":
    main()