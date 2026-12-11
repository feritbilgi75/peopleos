# PeopleOS soru-cevap notları (5 dakika)

Kural: soruyu konusu kimdeyse o yanıtlar (bölüşüm önerisi `DEMO_SCRIPT.md` §1). Cevap 30–45 saniye; önce düz cevap, sonra kanıt (dosya, test adı, tarih). Bilmediğimiz şeyi "ölçmedik" ya da "doğrulamadık" diye söyleriz; rakam uydurmayız. Hoca İngilizce sorarsa cevap İngilizce; aşağıdaki İngilizce cümleler doğrudan söylenebilir.

Kaynaklar: `PROJECT_STATUS.md` (11 Aralık sayımı, üçüncü dalga sonrası), `README.md`, `docs/requirements/REQUIREMENTS.md`, `docs/benchmarking/*`, `docs/testing/TEST_REPORT.md`, `benchmarks/results/SUMMARY.md`. Sayılar (11 Aralık): 109 tablo, 308 REST işlemi, 25 port, 52 izin, 12 ADR, 28 Alembic revizyonu, 14 kalite senaryosu, tehdit modeli T1–T63, 66 ekran görüntüsü; 201 fonksiyonel gereksinim satırının hepsi Implemented. Test sayıları üçüncü dalgadan önceki koşulara aittir; yeni tam koşu gelince Q16 güncellenecek.

---

## Mimari

**1. Neden modular monolith, neden mikroservis değil?**
Sürücülerimiz güvenlik, güvenilirlik ve küçük ekipti. Mikroservisin kazancı ekip başına bağımsız ölçek ve dağıtım; bizde tek küçük ekip ve düşük İK trafiği var. Maliyeti ise ağ hataları, onaylar için dağıtık işlem ve servisler arası kimlik doğrulama. Sınırları testlerle zorluyoruz: modüller birbirini yalnız `ports.py` üzerinden kullanır, yasak import derlemeyi düşürür (130 mimari test, 10 Aralık). Bir modül gerekirse sonra ayrı servise taşınabilir; tablo önekleri ve modüller arası yabancı anahtar olmaması bunu kolaylaştırır. Kanıt: rapor Tablo 6, ADR-001, ADR-003.
*EN:* "Microservices buy independent scaling per team. We are one small team with low HR traffic, so we kept one deployable unit and enforced the module boundaries with tests instead."

**2. Modül sınırlarını gerçekten nasıl koruyorsunuz?**
`backend/tests/architecture` beş kuralı test eder: modüller arası yalnız port, platform iş modülünü kullanmaz, çekirdek yukarıyı kullanmaz, paket döngüsü yok, ORM modeli yalnız kendi paketinde. Döngü testi gerçek bir kimlik–denetim döngüsü buldu; denetim router'ı ayrı dosyaya alınarak çözüldü. Kod alıntısı: rapor Listing 1 (`test_module_boundaries.py`, satır 229–246).

**3. Neden sunucu tarafı oturum, neden JWT değil?**
Çalınan bir oturum iptal edildiği anda biter; durumsuz token bunu yapamaz. Bedeli istek başına bir veritabanı sorgusu. Token 256 bit rastgele, HttpOnly ve SameSite=Strict çerezde; veritabanında yalnız SHA-256 özeti durur. Kanıt: rapor §3.1 ve §5.2, ADR-005.

**4. Outbox neden var, mesaj kuyruğu neden yok?**
Olay satırı durum değişikliğiyle aynı işlemde yazılır; çökme ne olayı kaybettirir ne de geri alınmış bir değişiklik için bildirim gönderir. Prototipte tek tüketici var, bu yüzden kuyruk outbox tablosunun kendisi; işçi 1 sn'de bir `SKIP LOCKED` ile okur, 5 deneme ve geri çekilme. Olay yolu (Redis Streams) tasarımda var ama inşa edilmedi. Kanıt: ADR-006, `test_outbox_relay.py`.

## Teknoloji

**5. Ödev "Python ya da Go" diyor; frontend neden React ve TypeScript?**
Backend tamamen Python 3.12 (FastAPI, SQLAlchemy 2, Alembic). TypeScript istemciyi sunum katmanı saydık ve bu yorumu RC-002 olarak kayda geçirdik. Dürüst risk: hocadan yazılı onay yok; uyum denetimi (9 Aralık) bunu "kısmen" diye işaretledi. Söylenecek: "Tüm iş kuralları, yetki ve veri Python'da; tarayıcı yalnızca API'yi çağıran bir istemci. Bunu RC-002'de açıkça yazdık." Onay yoksa "onay var" denmez.

