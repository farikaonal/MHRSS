from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from functools import wraps
import psycopg2
from psycopg2.extras import DictCursor
import os
from datetime import date
import sys
from importlib import reload
import smtplib
import random
from email.mime.text import MIMEText

# UTF-8 encoding ayarları
reload(sys)

app = Flask(__name__)
app.config['JSON_AS_ASCII'] = False
app.secret_key = 'gizli_anahtar_buraya'  # Güvenlik için değiştirin

def veritabani_baglantisi():
    try:
        conn = psycopg2.connect(
            dbname="mhrs yeni",
            user="postgres",
            password="farika1907",
            host="localhost",
            port="5432",
            client_encoding='UTF8',
            options=f"-c search_path=public -c client_encoding=UTF8"
        )
        return conn
    except Exception as e:
        print(f"Veritabanı bağlantı hatası: {str(e)}")
        raise

def giris_gerekli(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'kullanici_id' not in session:
            return redirect(url_for('giris'))
        return f(*args, **kwargs)
    return decorated_function

def admin_gerekli(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'kullanici_tipi' not in session or session['kullanici_tipi'] != 'admin':
            flash('Bu sayfaya erişim yetkiniz yok.')
            return redirect(url_for('giris'))
        return f(*args, **kwargs)
    return decorated_function

def hastane_gerekli(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'kullanici_tipi' not in session or session['kullanici_tipi'] != 'hastane':
            flash('Bu sayfaya erişim yetkiniz yok.')
            return redirect(url_for('giris'))
        return f(*args, **kwargs)
    return decorated_function

@app.route('/')
def ana_sayfa():
    return redirect(url_for('giris'))

@app.route('/giris', methods=['GET', 'POST'])
def giris():
    if request.method == 'POST':
        kullanici_adi = request.form['kullanici_adi']
        sifre = request.form['sifre']
        kullanici_tipi = request.form.get('kullanici_tipi', 'hasta')
        
        db = veritabani_baglantisi()
        cursor = db.cursor()
        
        if kullanici_tipi == 'hasta':
            cursor.execute('SELECT * FROM hastalar WHERE kullanici_adi = %s', (kullanici_adi,))
            kullanici = cursor.fetchone()
            if kullanici:
                session['kullanici_id'] = kullanici[0]
                session['kullanici_tipi'] = 'hasta'
                return redirect(url_for('hasta_panel'))
        
        elif kullanici_tipi == 'doktor':
            cursor.execute('SELECT * FROM doktorlar WHERE kullanici_adi = %s', (kullanici_adi,))
            kullanici = cursor.fetchone()
            if kullanici:
                session['kullanici_id'] = kullanici[0]
                session['kullanici_tipi'] = 'doktor'
                return redirect(url_for('doktor_panel'))
        
        elif kullanici_tipi == 'hastane':
            cursor.execute('SELECT * FROM hastaneler WHERE hastane_kodu = %s', (kullanici_adi,))
            kullanici = cursor.fetchone()
            if kullanici:
                session['kullanici_id'] = kullanici[0]
                session['kullanici_tipi'] = 'hastane'
                return redirect(url_for('hastane_panel'))
        
        db.close()
        flash('Geçersiz kullanıcı adı')
    
    return render_template('login.html')

@app.route('/hasta-panel')
@giris_gerekli
def hasta_panel():
    if session.get('kullanici_tipi') != 'hasta':
        return redirect(url_for('giris'))
    
    db = veritabani_baglantisi()
    cursor = db.cursor()
    
    # Hastanın randevularını getir
    cursor.execute("""
        SELECT r.id, r.tarih, r.saat, 
               d.ad || ' ' || d.soyad as doktor, 
               b.ad as bolum, 
               r.durum
        FROM randevular r
        JOIN doktorlar d ON r.doktor_id = d.id
        JOIN bolumler b ON d.bolum_id = b.id
        WHERE r.hasta_id = %s
        ORDER BY r.tarih DESC, r.saat DESC
    """, (session['kullanici_id'],))
    
    randevular = [dict(zip(['id', 'tarih', 'saat', 'doktor', 'bolum', 'durum'], row)) 
                  for row in cursor.fetchall()]
    
    db.close()
    return render_template('hasta_panel.html', randevular=randevular)

@app.route('/doktor-panel')
@giris_gerekli
def doktor_panel():
    if session.get('kullanici_tipi') != 'doktor':
        return redirect(url_for('giris'))
    
    db = veritabani_baglantisi()
    cursor = db.cursor()
    
    # Doktorun randevularını getir ve tarihe göre durumu güncelle
    cursor.execute("""
        SELECT r.id, r.tarih, r.saat, h.ad || ' ' || h.soyad as hasta, 
            CASE 
                WHEN r.tarih > CURRENT_DATE THEN 'Planlandı'
                WHEN r.tarih = CURRENT_DATE AND r.saat > CURRENT_TIME THEN 'Planlandı'
                WHEN r.durum = 'İptal Edildi' THEN 'İptal Edildi'
                WHEN r.durum = 'Tamamlandı' THEN 'Tamamlandı'
                ELSE 'Bekleyen'
            END as durum
        FROM randevular r
        JOIN hastalar h ON r.hasta_id = h.id
        WHERE r.doktor_id = %s
        ORDER BY r.tarih DESC, r.saat DESC
    """, (session['kullanici_id'],))
    
    randevular = [dict(zip(['id', 'tarih', 'saat', 'hasta', 'durum'], row)) 
                  for row in cursor.fetchall()]
    
    db.close()
    return render_template('doktor_panel.html', randevular=randevular)

@app.route('/randevu-al', methods=['GET', 'POST'])
@giris_gerekli
def randevu_al():
    if not session.get('kullanici_id') or not session.get('kullanici_tipi'):
        flash('Lütfen önce giriş yapınız.')
        return redirect(url_for('giris'))
    
    if session.get('kullanici_tipi') != 'hasta':
        flash('Bu sayfaya sadece hastalar erişebilir.')
        return redirect(url_for('giris'))
    
    db = veritabani_baglantisi()
    cursor = db.cursor()
    
    if request.method == 'POST':
        doktor_id = request.form['doktor_id']
        tarih = request.form['tarih']
        saat = request.form['saat']
        
        # Seçilen tarihin hafta içi olup olmadığını kontrol et
        from datetime import datetime
        secilen_tarih = datetime.strptime(tarih, '%Y-%m-%d')
        if secilen_tarih.weekday() >= 5:  # 5=Cumartesi, 6=Pazar
            flash('Hafta sonu randevu alınamaz. Lütfen hafta içi bir gün seçin.')
            return redirect(url_for('randevu_al'))
            
        # Doktorun müsait olmayan günlerini kontrol et
        cursor.execute("""
            SELECT COUNT(*) 
            FROM doktor_musait_olmayan_gunler 
            WHERE doktor_id = %s AND tarih = %s
        """, (doktor_id, tarih))
        
        if cursor.fetchone()[0] > 0:
            flash('Seçtiğiniz tarihte doktor müsait değil. Lütfen başka bir tarih seçin.')
            return redirect(url_for('randevu_al'))
        
        # Hastanın aynı tarih ve saatte başka randevusu var mı kontrol et
        cursor.execute("""
            SELECT COUNT(*) FROM randevular
            WHERE hasta_id = %s AND tarih = %s AND saat = %s AND durum NOT IN ('İptal Edildi', 'Tamamlandı')
        """, (session['kullanici_id'], tarih, saat))
        if cursor.fetchone()[0] > 0:
            flash('Aynı tarih ve saatte başka bir randevunuz var!')
            return redirect(url_for('randevu_al'))
        
        try:
            cursor.execute("""
                INSERT INTO randevular (hasta_id, doktor_id, tarih, saat, durum)
                VALUES (%s, %s, %s, %s, 'Planlandı')
            """, (session['kullanici_id'], doktor_id, tarih, saat))
            
            db.commit()
            flash('Randevunuz başarıyla oluşturuldu.')
            return redirect(url_for('hasta_panel'))
        except Exception as e:
            flash('Randevu oluşturulurken bir hata oluştu.')
    
    # Şehirleri getir
    cursor.execute("SELECT id, ad FROM sehirler ORDER BY ad")
    sehirler = [dict(zip(['id', 'ad'], row)) for row in cursor.fetchall()]
    
    db.close()
    return render_template('randevu_al.html', sehirler=sehirler, today=date.today().isoformat())

@app.route('/api/hastaneler/<int:sehir_id>')
def get_hastaneler(sehir_id):
    print(f"Hastaneler isteniyor, şehir_id: {sehir_id}") # Debug log
    db = veritabani_baglantisi()
    cursor = db.cursor()
    
    cursor.execute("SELECT id, ad FROM hastaneler WHERE sehir_id = %s ORDER BY ad", (sehir_id,))
    hastaneler = [dict(zip(['id', 'ad'], row)) for row in cursor.fetchall()]
    
    print(f"Bulunan hastaneler: {hastaneler}") # Debug log
    db.close()
    return jsonify(hastaneler)

@app.route('/api/bolumler/<int:hastane_id>')
def get_bolumler(hastane_id):
    print(f"Bölümler isteniyor, hastane_id: {hastane_id}") # Debug log
    db = veritabani_baglantisi()
    cursor = db.cursor()
    
    cursor.execute("""
        SELECT b.id, b.ad 
        FROM bolumler b
        JOIN hastane_bolumler hb ON b.id = hb.bolum_id
        WHERE hb.hastane_id = %s
        ORDER BY b.ad
    """, (hastane_id,))
    bolumler = [dict(zip(['id', 'ad'], row)) for row in cursor.fetchall()]
    
    print(f"Bulunan bölümler: {bolumler}") # Debug log
    db.close()
    return jsonify(bolumler)

@app.route('/api/doktorlar/<int:hastane_id>/<int:bolum_id>')
def get_doktorlar(hastane_id, bolum_id):
    db = veritabani_baglantisi()
    cursor = db.cursor()
    
    cursor.execute("""
        SELECT id, ad || ' ' || soyad as ad_soyad
        FROM doktorlar 
        WHERE hastane_id = %s AND bolum_id = %s
        ORDER BY ad, soyad
    """, (hastane_id, bolum_id))
    doktorlar = [dict(zip(['id', 'ad'], row)) for row in cursor.fetchall()]
    
    db.close()
    return jsonify(doktorlar)

@app.route('/randevu-iptal/<int:randevu_id>')
@giris_gerekli
def randevu_iptal(randevu_id):
    db = veritabani_baglantisi()
    cursor = db.cursor()
    
    # Randevunun sahibini kontrol et
    if session['kullanici_tipi'] == 'hasta':
        cursor.execute("SELECT hasta_id FROM randevular WHERE id = %s", (randevu_id,))
        if cursor.fetchone()[0] != session['kullanici_id']:
            db.close()
            return jsonify({'success': False, 'message': 'Yetkisiz işlem'}), 403
    elif session['kullanici_tipi'] == 'doktor':
        cursor.execute("SELECT doktor_id FROM randevular WHERE id = %s", (randevu_id,))
        if cursor.fetchone()[0] != session['kullanici_id']:
            db.close()
            return jsonify({'success': False, 'message': 'Yetkisiz işlem'}), 403
    
    # Randevuyu iptal et
    try:
        cursor.execute("UPDATE randevular SET durum = 'İptal Edildi' WHERE id = %s", (randevu_id,))
        db.commit()
        db.close()
        return jsonify({'success': True, 'message': 'Randevu başarıyla iptal edildi'})
    except Exception as e:
        db.close()
        return jsonify({'success': False, 'message': 'Bir hata oluştu'}), 500

@app.route('/randevu-tamamla/<int:randevu_id>')
@giris_gerekli
def randevu_tamamla(randevu_id):
    if session.get('kullanici_tipi') != 'doktor':
        return redirect(url_for('giris'))
    
    db = veritabani_baglantisi()
    cursor = db.cursor()
    
    # Randevunun bu doktora ait olduğunu kontrol et
    cursor.execute("SELECT doktor_id FROM randevular WHERE id = %s", (randevu_id,))
    if cursor.fetchone()[0] != session['kullanici_id']:
        db.close()
        return redirect(url_for('doktor_panel'))
    
    # Randevuyu tamamla
    cursor.execute("UPDATE randevular SET durum = 'Tamamlandı' WHERE id = %s", (randevu_id,))
    db.commit()
    db.close()
    
    flash('Randevu başarıyla tamamlandı.')
    return redirect(url_for('doktor_panel'))

@app.route('/cikis')
def cikis():
    session.clear()
    return redirect(url_for('giris'))

@app.route('/kayit', methods=['GET', 'POST'])
def kayit():
    if request.method == 'POST':
        ad = request.form['ad']
        soyad = request.form['soyad']
        dogum_tarihi = request.form['dogum_tarihi']
        cinsiyet = request.form['cinsiyet']
        email = request.form['email']
        kullanici_adi = request.form['kullanici_adi']
        sifre = request.form['sifre']

        try:
            conn = veritabani_baglantisi()
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO hastalar (ad, soyad, dogum_tarihi, cinsiyet, email, kullanici_adi, sifre)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            """, (ad, soyad, dogum_tarihi, cinsiyet, email, kullanici_adi, sifre))
            conn.commit()
            cursor.close()
            conn.close()
            flash('Kayıt başarıyla oluşturuldu. Lütfen giriş yapın.', 'success')
            return redirect(url_for('giris'))
        except Exception as e:
            flash(f'Kayıt oluşturulurken bir hata oluştu: {str(e)}', 'error')
            return render_template('kayit.html', today=date.today().isoformat())
    return render_template('kayit.html', today=date.today().isoformat())

@app.route('/panel', methods=['GET', 'POST'])
def panel():
    conn = veritabani_baglantisi()
    cursor = conn.cursor()

    cursor.execute("SELECT id, ad FROM sehirler")
    sehirler = cursor.fetchall()

    cursor.execute("SELECT id, ad FROM bolumler")
    bolumler = cursor.fetchall()

    secilen_sehir_id = request.form.get('sehir_id')
    secilen_bolum_id = request.form.get('bolum_id')
    secilen_hastane_id = request.form.get('hastane_id')
    secilen_doktor_id = request.form.get('doktor_id')
    tarih = request.form.get('tarih')
    durum = request.form.get('durum', 'Planlandı')

    hastaneler = []
    doktorlar = []

    if secilen_sehir_id:
        cursor.execute("SELECT id, ad FROM hastaneler WHERE sehir_id = %s", (secilen_sehir_id,))
        hastaneler = cursor.fetchall()

    if secilen_bolum_id:
        cursor.execute("SELECT id, ad FROM doktorlar WHERE bolum_id = %s", (secilen_bolum_id,))
        doktorlar = cursor.fetchall()

    if request.method == 'POST' and 'randevu_kaydet' in request.form:
        kullanici_adi = session.get('kullanici_adi')
        cursor.execute("SELECT id FROM hastalar WHERE kullanici_adi = %s", (kullanici_adi,))
        hasta = cursor.fetchone()

        if hasta and secilen_hastane_id and secilen_doktor_id and tarih:
            hasta_id = hasta[0]
            cursor.execute("""
                INSERT INTO randevular (hasta_id, hastane_id, doktor_id, randevu_tarihi, durum)
                VALUES (%s, %s, %s, %s, %s) RETURNING id
            """, (hasta_id, secilen_hastane_id, secilen_doktor_id, tarih, durum))
            randevu_id = cursor.fetchone()[0]
            session['son_randevu_id'] = randevu_id
            conn.commit()
            flash("Randevu başarıyla kaydedildi.")

    cursor.close()
    conn.close()

    return render_template(
        'dashboard.html',
        sehirler=sehirler,
        bolumler=bolumler,
        hastaneler=hastaneler,
        doktorlar=doktorlar,
        secilen_sehir_id=secilen_sehir_id,
        secilen_bolum_id=secilen_bolum_id,
        secilen_hastane_id=secilen_hastane_id,
        secilen_doktor_id=secilen_doktor_id,
        tarih=tarih
    )

@app.route('/randevu')
def randevu():
    randevu_id = session.get('son_randevu_id')
    if not randevu_id:
        return redirect(url_for('panel'))

    conn = veritabani_baglantisi()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT r.id, h.ad, d.ad, r.randevu_tarihi, r.durum
        FROM randevular r
        JOIN hastaneler h ON r.hastane_id = h.id
        JOIN doktorlar d ON r.doktor_id = d.id
        WHERE r.id = %s
    """, (randevu_id,))
    randevu = cursor.fetchone()
    cursor.close()
    conn.close()

    return render_template('randevu_bilgi.html', randevu=randevu)

@app.route('/sifremi-unuttum', methods=['GET', 'POST'])
def sifremi_unuttum():
    if request.method == 'POST':
        step = request.form.get('step', 'email')
        if step == 'email':
            email = request.form['email']
            # Kullanıcı var mı kontrol et
            db = veritabani_baglantisi()
            cursor = db.cursor()
            cursor.execute("SELECT id FROM hastalar WHERE email = %s", (email,))
            hasta = cursor.fetchone()
            cursor.execute("SELECT id FROM doktorlar WHERE email = %s", (email,))
            doktor = cursor.fetchone()
            db.close()
            if not hasta and not doktor:
                flash('Girdiğiniz e-posta adresi ile eşleşen kullanıcı bulunamadı!')
                return render_template('sifremi_unuttum.html', step='email')
            # Kod üret ve gönder
            kod = str(random.randint(100000, 999999))
            session['sifre_kod'] = kod
            session['sifre_email'] = email
            # E-posta gönder
            try:
                msg = MIMEText(f"Şifre yenileme kodunuz: {kod}")
                msg['Subject'] = 'MHRS Şifre Yenileme Kodu'
                msg['From'] = 'farika1907@mail.com'
                msg['To'] = email
                with smtplib.SMTP_SSL('smtp.gmail.com', 465) as server:
                    server.login('farika1907@gmail.com', 'yskzrntmwojbzfon')
                    server.send_message(msg)
                flash('E-posta adresinize doğrulama kodu gönderildi.')
            except Exception as e:
                flash('Kod gönderilemedi: ' + str(e))
                return render_template('sifremi_unuttum.html', step='email')
            return render_template('sifremi_unuttum.html', step='kod')
        elif step == 'kod':
            kod = request.form['kod']
            yeni_sifre = request.form['yeni_sifre']
            yeni_sifre_tekrar = request.form['yeni_sifre_tekrar']
            if yeni_sifre != yeni_sifre_tekrar:
                flash('Şifreler eşleşmiyor!')
                return render_template('sifremi_unuttum.html', step='kod')
            if kod != session.get('sifre_kod'):
                flash('Doğrulama kodu hatalı!')
                return render_template('sifremi_unuttum.html', step='kod')
            email = session.get('sifre_email')
            db = veritabani_baglantisi()
            cursor = db.cursor()
            cursor.execute("SELECT id FROM hastalar WHERE email = %s", (email,))
            hasta = cursor.fetchone()
            if hasta:
                cursor.execute("UPDATE hastalar SET sifre = %s WHERE id = %s", (yeni_sifre, hasta[0]))
                db.commit()
                db.close()
                session.pop('sifre_kod', None)
                session.pop('sifre_email', None)
                flash('Şifreniz başarıyla güncellendi!')
                return redirect(url_for('giris'))
            cursor.execute("SELECT id FROM doktorlar WHERE email = %s", (email,))
            doktor = cursor.fetchone()
            if doktor:
                cursor.execute("UPDATE doktorlar SET sifre = %s WHERE id = %s", (yeni_sifre, doktor[0]))
                db.commit()
                db.close()
                session.pop('sifre_kod', None)
                session.pop('sifre_email', None)
                flash('Şifreniz başarıyla güncellendi!')
                return redirect(url_for('giris'))
            db.close()
            flash('Kullanıcı bulunamadı!')
            return render_template('sifremi_unuttum.html', step='email')
    return render_template('sifremi_unuttum.html', step='email')

@app.route('/doktor-takvim')
@giris_gerekli
def doktor_takvim():
    if session.get('kullanici_tipi') != 'doktor':
        return redirect(url_for('giris'))
    
    db = veritabani_baglantisi()
    cursor = db.cursor()
    
    # Doktorun müsait olmadığı günleri getir
    cursor.execute("""
        SELECT tarih, aciklama 
        FROM doktor_musait_olmayan_gunler 
        WHERE doktor_id = %s 
        ORDER BY tarih
    """, (session['kullanici_id'],))
    
    musait_olmayan_gunler = [dict(zip(['tarih', 'aciklama'], row)) for row in cursor.fetchall()]
    db.close()
    
    return render_template('doktor_takvim.html', musait_olmayan_gunler=musait_olmayan_gunler)

@app.route('/musait-olmayan-gun-ekle', methods=['POST'])
@giris_gerekli
def musait_olmayan_gun_ekle():
    if session.get('kullanici_tipi') != 'doktor':
        return jsonify({'success': False, 'message': 'Yetkisiz işlem'}), 403
    
    tarih = request.form.get('tarih')
    aciklama = request.form.get('aciklama', '')
    
    db = veritabani_baglantisi()
    cursor = db.cursor()
    
    try:
        # Aynı güne başka randevu var mı kontrol et
        cursor.execute("""
            SELECT COUNT(*) FROM randevular 
            WHERE doktor_id = %s AND tarih = %s AND durum NOT IN ('İptal Edildi', 'Tamamlandı')
        """, (session['kullanici_id'], tarih))
        
        randevu_sayisi = cursor.fetchone()[0]
        if randevu_sayisi > 0:
            return jsonify({
                'success': False, 
                'message': 'Bu tarihte aktif randevularınız bulunmaktadır. Önce randevuları iptal ediniz.'
            }), 400
        
        # Müsait olmayan günü ekle
        cursor.execute("""
            INSERT INTO doktor_musait_olmayan_gunler (doktor_id, tarih, aciklama)
            VALUES (%s, %s, %s)
            ON CONFLICT (doktor_id, tarih) DO UPDATE 
            SET aciklama = EXCLUDED.aciklama
        """, (session['kullanici_id'], tarih, aciklama))
        
        db.commit()
        return jsonify({'success': True, 'message': 'Müsait olmayan gün başarıyla eklendi'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500
    finally:
        db.close()

@app.route('/musait-olmayan-gun-sil', methods=['POST'])
@giris_gerekli
def musait_olmayan_gun_sil():
    if session.get('kullanici_tipi') != 'doktor':
        return jsonify({'success': False, 'message': 'Yetkisiz işlem'}), 403
    
    tarih = request.form.get('tarih')
    
    db = veritabani_baglantisi()
    cursor = db.cursor()
    
    try:
        cursor.execute("""
            DELETE FROM doktor_musait_olmayan_gunler 
            WHERE doktor_id = %s AND tarih = %s
        """, (session['kullanici_id'], tarih))
        
        db.commit()
        return jsonify({'success': True, 'message': 'Müsait olmayan gün başarıyla silindi'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500
    finally:
        db.close()

@app.route('/api/musait-olmayan-gunler/<int:doktor_id>')
def get_musait_olmayan_gunler(doktor_id):
    db = veritabani_baglantisi()
    cursor = db.cursor()
    
    cursor.execute("""
        SELECT tarih::text 
        FROM doktor_musait_olmayan_gunler 
        WHERE doktor_id = %s
    """, (doktor_id,))
    
    musait_olmayan_gunler = [row[0] for row in cursor.fetchall()]
    db.close()
    
    return jsonify(musait_olmayan_gunler)

@app.route('/admin')
@admin_gerekli
def admin_panel():
    db = veritabani_baglantisi()
    cursor = db.cursor()
    
    # İstatistikleri getir
    cursor.execute("SELECT COUNT(*) FROM doktorlar")
    doktor_sayisi = cursor.fetchone()[0]
    
    cursor.execute("SELECT COUNT(*) FROM hastalar")
    hasta_sayisi = cursor.fetchone()[0]
    
    cursor.execute("SELECT COUNT(*) FROM hastaneler")
    hastane_sayisi = cursor.fetchone()[0]
    
    cursor.execute("SELECT COUNT(*) FROM randevular WHERE tarih = CURRENT_DATE")
    bugun_randevu_sayisi = cursor.fetchone()[0]
    
    # Doktorları getir
    cursor.execute("""
        SELECT d.id, d.ad, d.soyad, b.ad as bolum, h.ad as hastane
        FROM doktorlar d
        JOIN bolumler b ON d.bolum_id = b.id
        JOIN hastaneler h ON d.hastane_id = h.id
        ORDER BY d.ad, d.soyad
    """)
    doktorlar = [dict(zip(['id', 'ad', 'soyad', 'bolum', 'hastane'], row)) 
                 for row in cursor.fetchall()]
    
    # Hastaneleri getir
    cursor.execute("""
        SELECT h.id, h.ad, s.ad as sehir
        FROM hastaneler h
        JOIN sehirler s ON h.sehir_id = s.id
        ORDER BY s.ad, h.ad
    """)
    hastaneler = [dict(zip(['id', 'ad', 'sehir'], row)) 
                  for row in cursor.fetchall()]
    
    # Bölümleri getir
    cursor.execute("SELECT id, ad FROM bolumler ORDER BY ad")
    bolumler = [dict(zip(['id', 'ad'], row)) for row in cursor.fetchall()]
    
    db.close()
    
    return render_template('admin_panel.html',
                          doktor_sayisi=doktor_sayisi,
                          hasta_sayisi=hasta_sayisi,
                          hastane_sayisi=hastane_sayisi,
                          bugun_randevu_sayisi=bugun_randevu_sayisi,
                          doktorlar=doktorlar,
                          hastaneler=hastaneler,
                          bolumler=bolumler)

@app.route('/admin/doktor-ekle', methods=['POST'])
@admin_gerekli
def admin_doktor_ekle():
    try:
        ad = request.form['ad']
        soyad = request.form['soyad']
        hastane_id = request.form['hastane_id']
        bolum_id = request.form['bolum_id']
        
        db = veritabani_baglantisi()
        cursor = db.cursor()
        
        # Kullanıcı adı ve şifre oluştur
        kullanici_adi = f"{ad.lower()}.{soyad.lower()}"
        sifre = "123456"  # Varsayılan şifre
        
        cursor.execute("""
            INSERT INTO doktorlar (ad, soyad, hastane_id, bolum_id, kullanici_adi, sifre)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (ad, soyad, hastane_id, bolum_id, kullanici_adi, sifre))
        
        db.commit()
        db.close()
        
        return jsonify({'success': True, 'message': 'Doktor başarıyla eklendi'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

@app.route('/admin/doktor-sil/<int:doktor_id>', methods=['POST'])
@admin_gerekli
def admin_doktor_sil(doktor_id):
    try:
        db = veritabani_baglantisi()
        cursor = db.cursor()
        
        # Doktorun aktif randevusu var mı kontrol et
        cursor.execute("""
            SELECT COUNT(*) FROM randevular 
            WHERE doktor_id = %s AND durum NOT IN ('İptal Edildi', 'Tamamlandı')
        """, (doktor_id,))
        
        if cursor.fetchone()[0] > 0:
            return jsonify({
                'success': False, 
                'message': 'Doktorun aktif randevuları var. Önce randevuları iptal edin.'
            })
        
        cursor.execute("DELETE FROM doktorlar WHERE id = %s", (doktor_id,))
        db.commit()
        db.close()
        
        return jsonify({'success': True, 'message': 'Doktor başarıyla silindi'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

@app.route('/hastane')
@hastane_gerekli
def hastane_panel():
    db = veritabani_baglantisi()
    cursor = db.cursor()
    
    hastane_id = session['kullanici_id']
    
    # Hastane bilgilerini getir
    cursor.execute("""
        SELECT id, ad, hastane_kodu, email, telefon, adres 
        FROM hastaneler 
        WHERE id = %s
    """, (hastane_id,))
    hastane = dict(zip(['id', 'ad', 'hastane_kodu', 'email', 'telefon', 'adres'], cursor.fetchone()))
    
    # Doktorları getir
    cursor.execute("""
        SELECT d.id, d.ad, d.soyad, b.ad as bolum, d.aktif, d.kullanici_adi, d.sifre
        FROM doktorlar d
        JOIN bolumler b ON d.bolum_id = b.id
        WHERE d.hastane_id = %s
        ORDER BY d.ad, d.soyad
    """, (hastane_id,))
    doktorlar = [dict(zip(['id', 'ad', 'soyad', 'bolum', 'aktif', 'kullanici_adi', 'sifre'], row)) 
                 for row in cursor.fetchall()]
    
    # Randevuları getir
    cursor.execute("""
        SELECT r.tarih, r.saat, 
               h.ad || ' ' || h.soyad as hasta,
               d.ad || ' ' || d.soyad as doktor,
               r.durum,
               CASE 
                   WHEN r.durum = 'İptal Edildi' THEN 'danger'
                   WHEN r.durum = 'Tamamlandı' THEN 'success'
                   WHEN r.durum = 'Bekleyen' THEN 'warning'
                   ELSE 'info'
               END as durum_renk
        FROM randevular r
        JOIN hastalar h ON r.hasta_id = h.id
        JOIN doktorlar d ON r.doktor_id = d.id
        WHERE d.hastane_id = %s
        ORDER BY r.tarih DESC, r.saat DESC
    """, (hastane_id,))
    randevular = [dict(zip(['tarih', 'saat', 'hasta', 'doktor', 'durum', 'durum_renk'], row)) 
                  for row in cursor.fetchall()]
    
    # Bölümleri ve doktor sayılarını getir
    cursor.execute("""
        SELECT b.id, b.ad, COUNT(d.id) as doktor_sayisi
        FROM bolumler b
        LEFT JOIN doktorlar d ON d.bolum_id = b.id AND d.hastane_id = %s
        GROUP BY b.id, b.ad
        ORDER BY b.ad
    """, (hastane_id,))
    bolumler = [dict(zip(['id', 'ad', 'doktor_sayisi'], row)) 
                for row in cursor.fetchall()]
    
    db.close()
    
    return render_template('hastane_panel.html',
                         hastane=hastane,
                         doktorlar=doktorlar,
                         randevular=randevular,
                         bolumler=bolumler)

@app.route('/hastane/doktor-ekle', methods=['POST'])
@hastane_gerekli
def hastane_doktor_ekle():
    try:
        ad = request.form['ad']
        soyad = request.form['soyad']
        bolum_id = request.form['bolum_id']
        email = request.form['email']
        
        db = veritabani_baglantisi()
        cursor = db.cursor()
        
        # Kullanıcı adı ve şifre oluştur
        kullanici_adi = f"{ad.lower()}.{soyad.lower()}"
        sifre = "123456"  # Varsayılan şifre
        
        cursor.execute("""
            INSERT INTO doktorlar (ad, soyad, hastane_id, bolum_id, email, kullanici_adi, sifre, aktif)
            VALUES (%s, %s, %s, %s, %s, %s, %s, true)
        """, (ad, soyad, session['kullanici_id'], bolum_id, email, kullanici_adi, sifre))
        
        db.commit()
        db.close()
        
        return jsonify({'success': True, 'message': 'Doktor başarıyla eklendi'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

@app.route('/hastane/doktor-sil/<int:doktor_id>', methods=['POST'])
@hastane_gerekli
def hastane_doktor_sil(doktor_id):
    try:
        db = veritabani_baglantisi()
        cursor = db.cursor()
        
        # Doktorun bu hastaneye ait olduğunu kontrol et
        cursor.execute("""
            SELECT COUNT(*) FROM doktorlar 
            WHERE id = %s AND hastane_id = %s
        """, (doktor_id, session['kullanici_id']))
        
        if cursor.fetchone()[0] == 0:
            return jsonify({
                'success': False, 
                'message': 'Bu doktor sizin hastanenize ait değil.'
            })
        
        # Doktorun aktif randevusu var mı kontrol et
        cursor.execute("""
            SELECT COUNT(*) FROM randevular 
            WHERE doktor_id = %s AND durum NOT IN ('İptal Edildi', 'Tamamlandı')
        """, (doktor_id,))
        
        if cursor.fetchone()[0] > 0:
            return jsonify({
                'success': False, 
                'message': 'Doktorun aktif randevuları var. Önce randevuları iptal edin.'
            })
        
        cursor.execute("DELETE FROM doktorlar WHERE id = %s", (doktor_id,))
        db.commit()
        db.close()
        
        return jsonify({'success': True, 'message': 'Doktor başarıyla silindi'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

@app.route('/hastane/sifre-degistir', methods=['POST'])
@hastane_gerekli
def hastane_sifre_degistir():
    mevcut_sifre = request.form['mevcut_sifre']
    yeni_sifre = request.form['yeni_sifre']
    
    db = veritabani_baglantisi()
    cursor = db.cursor()
    
    # Mevcut şifreyi kontrol et
    cursor.execute("""
        SELECT COUNT(*) FROM hastaneler 
        WHERE id = %s AND sifre = %s
    """, (session['kullanici_id'], mevcut_sifre))
    
    if cursor.fetchone()[0] == 0:
        db.close()
        return jsonify({
            'success': False,
            'message': 'Mevcut şifre yanlış!'
        })
    
    # Yeni şifreyi güncelle
    try:
        cursor.execute("""
            UPDATE hastaneler 
            SET sifre = %s 
            WHERE id = %s
        """, (yeni_sifre, session['kullanici_id']))
        
        db.commit()
        db.close()
        
        return jsonify({
            'success': True,
            'message': 'Şifreniz başarıyla güncellendi!'
        })
    except Exception as e:
        db.close()
        return jsonify({
            'success': False,
            'message': str(e)
        })

@app.route('/hastane/doktor/<int:doktor_id>')
@hastane_gerekli
def hastane_doktor_bilgi(doktor_id):
    db = veritabani_baglantisi()
    cursor = db.cursor()
    cursor.execute("""
        SELECT id, ad, soyad, bolum_id, email FROM doktorlar
        WHERE id = %s AND hastane_id = %s
    """, (doktor_id, session['kullanici_id']))
    row = cursor.fetchone()
    db.close()
    if row:
        doktor = dict(zip(['id', 'ad', 'soyad', 'bolum_id', 'email'], row))
        return jsonify({'success': True, 'doktor': doktor})
    else:
        return jsonify({'success': False, 'message': 'Doktor bulunamadı'})

@app.route('/hastane/doktor-duzenle/<int:doktor_id>', methods=['POST'])
@hastane_gerekli
def hastane_doktor_duzenle(doktor_id):
    ad = request.form.get('ad')
    soyad = request.form.get('soyad')
    bolum_id = request.form.get('bolum_id')
    email = request.form.get('email')
    db = veritabani_baglantisi()
    cursor = db.cursor()
    cursor.execute("""
        UPDATE doktorlar SET ad=%s, soyad=%s, bolum_id=%s, email=%s
        WHERE id=%s AND hastane_id=%s
    """, (ad, soyad, bolum_id, email, doktor_id, session['kullanici_id']))
    db.commit()
    db.close()
    return jsonify({'success': True, 'message': 'Doktor bilgileri güncellendi'})

@app.route('/doktor/sifre-degistir', methods=['POST'])
@giris_gerekli
def doktor_sifre_degistir():
    if session.get('kullanici_tipi') != 'doktor':
        return jsonify({'success': False, 'message': 'Yetkisiz işlem'}), 403
    mevcut_sifre = request.form['mevcut_sifre']
    yeni_sifre = request.form['yeni_sifre']
    db = veritabani_baglantisi()
    cursor = db.cursor()
    cursor.execute("SELECT sifre FROM doktorlar WHERE id = %s", (session['kullanici_id'],))
    mevcut = cursor.fetchone()
    if not mevcut or mevcut[0] != mevcut_sifre:
        db.close()
        return jsonify({'success': False, 'message': 'Mevcut şifre yanlış!'}), 400
    cursor.execute("UPDATE doktorlar SET sifre = %s WHERE id = %s", (yeni_sifre, session['kullanici_id']))
    db.commit()
    db.close()
    return jsonify({'success': True, 'message': 'Şifreniz başarıyla güncellendi!'})

if __name__ == '__main__':
    app.run(debug=True)
