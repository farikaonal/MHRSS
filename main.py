import tkinter as tk
from tkinter import ttk, messagebox
import psycopg2
from datetime import datetime, date
import traceback
from tkcalendar import Calendar, DateEntry  # Takvim için eklendi
from PIL import Image, ImageTk

# Hata log dosyası
ERROR_LOG_PATH = "error_log.txt"

def log_error(exc):
    with open(ERROR_LOG_PATH, "a") as f:
        f.write(f"\n--- Hata: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ---\n")
        traceback.print_exc(file=f)
        f.write("\n")

# Veritabanı bağlantısı
def veritabani_baglanti():
    try:
        conn = psycopg2.connect(
            dbname="mhrs",
            user="postgres",
            password="farika1907",
            host="localhost",
            port="5432"
        )
        return conn
    except Exception as e:
        log_error(e)
        messagebox.showerror("Veritabanı Bağlantı Hatası", str(e))

# Tablo verilerini getirme
def hastaneleri_getir():
    conn = veritabani_baglanti()
    cursor = conn.cursor()
    cursor.execute("SELECT id, ad FROM hastaneler")
    veriler = cursor.fetchall()
    cursor.close()
    conn.close()
    return veriler

def bolumleri_getir():
    conn = veritabani_baglanti()
    cursor = conn.cursor()
    cursor.execute("SELECT id, ad FROM bolumler")
    veriler = cursor.fetchall()
    cursor.close()
    conn.close()
    return veriler

def doktorlari_getir(hastane_id=None, bolum_id=None):
    conn = veritabani_baglanti()
    cursor = conn.cursor()
    sorgu = "SELECT id, ad || ' ' || soyad FROM doktorlar WHERE 1=1"
    params = []
    if hastane_id:
        sorgu += " AND hastane_id = %s"
        params.append(hastane_id)
    if bolum_id:
        sorgu += " AND bolum_id = %s"
        params.append(bolum_id)
    cursor.execute(sorgu, tuple(params))
    veriler = cursor.fetchall()
    cursor.close()
    conn.close()
    return veriler

# Hasta kaydı
def hasta_ekle_veya_al(tc, ad, soyad, dogum_tarihi, telefon):
    conn = veritabani_baglanti()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM hastalar WHERE tc_kimlik_no = %s", (tc,))
    sonuc = cursor.fetchone()
    if sonuc:
        hasta_id = sonuc[0]
    else:
        cursor.execute("""
            INSERT INTO hastalar (tc_kimlik_no, ad, soyad, dogum_tarihi, telefon)
            VALUES (%s, %s, %s, %s, %s) RETURNING id
        """, (tc, ad, soyad, dogum_tarihi, telefon))
        hasta_id = cursor.fetchone()[0]
        conn.commit()
    cursor.close()
    conn.close()
    return hasta_id

# Doktorları combobox'a göre güncelle
def doktor_secimi_guncelle(*args):
    hastane = hastane_combobox.get()
    bolum = bolum_combobox.get()
    hastane_id = hastane_id_map.get(hastane)
    bolum_id = bolum_id_map.get(bolum)
    doktorlar = doktorlari_getir(hastane_id, bolum_id)
    doktor_combobox['values'] = [d[1] for d in doktorlar]
    doktor_id_map.clear()
    for d in doktorlar:
        doktor_id_map[d[1]] = d[0]
    doktor_combobox.set('')

# Tarih kontrolü için yardımcı fonksiyon
def tarih_gecerli_mi(kontrol_tarihi):
    try:
        if isinstance(kontrol_tarihi, str):
            # Tarih string ise datetime objesine çevir
            if ' ' in kontrol_tarihi:  # Eğer saat bilgisi varsa
                kontrol_datetime = datetime.strptime(kontrol_tarihi, '%Y-%m-%d %H:%M')
            else:
                kontrol_datetime = datetime.strptime(kontrol_tarihi, '%Y-%m-%d')
        else:
            kontrol_datetime = kontrol_tarihi

        bugun = datetime.now()
        return kontrol_datetime.date() >= bugun.date()
    except Exception as e:
        print(f"Tarih kontrolünde hata: {str(e)}")
        return False