**6. Neden FastAPI ve PostgreSQL?**
FastAPI: tip ipuçlarından OpenAPI üretir (frontend tipleri `scripts/export_openapi.sh` ile buradan gelir), bağımlılık enjeksiyonu test etmeyi kolaylaştırır. PostgreSQL: satır kilitleri (`FOR UPDATE`, `SKIP LOCKED`) eşzamanlı onayları ve outbox'ı mümkün kılar. Testler SQLite'ta da koşar ama eşzamanlılık testleri yalnız PostgreSQL'de anlamlı. Kanıt: ADR-002.

## Yapay zekâ ve ML

**7. Copilot bir LLM mi?**
Hayır, varsayılan olarak değil. Kurallar soruyu bir niyete ayırır, kapsam kontrolü başkasının maaş/izin sorusunu reddeder, kod yalnız oturumdaki kişinin verisini okur (izin bakiyeleri ve 11 Aralık'tan beri kişinin kendi aktif yan hakları, `BenefitsDirectory` portu), politika metni BM25 ile aranır (rol filtresi veritabanında), alıntı koruyucusu getirilmemiş kaynağı siler, cevap şablonla kurulur. Türkçe soruları anlar ve Türkçe cevap verir; politika el kitabı İngilizcedir ve Türkçe soruyla model denemesi yapılmadı. İsteğe bağlı OpenAI uyumlu bir adaptör var: 8 sn zaman aşımı, hata olursa şablon cevap. Bu adaptör her test koşusunda sahte bir OpenAI uyumlu sunucuya karşı sınanır ve 11 Aralık'ta bir kez yerel bir modelle (LM Studio) denendi. Hiçbir alıntıya atıf yapmayan cevap reddedilir ve şablona düşülür; alıntı bulunmazsa modele çağrı gitmez. Bulut sağlayıcıyla denenmedi. Yan haklara kayıt yapamaz, izin rezerve edemez. Kanıt: ADR-007, ADR-011, FR-AI-007, FR-AI-008, T62.
*EN:* "By default it is rule-based with lexical retrieval, in English or Turkish. An optional model adapter is tested against a fake server on every test run and was tried once with a local model; an answer that cites no retrieved excerpt falls back to the template. Authorization happens before retrieval, in plain code, outside any model."

**8. Bir LLM bağlansanız veri sızar mı?**
Tasarım modele en az veriyi gönderir: soru, sorana ait gerekli bilgiler ve bir politika parçası; kimlik numarası ve kimlik bilgisi yok. Kaydeden sahte taşıyıcı bunu test ediyor (QAS-PRIV-3, `test_copilot_domain.py`). Yetki kararını model vermez. Sınır: yalnız bir kez yerel bir modelle denendi, bulut sağlayıcıyla denenmedi; devre kesici yok.

**9. Ayrılma (attrition) modeli gerçekte ne?**
Saf Python ile yazılmış lojistik regresyon (ML kütüphanesi yok), 7 işle ilgili özellik. Korunan nitelik adını içeren özellik bir koruyucu tarafından reddedilir. Geçmiş ayrılanlarla eğitilir, ayrılmış satırlarda test edilir. Test AUC 0,60'ın altındaysa model etkinleştirilemez; aynı anda tek model etkindir. Her skor üç en büyük nedeni düz cümleyle gösterir; skoru yalnız İK yöneticisi görür, her görüntüleme denetlenir, bir insan not yazarak karar kaydeder; hiçbir şey otomatik olmaz. Veri sentetik: AUC boru hattının çalıştığını gösterir, gerçek insanlar hakkında doğruluk iddia etmez. Model ayrıntısında departman, kıdem ve yaş bandına göre grup kontrolü var; yaş yalnız denetim için okunur, model girdisi değildir (FR-ATTR-009). Kanıt: rapor §5.6, Listing 4, `test_activation_refused_below_auc_floor`.

**10. Rol eşleştirme ve CV skoru nasıl çalışıyor?**
Rol eşleştirme: her beceri için gereken seviye (1–5) ve ağırlık, toplam 100 üzerinden; ekranda beceri başına puan, açık ve önerilen kurs görünür. CV taraması: anahtar kelime sayımı, skoru veren terimler gösterilir; CV metin olarak ya da yüklenen .txt veya metin tabanlı PDF dosyasından gelir (Q25). İkisi de kişisel nitelik kullanmaz; öneri bir insan kabul ya da ret edene kadar öneridir, öneriyi oluşturan kişi onu inceleyemez (403 ve denetim). 10 Aralık'ta işe alım önerisi ve işgücü tahsisi de eklendi; kural aynı: öneri bir insan karar verene kadar öneridir. Kanıt: ADR-007, `test_proposer_cannot_review_their_own_recommendation`.

## Güvenlik ve gizlilik

**11. Veri gizliliğini nasıl sağlıyorsunuz?**
Dört katman: (1) alan düzeyinde azaltma: bir meslektaşın profili yalnız temel alanları döner (QAS-PRIV-1); (2) yetki iki kontrolle: rol izni ve sahibi modülün kaynak politikası (öz, raporlama hattı, İK); (3) küçük grup gizleme: 5 kişiden az grup gösterilmez, çıkarma saldırısına karşı eş hücre ya da toplam da gizlenir; (4) loglar izin listesiyle yazılır: parola, token, maaş ya da istek gövdesi loglanmaz. Tüm veri kurgusaldır ve seed'den gelir. Mevzuat uyumu (KVKK/GDPR) için bir değerlendirme yapmadık; "uyumluyuz" denmez.

**12. Denetim zinciri sahteciliği engelliyor mu?**
Engellemez, ortaya çıkarır. Her kayıt bir öncekinin özetini taşır; bir satır değişir ya da silinirse doğrulama ilk kırık halkayı gösterir. Harici bir çapa yok; tüm tabloyu baştan yazabilen bir yönetici zinciri yeniden üretebilir. Bu sınır raporda yazılı (§9.3). Kanıt: `test_audit_chain.py`.

**13. Giriş güvenliği nasıl?**
Project #1'den uyarlandı: scrypt (N=2^14, r=8, p=1), 5 başarısız denemede 15 dakika kilit (sayım satır kilidi altında), bilinmeyen e-posta için sahte özet hesabı (zaman eşitleme), her hata için aynı 401. TOTP ikinci faktörü taşınmadı; üretim için öneriyoruz. Bilinen bedel: biri başkasının hesabını yanlış parolayla kilitleyebilir.

## Performans ve ölçek

**14. Sistem ölçeklenir mi?**
API süreci bellekte oturum tutmaz, yani birden çok kopya yük dengeleyici arkasında çalışabilir. Bugünkü engeller: giriş oran sınırlayıcısı, metrikler ve Copilot sınırı tek süreç içinde (üretimde Redis ve OpenTelemetry gerekir); rol eşleştirme 11 Aralık hızlandırmasından sonra 5.000 çalışanda p95 238–1.234 ms, hedef (300 ms) yalnız sakin makinede tutuyor (QA-PERF-004); onay kutusunda N+1 sorgusu var. 10 Aralık ölçümünde Modül 2 ve 3, 100 kullanıcıda hedefi tutmuyor. Gösterge panosu hızlandırıldı (ısınmış tek istek 1,4–1,5 sn'den 0,12–0,35 sn'ye) ama Locust'ta tek kullanıcı p95 2,1 sn; kalan darboğaz ayrılma skorları ve özeti. API veritabanı havuzu 11 Aralık'ta PostgreSQL bağlantı sınırına göre ayarlandı ve işçi sayısı WEB_CONCURRENCY ile seçiliyor (ADR-009); bu ayarla yük testi tekrarlanmadı. Ölçtüğümüz: 100 okuyucuda p95 5–13 ms. Sınırı ölçmedik: kapalı yük, düşünme süresi var.

**15. Benchmark'ın sınırları neler?**
İki ölçüm var. (1) Run 4, 24 Kasım: Apple M2 Pro, PostgreSQL 16, 4 işçi, 5.000 kurgusal çalışan, platform ve Modül 4; 100 okuyucuda p95 5–13 ms, 50 Modül 4 kullanıcısında 8–44 ms, 15.497 istekte 0 hata. (2) Run 6, 10 Aralık: Windows dizüstü, PostgreSQL 16.2, 4 işçi, 1.218 kurgusal çalışan, Modül 1–3; 100 kullanıcıda Modül 1 %0,27 hata ve 11 uçtan 9'u p95<300 ms; Modül 2 hatasız ama p95 760–1.400 ms (hedef tutmuyor); Modül 3 (run 7, pano hızlandırması sonrası, aynı kurulum): 100 kullanıcıda 1.235 istekte 0 hata (run 6'da %1,4), tüm Modül 3 istekleri p95 11.000 ms (hedef 300 ms; tutmuyor). Gösterge panosu: ısınmış tek istek 1,4–1,5 sn'den 0,12–0,35 sn'ye indi (yaklaşık 4 kat; çıktı birebir aynı, 3 eşdeğerlik testi), Locust'ta tek kullanıcı p95 2.100 ms, 100 kullanıcıda p95 13–18 sn. QA-PERF-008 (5.000 çalışanda p95<500 ms) yalnız 1.218 çalışanda ölçüldü ve orada da tutmuyor. QA-PERF-001 kısmen karşılandı (platform, Modül 4 ve Modül 1'in çoğu). Kalan darboğaz: ayrılma skorları ve özeti. Run 6 hatalarının hepsi 503: PostgreSQL'in varsayılan 100 bağlantısı, 4 işçi × (20+20) havuzun isteyebileceği 160'tan az; bu bir çıkarımdır, farklı ayarla test edilmedi; havuz 11 Aralık'ta sınıra göre ayarlandı, yeniden ölçülmedi. Run 5 (SQLite, tek işçi) en kötü durumdur, hedef dağıtım değildir. Run 6 profilinde pano zamanı SQL değil Python döngüleriydi (N+1 yok); hızlandırma bunu hedefledi. Ortak sınırlar: yük üreticisi, sunucu ve veritabanı aynı makinede; senaryolar birer kez koştu; işçi kapalıydı. Pazar karşılaştırması: beş satıcı (Workday, SAP SuccessFactors, BambooHR, HiBob, Rippling), dört modül, yalnız satıcıların kendi sayfalarındaki beyanlar; SAP sayfaları 403 verdi, SAP sütunu ince. Satıcılar gecikme yayınlamadığı için hız karşılaştırması yok.

