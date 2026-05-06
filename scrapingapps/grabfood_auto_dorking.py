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
DELAY_BUAT_KLIK = 15

def load_progress():
    """Fungsi untuk mengecek ulang progress dari TXT dan EXCEL"""
    progress = set()
    
    # 1. Cek dari file TXT
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE, 'r', encoding='utf-8') as f:
            progress.update(line.strip().lower() for line in f if line.strip())
    
    # 2. Cek dari file Excel (Jika ada data yang di Excel tapi belum tercatat di TXT)
    if os.path.exists(OUTPUT_FILE):
        try:
            df = pd.read_excel(OUTPUT_FILE)
            if 'Nama Asli JSON' in df.columns:
                # Ambil kolom nama, bersihkan, dan masukkan ke set progress
                excel_names = df['Nama Asli JSON'].astype(str).str.lower().str.strip().tolist()
                progress.update(excel_names)
        except Exception:
            pass
            
    return progress

def save_progress(resto_name):
    with open(PROGRESS_FILE, 'a', encoding='utf-8') as f:
        f.write(f"{resto_name.strip().lower()}\n")

def save_to_excel(data_row):
    current_data = []
    if os.path.exists(OUTPUT_FILE):
        try:
            current_data = pd.read_excel(OUTPUT_FILE).to_dict('records')
        except:
            pass
    current_data.append(data_row)
    pd.DataFrame(current_data).to_excel(OUTPUT_FILE, index=False)

def main():
    print("\n" + "="*60)
    print("    GRABFOOD COLLECTOR - RE-CHECK PROGRESS MODE")
    print("="*60)
    print("KONTROL: [S] Skip Manual | [Q] Quit Program")
    
    if not os.path.exists(INPUT_JSON):
        print(f"[ERROR] File '{INPUT_JSON}' tidak ditemukan!")
        return

    with open(INPUT_JSON, 'r', encoding='utf-8') as f:
        restos = json.load(f)

    # LOAD PROGRESS ULANG (GABUNGAN TXT + EXCEL)
    scraped_list = load_progress()
    todo_list = [r for r in restos if r.get("nama", "").strip().lower() not in scraped_list]
    
    print(f"[MEMORY] {len(scraped_list)} resto sudah terdata di database.")
    print(f"[STATUS] Sisa pengerjaan: {len(todo_list)} resto.")

    if not todo_list:
        print("[DONE] Semua data sudah masuk memory!")
        return

    page = ChromiumPage()

    for i, resto in enumerate(todo_list):
        nama_resto = resto.get("nama", "").strip()
        lat = resto.get("lat", "N/A")
        long = resto.get("long", "N/A")
        
        encoded_name = urllib.parse.quote(nama_resto)
        grab_url = f"https://food.grab.com/id/id/restaurants?search={encoded_name}"
        
        print(f"\n[{len(todo_list)-i}] >>> SEARCHING: {nama_resto}")
        page.get(grab_url)
        print(f"      [WAIT] {DELAY_BUAT_KLIK}s buat milih...")
        time.sleep(DELAY_BUAT_KLIK)

        target_found = False
        skip_reason = None
        start_time = time.time()
        
        while True:
            if "/restaurant/" in page.url and "search=" not in page.url:
                target_found = True
                break
            
            if msvcrt.kbhit():
                char = msvcrt.getch().decode('utf-8').lower()
                if char == 's': 
                    skip_reason = "Skipped (Manual)"
                    break
                elif char == 'q':
                    print("\n[STOP] Program dihentikan user.")
                    return
            
            if time.time() - start_time > 60: 
                skip_reason = "Skipped (Timeout)"
                break
            
            time.sleep(0.5)

        if target_found:
            try:
                time.sleep(2)
                rating = page.ele('.rating___1ZywF').text if page.ele('.rating___1ZywF') else "N/A"
                cat = page.ele('.cuisine___3sorn').text if page.ele('.cuisine___3sorn') else "N/A"
                nama_grab = page.ele('t:h1').text if page.ele('t:h1') else nama_resto
                
                res_data = {
                    "Nama Asli JSON": nama_resto, "Nama Grab": nama_grab,
                    "Latitude": lat, "Longitude": long,
                    "Rating": rating, "Kategori": cat,
                    "URL": page.url, "Status": "Success"
                }
                save_to_excel(res_data)
                save_progress(nama_resto)
                print(f"      [SAVED] Success: {nama_grab}")
                
            except Exception as e:
                print(f"      [ERROR] Gagal ambil data: {e}")
        
        elif skip_reason:
            skip_data = {
                "Nama Asli JSON": nama_resto, "Nama Grab": "-",
                "Latitude": lat, "Longitude": long,
                "Rating": "-", "Kategori": "-",
                "URL": page.url, "Status": skip_reason
            }
            save_to_excel(skip_data)
            save_progress(nama_resto)
            print(f"      [{skip_reason.upper()}] Data dilewati dan dicatat ke memory.")

    print("\n[FINISH] Proses selesai. Memory aman!")

if __name__ == "__main__":
    main()