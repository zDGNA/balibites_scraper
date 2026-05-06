import time
import os
import pandas as pd
from DrissionPage import ChromiumPage, ChromiumOptions
import msvcrt

# --- KONFIGURASI FILE ---
INPUT_FILE = "balibites_enriched.json" 
OUTPUT_FILE = "balibites_reels_results.xlsx"
PROGRESS_FILE = "reels_progress.txt"

def clean_duplicates(file_path):
    """Membersihkan duplikat di file Excel agar data tetap konsisten"""
    if os.path.exists(file_path):
        try:
            df = pd.read_excel(file_path)
            original_count = len(df)
            df = df.drop_duplicates(subset=['Nama Asli JSON'], keep='first')
            if len(df) < original_count:
                df.to_excel(file_path, index=False)
                print(f"[CLEANUP] Menghapus {original_count - len(df)} baris duplikat.")
            return df
        except Exception as e:
            print(f"[ERROR] Gagal membersihkan duplikat: {e}")
    return None

def load_progress():
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE, 'r', encoding='utf-8') as f:
            return set(line.strip().lower() for line in f if line.strip())
    return set()

def save_progress(resto_name):
    with open(PROGRESS_FILE, 'a', encoding='utf-8') as f:
        f.write(f"{resto_name.strip().lower()}\n")

def search_on_instagram(page, query):
    """Membuka homepage IG terlebih dahulu sebelum mencari"""
    try:
        # Reset ke homepage setiap kali pencarian baru dimulai
        print(f"      [RESET] Kembali ke homepage Instagram...")
        page.get("https://www.instagram.com/")
        time.sleep(3)

        # Seleksi elemen input berdasarkan aria-label
        search_input = page.ele('@aria-label=Search input', timeout=7)
        
        if not search_input:
            search_icon = page.ele('@aria-label=Search', timeout=3)
            if search_icon:
                search_icon.click()
                time.sleep(1.5)
                search_input = page.ele('@aria-label=Search input')

        if search_input:
            print(f"      [SEARCH] Mengetik: {query}")
            search_input.clear()
            search_input.input(query)
            time.sleep(1.5)
            search_input.input('\n') 
            time.sleep(3) 
            return True
        return False
    except Exception:
        return False

def main():
    # Pembersihan awal agar excel tidak korup atau double
    clean_duplicates(OUTPUT_FILE)
    
    co = ChromiumOptions()
    co.set_paths(local_port=9444) 
    page = ChromiumPage(co)
    
    if not os.path.exists(INPUT_FILE):
        print(f"[ERROR] File {INPUT_FILE} tidak ditemukan!")
        return

    # Load data dari output jika ada (resume progress)
    df = pd.read_excel(OUTPUT_FILE) if os.path.exists(OUTPUT_FILE) else pd.read_excel(INPUT_FILE)

    for n in range(1, 4):
        if f'reels_link_{n}' not in df.columns: df[f'reels_link_{n}'] = ""

    scraped_list = load_progress()

    for i, row in df.iterrows():
        nama_resto = str(row['Nama Asli JSON']).strip()
        
        # Cek apakah sudah pernah di-scrape
        sudah_ada_link = any([pd.notna(row[f'reels_link_{n}']) and row[f'reels_link_{n}'] != "" for n in range(1, 4)])
        if nama_resto.lower() in scraped_list or sudah_ada_link:
            continue

        print(f"\n" + "="*60)
        print(f"[{i+1}] >>> TARGET: {nama_resto}")
        
        # Start searching di IG (Selalu mulai dari Home)
        search_query = f"{nama_resto}"
        if not search_on_instagram(page, search_query):
            print("      [MANUAL] Kolom search tidak otomatis terbuka. Silakan cari manual.")

        collected_reels = []
        start_time = time.time()
        TIMEOUT_LIMIT = 180 # 3 menit untuk fleksibilitas manual search
        
        print(f"      [STANDBY] Menunggu link Reels...")
        
        while len(collected_reels) < 3:
            current_url = page.url
            
            # Deteksi link Reels/Post yang valid
            if "instagram.com" in current_url and any(x in current_url for x in ["/reels/", "/reel/", "/p/"]):
                if all(x not in current_url for x in ["search", "explore", "popular"]):
                    clean_link = current_url.split('?')[0]
                    if clean_link not in collected_reels:
                        collected_reels.append(clean_link)
                        print(f"   [ADDED] ({len(collected_reels)}/3): {clean_link}")
                        
                        if len(collected_reels) < 3:
                            page.back()
                            time.sleep(2)

            # Kontrol keyboard
            if msvcrt.kbhit():
                char = msvcrt.getch().decode('utf-8').lower()
                if char == 's': break
                elif char == 'q': return
            
            if time.time() - start_time > TIMEOUT_LIMIT: break
            time.sleep(0.5)

        # Simpan link ke dataframe
        for idx, link in enumerate(collected_reels):
            df.at[i, f'reels_link_{idx+1}'] = link

        # Simpan file setiap kali ganti restoran agar aman
        df.to_excel(OUTPUT_FILE, index=False)
        save_progress(nama_resto)

    print("\n[FINISH] Semua restoran telah diproses dan duplikat dibersihkan.")

if __name__ == "__main__":
    main()