## Test ve süreç

**16. CI ve testler hakkında ne söyleyebilirsiniz?**
11 Aralık: son tam backend koşusu 2.297 geçti, 19 atlandı, 0 başarısız; Vitest 706 test (58 dosya); Playwright 104 test (17 dosya), 104/104 iki tam koşu, axe taramasında 0 ihlal. Satır kapsamı %97,7 28 Kasım tarihli, yenilenmedi. PostgreSQL 16.15 alt küme koşusu (11 Aralık, main 3328c9d): 167 test toplandı, 166 geçti, 1 atlandı (yalnız SQLite'ta anlamlı, tasarım gereği), 0 başarısız. Kapsadığı: eş zamanlılık testleri (reliability, 10 test), satır kilidi, izin defteri, migrasyonların gidiş-dönüşü ve seed --reset --history; hepsi PostgreSQL'de temiz. Tam paketin PostgreSQL koşusu hâlâ 28 Kasım tarihli (2.032 testten 2.030 geçti, 2 atlandı), yenilenmedi. Test adları gereksinim kimliği taşır; katalogdaki 950 test adının 950'si dosyasında var (9 Aralık denetimi). Kodu bilerek bozduk, sekiz değişikliğin hepsini testler yakaladı (24 ve 28 Kasım). Dürüst sınır: CI'nin son koşusu 27 Kasım, Modül 1–3'ü kapsamıyor.

**17. Docker ile çalışıyor mu?**
Compose dosyası ve iki imaj tanımı var; CI'daki Docker smoke testi 27 Kasım'da geçti, ama bu Modül 1–3 eklenmeden önceydi. Ekip kendi makinesinde `docker compose up` hiç çalıştırmadı. Bu yüzden demo yerel yolla yapıldı. README ile rapor arasındaki fark budur: README CI sonucunu, rapor kendi makinemizde çalıştırmadığımızı söyler.

## Kapsam ve özellikler

**18. Hangi özellikler eksik ya da sınırlı?**
11 Aralık: 19 alt özelliğin ve 201 fonksiyonel gereksinim satırının hepsi Implemented; her satırın sınırı satırda yazılı. Kalan dürüst sınırlar: Copilot varsayılan kural tabanlı; belge ve CV okuma .txt, .csv ve metin tabanlı PDF, OCR yok (taranmış PDF reddedilir); bordro oranları kurgusal, yasal bordro motoru değil; ayrılma modeli sentetik veriyle eğitilir; diğer sistemlere erişim varsayılan olarak kayıt, isteğe bağlı imzalı webhook gerçek bir sisteme hiç bağlanmadı ve Compose onu ayarlamıyor; Output per FTE İK'nın elle girdiği değere dayanır; mobil yerel uygulama değil, çevrimdışı okuma/yazma yok; performans: QA-PERF-001 kısmen, QA-PERF-004 yalnız sakin makinede, QA-PERF-008 1.218 çalışanda ölçüldü (5.000'de değil); tam PostgreSQL koşusu ve kapsam 28 Kasım tarihli. 10–11 Aralık'ta eklenenler: geç fazla mesainin bordroya taşınması, Modül 1 izin API'si ve Team Time onayı, metin tabanlı PDF belge işleme, departman onay kuyruğu, işe alım kısa listesi ve tahsis önerileri, aday verisi silme, iç terfinin Modül 1'e yansıması, ad/e-posta değişikliği, aktivasyon bağlantısı, CV dosyası yükleme, erişim bağdaştırıcısı ve görev dosyaları, Output per FTE, Copilot yan hak ve Türkçe, uygulama kabuğu için service worker, telefon e2e testi, axe taraması, bağlantı havuzu bütçesi.

