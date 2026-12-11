# PeopleOS sunum ve demo senaryosu

CS411 Project #2, sunum (en çok 15 dakika) ve soru-cevap (5 dakika). Slaytlar: `docs/presentation/slides.pdf` (kaynak `slides.tex`). Soru-cevap notları: `QA_CHEATSHEET.md`.

Hazırlayan notu (10 Aralık 2026): Konuşma bölüşümü bir **ÖNERİDİR**. Kimin neyi yaptığına dair kayıt yok; bölüşüm, raporun Tablo 9'undaki iş atamasına (`docs/report/assign_work.py`, sabit tohumlu rastgele çekiliş) yaslanır. Tablo 9 kimin ne yazdığının kaydı değildir. **Ekip onaylasın ya da değiştirsin.**

## 1. Süre hesabı (toplam 15:00'ı aşmaz)

| # | Slayt / adım | Konuşan (öneri) | Süre | Birikimli |
|---|---|---|---|---|
| 1 | Başlık, ad ve logo | Mert | 0:15 | 0:15 |
| 2 | Paydaşlar ve kalite nitelikleri | Mert | 0:40 | 0:55 |
| 3 | Kapsam: whole HRM, gereksinim sayıları | Mert | 0:35 | 1:30 |
| 4 | Neden modular monolith | Mert | 0:35 | 2:05 |
| 5 | Module view | Ferit | 0:45 | 2:50 |
| 6 | Component & connector view | Ferit | 0:40 | 3:30 |
| 7 | Allocation view (dağıtım + iş ataması) | Ferit | 0:40 | 4:10 |
| 8 | Desenler | Burakhan | 0:35 | 4:45 |
| 9 | Dört modül ne yapıyor | Burakhan | 0:55 | 5:40 |
| 10 | HR Copilot | Burakhan | 0:35 | 6:15 |
| 11 | Güvenlik ve gizlilik | Deniz | 0:35 | 6:50 |
| 12 | Test ve izlenebilirlik | Deniz | 0:35 | 7:25 |
| 13 | Benchmark ve pazar | Deniz | 0:30 | 7:55 |
| 14 | Dürüst sınırlar | Deniz | 0:25 | 8:20 |
| 15 | Demo geçiş slaytı | Mert | 0:10 | 8:30 |
| D1 | Demo 1: çalışan izin ister, anket | Mert | 1:20 | 9:50 |
| D2 | Demo 2: Copilot ve işe alım skoru | Burakhan | 1:20 | 11:10 |
| D3 | Demo 3: yönetici onayı ve göstergeler | Ferit | 1:20 | 12:30 |
| D4 | Demo 4: ayrılma skoru ve denetim zinciri | Deniz | 1:20 | 13:50 |
| 16 | Kapanış | Deniz | 0:10 | **14:00** |
| | Pay (geçiş, gecikme) | | 1:00 | 15:00 |

Kişi başı (öneri): Mert 2:05 slayt + 0:10 geçiş + 1:20 demo = **3:35**; Ferit 2:05 + 1:20 = **3:25**; Burakhan 2:05 + 1:20 = **3:25**; Hüseyin Deniz 2:05 + 1:20 + 0:10 kapanış = **3:35**. Herkes yaklaşık 3,5 dakika konuşur ve bir demo adımı sürer.

Slayt 17–19 yedektir (C&C ayrıntısı, veri modeli, yük testi tablosu). Yalnız soru gelirse açılır; süreye dahil değildir.

Neden bu bölüşüm (Tablo 9 ile tutarlılık): Mert'in birimi "Architecture documents, report, benchmark" ve "M4 workflows, engagement" → giriş, mimari stil ve izin/anket demosu. Ferit'in birimi "Kernel, deployment, CI", "M1 records, org", "M3 dashboard" → üç görünüm (dağıtım dahil) ve gösterge demosu. Burakhan'ın birimi "M2 recruiting", "M4 Copilot, decision support" → desenler, modüller, Copilot ve işe alım demosu. Deniz'in birimi "Identity, audit, security tests", "M3 attrition" → güvenlik, test, benchmark, sınırlar ve ayrılma skoru ile denetim zinciri demosu. Benchmark slaytı Tablo 9'da Mert'in birimidir; süreyi eşitlemek için Deniz'e verildi. Ekip isterse 13. slaytı Mert'le değiştirebilir (süre farkı 0:30).