# Doktorun müsait olmadığı günleri kontrol et
def doktor_musait_mi(doktor_id, randevu_tarihi):
    try:
        # Önce tarih kontrolü yap
        if not tarih_gecerli_mi(randevu_tarihi):
            print("Geçmiş tarih seçildi!")
            return False

        conn = veritabani_baglanti()
        cursor = conn.cursor()
        
        print(f"Kontrol edilen doktor ID: {doktor_id}")
        print(f"Kontrol edilen tarih: {randevu_tarihi}")
        
        cursor.execute("""
            SELECT COUNT(*) 
            FROM doktor_musait_olmayan_gunler 
            WHERE doktor_id = %s 
            AND DATE(tarih) = DATE(%s)
        """, (doktor_id, randevu_tarihi))
        
        sayi = cursor.fetchone()[0]
        print(f"Bulunan izin sayısı: {sayi}")
        
        cursor.close()
        conn.close()
        return sayi == 0
    except Exception as e:
        print(f"Müsaitlik kontrolünde hata: {str(e)}")
        log_error(e)
        return False  # Hata durumunda güvenli tarafta kalalım

# Doktorun izinli günlerini getir
def doktor_izinli_gunleri_getir(doktor_id):
    try:
        conn = veritabani_baglanti()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT tarih::date 
            FROM doktor_musait_olmayan_gunler 
            WHERE doktor_id = %s
        """, (doktor_id,))
        izinli_gunler = [row[0] for row in cursor.fetchall()]
        cursor.close()
        conn.close()
        return izinli_gunler
    except Exception as e:
        print(f"İzinli günler getirilirken hata: {str(e)}")
        log_error(e)
        return []

# Seçilen tarihin izinli gün olup olmadığını kontrol et
def tarih_izinli_mi(event=None):
    try:
        doktor_adi = doktor_combobox.get()
        if doktor_adi:
            doktor_id = doktor_id_map.get(doktor_adi)
            if doktor_id:
                secilen_tarih = randevu_tarihi_secici.get_date()
                izinli_gunler = doktor_izinli_gunleri_getir(doktor_id)
                
                if secilen_tarih in izinli_gunler:
                    messagebox.showerror("Hata", "Bu tarih doktorun izinli olduğu bir gün. Lütfen başka bir tarih seçin.")
                    # Bir sonraki müsait güne geç
                    while secilen_tarih in izinli_gunler:
                        secilen_tarih += datetime.timedelta(days=1)
                    randevu_tarihi_secici.set_date(secilen_tarih)
    except Exception as e:
        print(f"Tarih kontrolünde hata: {str(e)}")
        log_error(e)

# Takvimi güncelle
def takvimi_guncelle(*args):
    try:
        doktor_adi = doktor_combobox.get()
        if doktor_adi:
            doktor_id = doktor_id_map.get(doktor_adi)
            if doktor_id:
                izinli_gunler = doktor_izinli_gunleri_getir(doktor_id)
                
                # İzinli günleri devre dışı bırak
                def izinli_gun_kontrolu(date):
                    # Hafta sonlarını ve izinli günleri devre dışı bırak
                    if date.weekday() in (5, 6):  # 5=Cumartesi, 6=Pazar
                        return False
                    return date.date() not in izinli_gunler

                randevu_tarihi_secici.configure(disabledforeground='red')
                randevu_tarihi_secici.configure(selectbackground='blue')
                randevu_tarihi_secici.configure(selectforeground='white')
                randevu_tarihi_secici.configure(validate='focusout', validatecommand=tarih_izinli_mi)
                
                # Takvime izinli gün kontrolü fonksiyonunu ekle
                randevu_tarihi_secici._calendar.configure(disableddates=izinli_gunler)
                randevu_tarihi_secici._calendar.configure(enabledates=izinli_gun_kontrolu)
                
    except Exception as e:
        print(f"Takvim güncellenirken hata: {str(e)}")
        log_error(e)

# Randevu ekleme
def randevu_ekle():
    tc = tc_entry.get()
    ad = ad_entry.get()
    soyad = soyad_entry.get()
    dogum = dogum_entry.get()
    telefon = telefon_entry.get()
    aciklama = aciklama_giris.get()
    randevu_tarihi = randevu_tarihi_secici.get()
    durum = durum_combobox.get()
    doktor_adi = doktor_combobox.get()

    if not all([tc, ad, soyad, dogum, telefon, aciklama, randevu_tarihi, durum, doktor_adi]):
        messagebox.showwarning("Eksik Bilgi", "Lütfen tüm alanları doldurun.")
        return

    try:
        doktor_id = doktor_id_map.get(doktor_adi)
        if not doktor_id:
            messagebox.showerror("Hata", "Doktor seçimi yapılmadı!")
            return

        # Son bir kez daha izin kontrolü yap
        secilen_tarih = datetime.strptime(randevu_tarihi, '%Y-%m-%d').date()
        izinli_gunler = doktor_izinli_gunleri_getir(doktor_id)
        
        if secilen_tarih in izinli_gunler:
            messagebox.showerror("Randevu Hatası", "Seçtiğiniz doktor bu tarihte izinli olduğu için randevu alamazsınız.")
            return

        hasta_id = hasta_ekle_veya_al(tc, ad, soyad, dogum, telefon)

        conn = veritabani_baglanti()
        cursor = conn.cursor()
        # Saat bilgisini ekle
        randevu_tarihi = f"{randevu_tarihi} 09:00"  # Varsayılan saat ekle
        cursor.execute("""
            INSERT INTO randevular (hasta_id, doktor_id, randevu_tarihi, durum)
            VALUES (%s, %s, %s, %s)
        """, (hasta_id, doktor_id, randevu_tarihi, durum))
        conn.commit()
        cursor.close()
        conn.close()

        messagebox.showinfo("Başarılı", "Randevu başarıyla eklendi.")
        alanlari_temizle()
        randevulari_yukle()

    except Exception as e:
        log_error(e)
        messagebox.showerror("Veritabanı Hatası", str(e))

# Randevu listeleme
def randevulari_yukle():
    try:
        conn = veritabani_baglanti()
        cursor = conn.cursor()
        for satir in tablo.get_children():
            tablo.delete(satir)
        cursor.execute("""
            SELECT r.id, h.ad || ' ' || h.soyad, d.ad || ' ' || d.soyad, r.randevu_tarihi, r.durum
            FROM randevular r
            JOIN hastalar h ON r.hasta_id = h.id
            JOIN doktorlar d ON r.doktor_id = d.id
            ORDER BY r.randevu_tarihi
        """)
        for row in cursor.fetchall():
            tablo.insert('', 'end', values=row)
        cursor.close()
        conn.close()
    except Exception as e:
        log_error(e)
        messagebox.showerror("Veri Yükleme Hatası", str(e))

# Randevu silme
def randevu_sil():
    secilen = tablo.selection()
    if not secilen:
        messagebox.showwarning("Seçim Hatası", "Lütfen silmek için bir randevu seçin.")
        return
    randevu_id = tablo.item(secilen)['values'][0]
    try:
        conn = veritabani_baglanti()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM randevular WHERE id = %s", (randevu_id,))
        conn.commit()
        cursor.close()
        conn.close()
        messagebox.showinfo("Başarılı", "Randevu silindi.")
        randevulari_yukle()
    except Exception as e:
        log_error(e)
        messagebox.showerror("Silme Hatası", str(e))

# Alanları temizle
def alanlari_temizle():
    for entry in [tc_entry, ad_entry, soyad_entry, dogum_entry, telefon_entry,
                  aciklama_giris]:
        entry.delete(0, tk.END)
    durum_combobox.set("Planlandı")
    doktor_combobox.set('')

# Giriş ekranı
def giris_ekrani():
    giris_pencere = tk.Tk()
    giris_pencere.title("MHRS Giriş")
    giris_pencere.geometry("800x600")
    giris_pencere.resizable(False, False)

    # Arka plan görseli
    try:
        bg_image = Image.open("login-bg.png")  # Kullanıcıdan gelen görsel
        bg_image = bg_image.resize((800, 600), Image.Resampling.LANCZOS)
        bg_photo = ImageTk.PhotoImage(bg_image)
        
        bg_label = tk.Label(giris_pencere, image=bg_photo)
        bg_label.place(x=0, y=0, relwidth=1, relheight=1)
        bg_label.image = bg_photo  # Referansı koru
    except Exception as e:
        print(f"Görsel yüklenirken hata: {str(e)}")
        giris_pencere.configure(bg='#fdf6e3')  # Görsele uygun açık arka plan

    # Giriş formu çerçevesi - yarı saydam beyaz arka plan
    giris_frame = tk.Frame(giris_pencere, bg='white', bd=2, relief='solid')
    giris_frame.place(relx=0.5, rely=0.5, anchor='center', width=400, height=300)

    # Başlık
    baslik_label = tk.Label(giris_frame, text="MHRS Giriş", font=('Helvetica', 20, 'bold'), bg='white')
    baslik_label.pack(pady=20)

    # Kullanıcı adı
    kullanici_frame = tk.Frame(giris_frame, bg='white')
    kullanici_frame.pack(fill='x', padx=40, pady=5)
    tk.Label(kullanici_frame, text="Kullanıcı Adı:", bg='white').pack(side='left')
    kullanici_entry = tk.Entry(kullanici_frame)
    kullanici_entry.pack(side='right', expand=True, fill='x', padx=(10,0))

    # Şifre
    sifre_frame = tk.Frame(giris_frame, bg='white')
    sifre_frame.pack(fill='x', padx=40, pady=5)
    tk.Label(sifre_frame, text="Şifre:", bg='white').pack(side='left')
    sifre_entry = tk.Entry(sifre_frame, show="*")
    sifre_entry.pack(side='right', expand=True, fill='x', padx=(10,0))

    # Giriş butonu - MHRS mavi rengi
    giris_buton = tk.Button(giris_frame, text="Giriş Yap", 
                           command=lambda: giris_kontrol(giris_pencere, kullanici_entry.get(), sifre_entry.get()),
                           bg='#1e3d59', fg='white', font=('Helvetica', 10, 'bold'),
                           width=20, height=2)
    giris_buton.pack(pady=20)

    # Hata mesajı için etiket
    hata_label = tk.Label(giris_frame, text="", fg='red', bg='white')
    hata_label.pack(pady=5)

    def giris_kontrol(pencere, kullanici, sifre):
        if kullanici == "admin" and sifre == "admin":
            pencere.destroy()
            ana_ekran()
        else:
            hata_label.config(text="Hatalı kullanıcı adı veya şifre!")

    giris_pencere.mainloop()

# -------------------- ARAYÜZ --------------------

pencere = tk.Tk()
pencere.title("MHRS Randevu Sistemi")
pencere.geometry("800x650")

form = ttk.Frame(pencere, padding="10")
form.grid(row=0, column=0, sticky=(tk.W, tk.E))

# Hasta bilgileri
ttk.Label(form, text="TC Kimlik No").grid(row=0, column=0, padx=5, pady=5, sticky=tk.W)
tc_entry = ttk.Entry(form)
tc_entry.grid(row=0, column=1, padx=5, pady=5)

ttk.Label(form, text="Ad").grid(row=1, column=0, padx=5, pady=5, sticky=tk.W)
ad_entry = ttk.Entry(form)
ad_entry.grid(row=1, column=1, padx=5, pady=5)

ttk.Label(form, text="Soyad").grid(row=2, column=0, padx=5, pady=5, sticky=tk.W)
soyad_entry = ttk.Entry(form)
soyad_entry.grid(row=2, column=1, padx=5, pady=5)

ttk.Label(form, text="Doğum Tarihi (YYYY-AA-GG)").grid(row=3, column=0, padx=5, pady=5, sticky=tk.W)
dogum_entry = ttk.Entry(form)
dogum_entry.grid(row=3, column=1, padx=5, pady=5)

ttk.Label(form, text="Telefon").grid(row=4, column=0, padx=5, pady=5, sticky=tk.W)
telefon_entry = ttk.Entry(form)
telefon_entry.grid(row=4, column=1, padx=5, pady=5)

# Hastane, bölüm, doktor
ttk.Label(form, text="Hastane").grid(row=5, column=0, padx=5, pady=5, sticky=tk.W)
hastane_combobox = ttk.Combobox(form, state="readonly")
hastane_combobox.grid(row=5, column=1, padx=5, pady=5)

ttk.Label(form, text="Bölüm").grid(row=6, column=0, padx=5, pady=5, sticky=tk.W)
bolum_combobox = ttk.Combobox(form, state="readonly")
bolum_combobox.grid(row=6, column=1, padx=5, pady=5)

ttk.Label(form, text="Doktor").grid(row=7, column=0, padx=5, pady=5, sticky=tk.W)
doktor_combobox = ttk.Combobox(form, state="readonly")
doktor_combobox.grid(row=7, column=1, padx=5, pady=5)

# Randevu bilgileri
ttk.Label(form, text="Açıklama").grid(row=8, column=0, padx=5, pady=5, sticky=tk.W)
aciklama_giris = ttk.Entry(form)
aciklama_giris.grid(row=8, column=1, padx=5, pady=5)

# Yeni takvim seçici ekle
ttk.Label(form, text="Randevu Tarihi").grid(row=9, column=0, padx=5, pady=5, sticky=tk.W)
randevu_tarihi_secici = DateEntry(form, width=20, background='darkblue',
                                 foreground='white', borderwidth=2,
                                 date_pattern='yyyy-mm-dd',
                                 mindate=datetime.now())
randevu_tarihi_secici.grid(row=9, column=1, padx=5, pady=5)
randevu_tarihi_secici.bind("<<DateEntrySelected>>", tarih_izinli_mi)

ttk.Label(form, text="Durum").grid(row=10, column=0, padx=5, pady=5, sticky=tk.W)
durum_combobox = ttk.Combobox(form, values=["Planlandı", "Tamamlandı", "İptal Edildi"])
durum_combobox.set("Planlandı")
durum_combobox.grid(row=10, column=1, padx=5, pady=5)

# Butonlar
ttk.Button(form, text="Randevu Ekle", command=randevu_ekle).grid(row=11, column=0, columnspan=2, pady=10)
ttk.Button(form, text="Seçili Randevuyu Sil", command=randevu_sil).grid(row=12, column=0, columnspan=2, pady=5)

# Listeleme tablosu
sutunlar = ("ID", "Hasta", "Doktor", "Randevu Tarihi", "Durum")
tablo = ttk.Treeview(pencere, columns=sutunlar, show="headings", height=10)
tablo.grid(row=1, column=0, padx=10, pady=10)
for s in sutunlar:
    tablo.heading(s, text=s)

# Verileri eşlemek için sözlükler
hastane_id_map = {}
bolum_id_map = {}
doktor_id_map = {}

# Comboboxları doldur
hastaneler = hastaneleri_getir()
hastane_combobox['values'] = [h[1] for h in hastaneler]
for h in hastaneler:
    hastane_id_map[h[1]] = h[0]

bolumler = bolumleri_getir()
bolum_combobox['values'] = [b[1] for b in bolumler]
for b in bolumler:
    bolum_id_map[b[1]] = b[0]

hastane_combobox.bind("<<ComboboxSelected>>", doktor_secimi_guncelle)
bolum_combobox.bind("<<ComboboxSelected>>", doktor_secimi_guncelle)

# Doktor seçildiğinde takvimi güncelle
doktor_combobox.bind("<<ComboboxSelected>>", takvimi_guncelle)

# Başlangıçta randevuları yükle
randevulari_yukle()
pencere.mainloop()

if __name__ == "__main__":
    giris_ekrani()