**19. Mobil portal ne?**
Ayrı bir yerel mobil uygulama yok. Self-servis ekranları duyarlı web ve kurulabilir web uygulaması: manifest, ikonlar ve 11 Aralık'tan beri bir service worker. Service worker yalnız uygulama kabuğunu önbelleğe alır, hiçbir API cevabını almaz; bağlantı yoksa bir çevrimdışı ekranı ve bağlantı şeridi gösterir, yeni sürüm için "Update available" uyarısı verir. Çevrimdışı İK verisi okuma ya da yazma bilerek yok: paylaşılan bir cihazda saklanmış bir cevap kalırdı (T61). Yalnız üretim derlemesinde kayıtlı, geliştirme sunucusunda çalışmaz. Telefon e2e spec'i 390 px'de 44 px dokunma hedeflerini ve manifesti sınıyor (FR-ESS-008, FR-ESS-010).

**20. Kapsam neden değişti, hocanın mesajı ne?**
İlk metin "Implement only Marketing Automation Module" diyordu; dört modülün hiçbiri bu adı taşımıyor. 24 Kasım'da bunu Modül 4 olarak okuduk ve RC-001 olarak kaydettik. 27 Kasım'da hoca dört modülün de yapılması gerektiğini yazdı; 28 Kasım'da Modül 1–3 yapıldı. 1 Aralık tarihli güncel metin "Implement the whole HRM." diyor. Depoda yalnız ekibin mesaj kopyası var, orijinal değil.