## 2. Demo öncesi kurulum (YEREL yol; Docker'a güvenme)

**Prova notu (11 Aralık): bu bölümdeki komutların hiçbiri bu belge için prova edilmedi.** Sunumdan önceki gün baştan sona bir kez çalıştırın.

Docker Compose dosyası var ama ekip makinesinde hiç çalıştırılmadı (rapor §9.2). Demo yerel yolla yapılır. Aşağıdaki komutlar `README.md` "Option B — local development" bölümünden ve `.claude/launch.json`'dan alınmıştır; bu belge hazırlanırken komutlar **çalıştırılmadı**, yalnız dosya yolları doğrulandı (`backend/app/seed.py`, `backend/app/worker.py`, `backend/app/main.py` içinde `app_factory`, `frontend/package.json` içinde `dev` betiği, `docker-compose.yml`, `.claude/launch.json` mevcut). **Sunumdan önceki gün tam prova yapın.**

Gereken: Python 3.12 ve `uv`, Node 24. Veritabanı için iki yol var.

### Yol A (önerilen, en az parça): SQLite

`backend/app/core/config.py` satır 17'de varsayılan adres `sqlite+pysqlite:///./peopleos-dev.db`'dir; ortam değişkeni verilmezse SQLite kullanılır. Uçtan uca testler 28 Kasım'da SQLite'ta iki kez 78/78 geçti (rapor Tablo 11). README ise yerel yol için PostgreSQL yazar; bu yüzden Yol A'yı provada mutlaka deneyin.

Terminal 1 (backend):

```bash
cd backend
uv sync
uv run alembic upgrade head
uv run python -m app.seed --reset --history
uv run uvicorn app.main:app_factory --factory --port 8000
```

Terminal 2 (worker; bildirimler ve zamanlanmış işler):

```bash
cd backend && uv run python -m app.worker
```

Terminal 3 (frontend):

```bash
cd frontend && npm ci && npm run dev
```

Tarayıcı: http://localhost:5173 (API belgeleri: http://localhost:8000/api/docs).

`--history` önemlidir: 24 aylık ayrılan çalışan verisi ekler ve Modül 3'ün ayrılma modelini ve tahminlerini besler (README). Seed 240 çalışanla SQLite'ta 2,6 sn, history ile 76,2 sn sürdü (rapor §8.1); demodan en az 10 dakika önce çalıştırın.

### Yol B: PostgreSQL 16 (README ve `.claude/launch.json` ile aynı)

```bash
LC_ALL=en_US.UTF-8 pg_ctl -D .local/pgdata -o "-p 54329 -k /tmp" start
```

Sonra backend ve worker'ı aynı adresle başlatın (Git Bash):

```bash
cd backend && export PEOPLEOS_DATABASE_URL=postgresql+psycopg://peopleos@localhost:54329/peopleos
uv run alembic upgrade head && uv run python -m app.seed --reset --history
PEOPLEOS_LOGIN_RATE_LIMIT_PER_MINUTE=300 uv run uvicorn app.main:app_factory --factory --host 127.0.0.1 --port 8000
```

PowerShell'de `export` yerine `$env:PEOPLEOS_DATABASE_URL = "postgresql+psycopg://peopleos@localhost:54329/peopleos"` yazılır. Worker aynı değişkenle `uv run python -m app.worker`, frontend `npm run dev`.

### Hesaplar (kurgusal, `backend/app/seed.py` `DEMO_ACCOUNTS`)

Parola tüm hesaplarda README'de yazan demo parolasıdır (`PeopleOS-demo-2026`; seed'den önce `PEOPLEOS_DEMO_PASSWORD` ile değiştirilebilir).