**21. İş bölümü nasıl yapıldı?**
Mimari birimlere göre 12 birim, sabit tohumlu rastgele çekilişle dağıtıldı; her üye üç birimin sahibi, üç birimin gözden geçiricisi; kimse kendi birimini gözden geçirmez (`docs/report/assign_work.py`, rapor Tablo 9). Bu bir sahiplik planıdır; kimin hangi satırı yazdığının kaydı değildir. Kişisel katkı sorulursa her üye kendi deneyimini kendisi anlatır; bu belge kimsenin katkısını iddia etmez.

**22. Bir sonraki adımınız ne olurdu?**
Raporun sırası (§9.4): Compose'u Docker'la çalıştırıp dört modülü kapsayan temiz bir CI koşusu; her değişiklikten sonra PostgreSQL paketi ve kapsam; gösterge panelini 5.000 çalışanda ölçmek ve Modül 2–3 hızını 100 kullanıcıda hedefe getirmek; ikinci giriş faktörü, oturuma bağlı CSRF token'ı ve Redis'e taşınan oran sınırlayıcılar; e-posta bildirimi ve outbox yaşı için alarm.

**23. Yeni çalışan nasıl giriş yapıyor? Aktivasyon bağlantısı güvenli mi?**
İK, onaylanmış bir işe giriş vakasından kişinin PeopleOS hesabını açar; hesap parolasız başlar. Cevapta tek kullanımlık bir aktivasyon bağlantısı bir kez gösterilir: 32 rastgele bayt, veritabanında yalnız SHA-256 özeti, 72 saat geçerli. E-posta altyapısı olmadığı için İK bağlantıyı kişiye elden verir. Kişi `/activate` sayfasında kendi parolasını belirler, sonra giriş yapar. İK yöneticisi kapalı bir hesabı yeni bağlantıyla yeniden açabilir; eski oturumlar iptal kalır, ayrılmış bir çalışanın hesabı açılamaz. Modül 1'de işten çıkış, hesabı aynı işlemde kapatır ve oturumları iptal eder. Kanıt: FR-LIFE-010 ila FR-LIFE-013, tehdit satırları T54 ve T56. Sınır: bağlantı elden verildiği için kanal güvenliği İK'ya bağlı.