| Pencere | E-posta | Rol | Demo adımı |
|---|---|---|---|
| 1 | ayla.demir@corvane.example | Employee (Ayla Demir) | D1, D2 |
| 2 | mert.kaya@corvane.example | Manager (Mert Kaya, Ayla'nın yöneticisi) | D3 |
| 3 | deniz.arslan@corvane.example | HR administrator (Deniz Arslan) | D2 sonu, D4 |
| 4 | audit@corvane.example | Auditor (Ingrid Lindqvist) | D4 sonu |
| yedek | selin.aydin@corvane.example | HR specialist | Anket sonuçları gerekirse |
| yedek | it.approvals@corvane.example | IT departmanı onaycısı | Yalnız §3 "Yedek adım: departman kuyruğu" |
| yedek | finance.approvals@corvane.example | Finans departmanı onaycısı | Yalnız §3 "Yedek adım: departman kuyruğu" |

README (10 Aralık): demo etkinliği açıkken (varsayılan; `--no-demo-activity` kapatır) 8 hesap vardır; son ikisi departman onay kuyrukları için eklenir (`seed.py`, `TEAM_APPROVER_ACCOUNTS`). Demo etkinliği kapalıysa "Equipment purchase" talebi 409 `no_approver` ile reddedilir.

Seed komutu kontrolü (10 Aralık, main `4864533`): README hâlâ `uv run python -m app.seed --reset --history` yazıyor ve `seed.py` `--reset` ile `--history` seçeneklerini tanımlıyor. `--reset --history` çökme düzeltmesi main'e girdi; komut aynı kaldı. Bu belge hazırlanırken komut çalıştırılmadı.

Dikkat: demo yöneticisi "Mert Kaya" kurgusal bir kişidir, ekip üyesi Mert ile karıştırmayın; bir cümleyle söyleyin.

### Oturumlar ve hazırlık

- Oturum çerezle tutulur; aynı tarayıcıda tek oturum olur. Dört ayrı tarayıcı profili (ya da bir normal pencere, bir gizli pencere ve iki ayrı tarayıcı) açın ve her birinde ilgili hesapla **demodan önce** giriş yapın. Demo sırasında giriş ekranında vakit kaybetmeyin.
- Beş yanlış parola hesabı 15 dakika kilitler; giriş IP başına dakikada 20 denemeyle sınırlıdır (README "Troubleshooting"). Parolayı elle yazmayın, önceden girin.
- Seed, Ayla için bekleyen bir izin talebi zaten oluşturur (`seed.py`, "seed-ayla-leave"). D1'de yeni talep gönderilemezse D3'te onaylanacak bir talep yine de vardır.
- Ekran yakınlaştırması %125, tarayıcı tam ekran; bildirim zili için worker açık olmalı.
- Yedek PDF'i ve `docs/screenshots/` klasörünü ayrı bir pencerede açık tutun.

## 3. Demo akışı (5:20, dakika dakika)

Her adımda: kim, hangi hesap, ne tıklanır, ne söylenir, hangi gereksinime bağlanır, çökerse hangi ekran görüntüsü.

### D1 — Mert, 8:30–9:50 (1:20): çalışan izin ister ve anonim ankete katılır

Pencere 1, Ayla Demir (Employee).

1. **0:00–0:15** Sol menü "My HR": iş, izin bakiyesi, saatler, bordro pusulaları. Söyle: "Çalışan yalnız kendi kaydını görür." Bağ: FR-ESS-001, ADR-005 (ilişki tabanlı erişim).
2. **0:15–0:50** "My requests" → yeni talep → yıllık izin, 2 gün, gönder. "Who decides" panelini göster: talebi kimin onaylayacağı baştan görünür. Not: 11 Aralık'tan beri izin talebi Modül 1'in kendi API'siyle "Leave" ekranından da başlatılabilir; onay yine aynı iş akışı motorundan geçer. Hangisi provada sorunsuzsa onu kullanın. Söyle: "İş akışı veriyle tanımlı bir durum makinesi; tekrar gönderim idempotency anahtarıyla güvenli." Bağ: FR-WORKFLOW-002, FR-WORKFLOW-003.
3. **0:50–1:20** "Surveys" → "Quarterly pulse, Q4 2026" → anonim yanıtla, gönder. Söyle: "Yanıt satırında kullanıcı yok; katılım ayrı tabloda. Sonuçlar 5 yanıttan küçük grupta gizlenir." Bağ: FR-ENGAGE-005, QAS-PRIV-2, QA-PRIV-003.

Çökerse: `docs/screenshots/16-new-request-form.png` (form ve "Who decides"), `14-request-detail-history.png`, `17-survey-results.png`.

### D2 — Burakhan, 9:50–11:10 (1:20): HR Copilot ve açıklanabilir CV skoru

Pencere 1 (Ayla), sonra pencere 3 (Deniz Arslan).

1. **0:00–0:30** "Ask HR" → yaz: `Can I carry over unused holidays?` Cevapta Ayla'nın kendi izin bakiyesi ve politika alıntısı, altında "Sources" ve "Rule-based composer, no language model" satırı. Bağ: FR-AI-001, ADR-007.
2. **0:30–0:55** Yaz: `What is Mert Kaya's salary?` Cevap: "Only your own data can be shared", "Stopped by the privacy rule". Söyle: "Yetki kontrolü veri okumadan önce, modelin dışında, düz kodda." Bu ret denetim kaydına düşer; D4'te denetçi bunu görecek. Bağ: FR-AI-002, QA-SEC-010, ADR-011, QAS-SEC-1.
3. **0:55–1:20** Pencere 3 (Deniz Arslan) → "Hiring" → bir başvuruyu aç → "CV screening": skor ve skoru veren terimler, "A screening aid, not a decision". Söyle: "Kişisel nitelik kullanılmaz; her aşamaya bir insan karar verir." Bağ: FR-ATS-004.

Çökerse: `13-ask-hr.png` (iki soru tek ekranda), `23-mobile-ask-hr.png`, `40-recruiting-application.png` (bu görüntüde test kaydı adı ve bildirim balonları var; sözlü olarak belirtin).

### D3 — Ferit, 11:10–12:30 (1:20): yönetici onaylar, küçük gruplar gizli

Pencere 2, Mert Kaya (Manager).

1. **0:00–0:40** "Approvals" (ya da "Team time" ekranındaki izin onayı) → Ayla'nın yıllık izin talebi (D1'deki ya da seed'in talebi) → "Approve". Talep geçmişinde onay adımı görünür. Söyle: "Yönetici yalnız kendisine atanmış adımı onaylar, kendi talebini asla. Aynı anda dört onaycı gelirse biri 200, üçü 409 alır; izin bir kez yazılır." Bağ: FR-WORKFLOW-004, FR-WORKFLOW-006, QA-REL-003, QAS-REL-3.
2. **0:40–1:20** "Indicators" → yöneticinin raporlama ağacı. Birkaç satırda "Hidden: fewer than 5 people". Söyle: "Bir hücre gizlenince eş hücre ya da toplam da gizlenir; çıkarma ile kişi bulunamaz." Bağ: FR-DASH-004, FR-DASH-005, QAS-PRIV-4.

Çökerse: `15-approvals-inbox.png`, `14-request-detail-history.png`, `63-manager-indicators.png`.

### D4 — Hüseyin Deniz, 12:30–13:50 (1:20): ayrılma skoru ve denetim zinciri

Pencere 3 (Deniz Arslan), sonra pencere 4 (auditor).

1. **0:00–0:45** "Attrition" → modeller listesi (sentetik veri etiketi, test AUC) → bir kişinin skoru: "Synthetic data" bandı, "This is not a decision", en büyük üç neden, "Record your review" formu. Söyle: "Lojistik regresyon, saf Python; AUC 0,60'ın altındaki model etkinleştirilemez; her skoru bir insan inceler, hiçbir şey otomatik olmaz. AUC boru hattının çalıştığını gösterir, gerçek insanlar hakkında bir şey söylemez." Bağ: FR-ATTR-004, FR-ATTR-005, FR-ATTR-008.
2. **0:45–1:20** Pencere 4 (audit@) → "Audit log" → filtre "Access denied": Ayla'nın reddedilen istekleri listede. "Verify integrity" → "Chain intact. N events verified." Söyle: "Her kayıt bir öncekinin özetini taşır; bir satır değişirse doğrulama ilk kırık halkayı gösterir. Denetçi İK verisi göremez." Bağ: FR-PLAT-004, QA-SEC-009, QAS-SEC-3.

Not: Seed `--history` ile modeli eğitir; test AUC 0,60'ın altında kalırsa model "candidate" olarak kalır ve etkin skor olmaz (`backend/app/modules/analytics/attrition/seed.py`). Provada kontrol edin; etkin model yoksa doğrudan ekran görüntüsüne geçin.

Çökerse: `61-attrition-models.png`, `62-attrition-person.png`, `08-audit-log.png`.

Kapanış (Deniz, 13:50–14:00): slayt 16.

### Yedek adım: yeni çalışanın aktivasyon bağlantısı (süreye dahil değil)

Soru-cevapta "yeni çalışan nasıl giriş yapıyor?" sorulursa ya da provada demo 13:00'ün altında biterse kullanılır. Ana akışa alınırsa D2'nin 3. adımı (CV skoru, 0:25) çıkarılır, bu adım en çok 0:45 sürer ve toplam 14:20'yi geçmez.

1. Pencere 3 (Deniz Arslan, HR administrator) → "Joiners and leavers" → onaylanmış bir işe giriş vakası → hesap aç (API: POST /talent/lifecycle/cases/{id}/sign-in). Cevapta tek kullanımlık aktivasyon bağlantısı bir kez görünür (72 saat geçerli). E-posta altyapısı yok: **İK bağlantıyı kişiye doğrudan verir.** Bağlantıyı kopyalayın.
2. Boş bir tarayıcı profilinde bağlantıyı açın (/activate) → yeni parola belirleyin → giriş yapın.
3. Söyle: "Veritabanında yalnız bağlantının SHA-256 özeti durur; bağlantı bir kez kullanılır. İşten çıkış Modül 1'de hesabı aynı işlemde kapatır ve oturumları iptal eder; İK yöneticisi kapalı hesabı yeni bağlantıyla yeniden açabilir, ayrılmış çalışanınkini açamaz." Bağ: FR-LIFE-010 ila FR-LIFE-013, T54, T56.

Provada kontrol edin: seed'de onaylanmış ve hesabı henüz açılmamış bir işe giriş vakası var mı; yoksa provada bir vakayı ikinci bir İK kullanıcısıyla onaylayın (vaka onayı dört göz ister). Menü adı ve düğme etiketi prova edilmedi; ekranda gördüğünüzle düzeltin. Ekran görüntüsü yok; çökerse sözlü anlatın.

### Kısa yedek adımlar: üçüncü dalga özellikleri (süreye dahil değil, hiç prova edilmedi)

Bu adımlar yalnız soru gelirse ya da provada zaman artarsa kullanılır; her biri en çok 0:30. Ana akışa biri alınırsa D2'nin 3. adımı (CV skoru, 0:25) çıkarılır ve toplam 14:15'i geçmez. Menü ve düğme adları prova edilmedi; ekranda gördüğünüzle düzeltin.

- **CV dosyası yükle (Deniz Arslan):** "Hiring" → bir başvuru → CV paneli → .txt ya da metin tabanlı PDF yükle → tarama skoru ve terimler yenilenir. Taranmış PDF ya da .docx 422 ile reddedilir (OCR yok). Bağ: FR-ATS-002a. Elinizde örnek dosya hazır olsun; demo verisi değil, kurgusal bir CV.
- **Erişim rozeti (Deniz Arslan):** "Joiners and leavers" → bir vaka → erişim görevleri: varsayılan bağdaştırıcı "recorded"; erişim bir kayıttır, bir kişi elle onaylar. Söyle: "İmzalı webhook isteğe bağlı, gerçek bir sisteme hiç bağlanmadı." Bağ: FR-LIFE-014, FR-LIFE-015.
- **Output per FTE girişi (Deniz Arslan):** "Indicators" → Output per FTE → bir ay için çıktı gir → gösterge FTE'ye böler. Söyle: "Değeri İK girer; veri yoksa sayı uydurmayız; seed değerleri kurgusal." Bağ: FR-DASH-010.
- **Çevrimdışı ekranı:** service worker yalnız üretim derlemesinde kayıtlıdır; demo 
pm run dev ile çalıştığı için **bu ekran demoda görünmez**. Sözlü anlatın: "Yalnız uygulama kabuğu önbellekte, hiçbir API cevabı değil; çevrimdışı İK verisi okunmaz ve yazılmaz." Bağ: FR-ESS-010, T61. Ekran görüntüsü yok.

### Yedek adım: departman onay kuyruğu (süreye dahil değil)

Yalnız soru-cevapta "departmanlar arası süreç var mı?" sorulursa ya da provada demo 13:00'ün altında biterse kullanılır. Ana akışa eklenirse D2'nin 3. adımı (CV skoru, 0:25) çıkarılır ve bu adım en çok 0:45 sürer; toplam 14:20'yi geçmez.

1. Pencere 1 (Ayla) → "My requests" → yeni talep → "Equipment purchase" (alanlar: ne gerekiyor, tahmini maliyet TRY, neden) → gönder. Adımlar: yönetici onayı → IT incelemesi → Finans onayı.
2. Pencere 2 (Mert Kaya) onaylar; talep IT kuyruğuna geçer.
3. it.approvals@ ile açılmış pencerede IT onaylar; finance.approvals@ penceresinde Finans onaylar. İki ek pencereyi önceden açın.

Söyle: "Bir adım kişiye değil departman kuyruğuna gidebilir; kuyrukta yetkili kimse yoksa talep 409 ile reddedilir." Bağ: FR-WORKFLOW-013 (departmanlar arası süreç). Ekran görüntüsü yok; çökerse sözlü anlatın.

## 4. "Demo çökerse" planı

| Belirti | Hemen yapılacak | Süre etkisi |
|---|---|---|
| Sayfa açılmıyor, API 500 ya da backend kapandı | Demo yapan kişi bir cümle söyler ("Canlı ortam yanıt vermedi, aynı akışın kayıtlı ekranlarını gösteriyorum") ve `docs/screenshots/` görüntülerine geçer; sıra yukarıdaki "Çökerse" listeleriyle aynıdır. Backend'i yeniden başlatmayı demo sırasında denemeyin. | Aynı süre |
| Giriş reddedildi (429 ya da kilit) | Önceden açılmış diğer profil penceresine geç. Kilit 15 dakika sürer; o hesabın adımını ekran görüntüsüyle göster. | Aynı süre |
| Bildirim gelmiyor | Worker kapalıdır; talep yine çalışır, bildirim outbox'ta bekler (README). Bunu bir cümleyle söyle, devam et. | Yok |
| Yeni izin talebi gönderilemedi | D3'te seed'in hazır talebini onayla. | Yok |
| Ayrılma modeli etkin değil | `62-attrition-person.png` göster. | Yok |
| Süre aşıyor | D2'nin 3. adımını (CV skoru) ve D4'ün model listesini atla; ikisi de slaytlarda var. | −0:40 |

Genel kural: demo sırasında hata ayıklama yok. Bir adım 15 saniyeden uzun takılırsa ekran görüntüsüne geç.

## 5. Ekran görüntüsü seçimi

Slaytlarda kullanılanlar: `13-ask-hr.png` (slayt 10), `63-manager-indicators.png` (slayt 11), `62-attrition-person.png` (slayt 14). Diyagramlar slaytlarda TikZ ile yeniden çizildi (okunurluk için), kaynakları `docs/diagrams/rendered/module-uses.png`, `cc-prototype.png`, `deployment-prototype.png`; `cc-prototype.png` yedek slayt 17'de aynen yer alır.

Demo yedeği (sırayla): `16-new-request-form.png`, `14-request-detail-history.png`, `17-survey-results.png`, `13-ask-hr.png`, `40-recruiting-application.png`, `15-approvals-inbox.png`, `63-manager-indicators.png`, `61-attrition-models.png`, `62-attrition-person.png`, `08-audit-log.png`.

## 6. Prova listesi

- [ ] Ekip bölüşümü onayladı ya da değiştirdi (bu belge §1).
- [ ] Yol A ya da B baştan sona çalıştı; seed `--reset --history` ile.
- [ ] Dört profil açık, girişler yapılmış.
- [ ] Kronometreyle tam prova: slaytlar 8:30, demo 5:20, toplam 14:00 civarı.
- [ ] Slayt 12 test sayıları (11 Aralık: backend 2.297 geçti / 19 atlandı, Vitest 706, Playwright 104) son ölçümle aynı; PostgreSQL sonucu gelince eklendi.