**24. Belge işleme yapay zekâ mı? PDF'leri nasıl okuyorsunuz?**
Hayır, kural tabanlı. Talebe eklenen .txt, .csv ya da metin tabanlı PDF (`pypdf` ile, dosyadaki hiçbir şeyi çalıştırmadan) sabit anahtar kelime kurallarıyla sınıflanır (sağlık raporu, fiş/fatura, sözleşme, kimlik, diğer); tarih, tutar ve referans numarası düzenli ifadelerle önerilir. Sonuç bir onaycı ya da İK doğrulayana kadar "Suggested, not verified" etiketi taşır. Reddedilenler: OCR olmadığı için taranmış PDF, şifreli PDF, JavaScript ya da gömülü dosya içeren PDF, 20 sayfadan uzun PDF, resim ve ofis dosyaları. Kurallar yalnız İngilizce ve Türkçe anahtar kelimeleri bilir. Kanıt: FR-WORKFLOW-012, T51, `test_workflows_pdf_documents.py`.

**25. CV PDF'i nasıl okunuyor?**
İK ya da işe alım yöneticisi başvuruya .txt ya da metin tabanlı PDF CV yükler (en çok 2 MB, 20 sayfa). Metin çıkarılır ve aynı anahtar kelime taramasından geçer; skoru veren terimler ekranda görünür, her aşamaya bir insan karar verir. Şifreli, aktif içerikli (JavaScript, gömülü dosya), taranmış (metin katmanı yok), bozuk ve .docx dosyalar 422 ile reddedilir; 2 MB üstü 413. OCR yok. Denetim olayları içerik taşımaz; aday verisi silinince dosya da silinir. Kanıt: FR-ATS-002a, T59.

**26. Diğer sistemlere (e-posta, VPN) erişim açma gerçek mi?**
Varsayılan olarak hayır: `recorded` bağdaştırıcısı hiçbir sistemi çağırmaz, erişim bir kayıttır ve bir kişi elle onaylar. İsteğe bağlı imzalı webhook bağdaştırıcısı var (HMAC-SHA256 imza, `Idempotency-Key`, yönlendirme takip etmez, en az 32 karakterlik sır ortamdan gelir). Hedef URL yalnız operatörün ortam ayarından gelir, kullanıcı giremez. Varsayılan kapalıdır; testler yerel bir alıcı kullanır, gerçek bir sisteme hiç bağlanmadı, Compose onu ayarlamıyor ve dışarıya erişemiyor. İK başarısız bir isteği yeniden deneyebilir; görevlere ve belgelere dosya eklenebilir (PDF, TXT, PNG, JPG, 2 MB). PeopleOS'un kendi girişi ise kodla açılıp kapanır (Q23). Kanıt: FR-LIFE-014, FR-LIFE-015, T57, T58, T60.

**27. Verimlilik nasıl ölçülüyor?**
"Output per FTE (month)" göstergesi: İK aylık iş çıktısını elle girer, gösterge bunu tam zamanlı eşdeğer (FTE) sayısına böler ve departman kırılımı verir. Çıktı girilmemişse değer uydurulmaz. Sınır: PeopleOS girilen değeri doğrulayamaz, tek bir İK kullanıcısı değeri değiştirebilir, seed değerleri kurgusaldır. Hedef gerçekleşme ve ortalama değerlendirme puanı artık "çaba ve sonuç göstergesi" diye etiketli; verimlilik ölçüsü sayılmaz. Kanıt: FR-DASH-010, T63.
