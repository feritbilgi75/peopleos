# PeopleOS soru-cevap notları (5 dakika)

Kural: soruyu konusu kimdeyse o yanıtlar (bölüşüm önerisi `DEMO_SCRIPT.md` §1). Cevap 30–45 saniye; önce düz cevap, sonra kanıt (dosya, test adı, tarih). Bilmediğimiz şeyi "ölçmedik" ya da "doğrulamadık" diye söyleriz; rakam uydurmayız. Hoca İngilizce sorarsa cevap İngilizce; aşağıdaki İngilizce cümleler doğrudan söylenebilir.

Kaynaklar: rapor `docs/report/PeopleOS_Report.pdf` (10 Aralık güncellemesi), `README.md`, `docs/benchmarking/*` (10 Aralık), `docs/testing/TEST_REPORT.md` (10 Aralık), `benchmarks/results/SUMMARY.md`, uyum denetimi (9 Aralık 2026). Sayılar (10 Aralık sayımı): 103 tablo, 284 REST işlemi, 22 port, 52 izin, 12 ADR, 20 Alembic revizyonu, 14 kalite senaryosu, tehdit modeli T1–T53.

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
Hayır, varsayılan olarak değil. Kurallar soruyu bir niyete ayırır, kapsam kontrolü başkasının maaş/izin sorusunu reddeder, kod yalnız oturumdaki kişinin verisini okur, politika metni BM25 ile aranır (rol filtresi veritabanında), alıntı koruyucusu getirilmemiş kaynağı siler, cevap şablonla kurulur. İsteğe bağlı OpenAI uyumlu bir adaptör var: 8 sn zaman aşımı, hata olursa şablon cevap. Bu adaptör yalnız sahte taşıyıcıyla test edildi; gerçek bir model hiç çağrılmadı. Kanıt: rapor §5.7, Listing 5, ADR-007, ADR-011.
*EN:* "By default it is rule-based with lexical retrieval. An optional model adapter exists, tested only with a fake transport. Authorization happens before retrieval, in plain code, outside any model."

**8. Bir LLM bağlansanız veri sızar mı?**
Tasarım modele en az veriyi gönderir: soru, sorana ait gerekli bilgiler ve bir politika parçası; kimlik numarası ve kimlik bilgisi yok. Kaydeden sahte taşıyıcı bunu test ediyor (QAS-PRIV-3, `test_copilot_domain.py`). Yetki kararını model vermez. Sınır: gerçek bir sağlayıcıyla denenmedi, devre kesici yok (rapor §9.3).

**9. Ayrılma (attrition) modeli gerçekte ne?**
Saf Python ile yazılmış lojistik regresyon (ML kütüphanesi yok), 7 işle ilgili özellik. Korunan nitelik adını içeren özellik bir koruyucu tarafından reddedilir. Geçmiş ayrılanlarla eğitilir, ayrılmış satırlarda test edilir. Test AUC 0,60'ın altındaysa model etkinleştirilemez; aynı anda tek model etkindir. Her skor üç en büyük nedeni düz cümleyle gösterir; skoru yalnız İK yöneticisi görür, her görüntüleme denetlenir, bir insan not yazarak karar kaydeder; hiçbir şey otomatik olmaz. Veri sentetik: AUC boru hattının çalıştığını gösterir, gerçek insanlar hakkında doğruluk iddia etmez. 10 Aralık'ta bir adalet bloğu eklendi; FR-ATTR-009 yine de kısmi sayılıyor, ayrıntı için REQUIREMENTS.md. Kanıt: rapor §5.6, Listing 4, `test_activation_refused_below_auc_floor`.

**10. Rol eşleştirme ve CV skoru nasıl çalışıyor?**
Rol eşleştirme: her beceri için gereken seviye (1–5) ve ağırlık, toplam 100 üzerinden; ekranda beceri başına puan, açık ve önerilen kurs görünür. CV taraması: anahtar kelime sayımı, skoru veren terimler gösterilir. İkisi de kişisel nitelik kullanmaz; öneri bir insan kabul ya da ret edene kadar öneridir, öneriyi oluşturan kişi onu inceleyemez (403 ve denetim). 10 Aralık'ta işe alım önerisi ve işgücü tahsisi de eklendi; kural aynı: öneri bir insan karar verene kadar öneridir. Kanıt: ADR-007, `test_proposer_cannot_review_their_own_recommendation`.

## Güvenlik ve gizlilik

**11. Veri gizliliğini nasıl sağlıyorsunuz?**
Dört katman: (1) alan düzeyinde azaltma: bir meslektaşın profili yalnız temel alanları döner (QAS-PRIV-1); (2) yetki iki kontrolle: rol izni ve sahibi modülün kaynak politikası (öz, raporlama hattı, İK); (3) küçük grup gizleme: 5 kişiden az grup gösterilmez, çıkarma saldırısına karşı eş hücre ya da toplam da gizlenir; (4) loglar izin listesiyle yazılır: parola, token, maaş ya da istek gövdesi loglanmaz. Tüm veri kurgusaldır ve seed'den gelir. Mevzuat uyumu (KVKK/GDPR) için bir değerlendirme yapmadık; "uyumluyuz" denmez.

**12. Denetim zinciri sahteciliği engelliyor mu?**
Engellemez, ortaya çıkarır. Her kayıt bir öncekinin özetini taşır; bir satır değişir ya da silinirse doğrulama ilk kırık halkayı gösterir. Harici bir çapa yok; tüm tabloyu baştan yazabilen bir yönetici zinciri yeniden üretebilir. Bu sınır raporda yazılı (§9.3). Kanıt: `test_audit_chain.py`.

**13. Giriş güvenliği nasıl?**
Project #1'den uyarlandı: scrypt (N=2^14, r=8, p=1), 5 başarısız denemede 15 dakika kilit (sayım satır kilidi altında), bilinmeyen e-posta için sahte özet hesabı (zaman eşitleme), her hata için aynı 401. TOTP ikinci faktörü taşınmadı; üretim için öneriyoruz. Bilinen bedel: biri başkasının hesabını yanlış parolayla kilitleyebilir.

## Performans ve ölçek

**14. Sistem ölçeklenir mi?**
API süreci bellekte oturum tutmaz, yani birden çok kopya yük dengeleyici arkasında çalışabilir. Bugünkü engeller: giriş oran sınırlayıcısı, metrikler ve Copilot sınırı tek süreç içinde (üretimde Redis ve OpenTelemetry gerekir); 5.000 çalışanda rol eşleştirme 1,1–1,4 sn sürüyor (hedef 300 ms, karşılanmadı); onay kutusunda N+1 sorgusu var. 10 Aralık ölçümünde Modül 2 ve 3, 100 kullanıcıda hedefi tutmuyor. Gösterge panosu hızlandırıldı (ısınmış tek istek 1,4–1,5 sn'den 0,12–0,35 sn'ye) ama Locust'ta tek kullanıcı p95 2,1 sn; kalan darboğaz ayrılma skorları ve özeti. Ölçtüğümüz: 100 okuyucuda p95 5–13 ms. Sınırı ölçmedik: kapalı yük, düşünme süresi var.

**15. Benchmark'ın sınırları neler?**
İki ölçüm var. (1) Run 4, 24 Kasım: Apple M2 Pro, PostgreSQL 16, 4 işçi, 5.000 kurgusal çalışan, platform ve Modül 4; 100 okuyucuda p95 5–13 ms, 50 Modül 4 kullanıcısında 8–44 ms, 15.497 istekte 0 hata. (2) Run 6, 10 Aralık: Windows dizüstü, PostgreSQL 16.2, 4 işçi, 1.218 kurgusal çalışan, Modül 1–3; 100 kullanıcıda Modül 1 %0,27 hata ve 11 uçtan 9'u p95<300 ms; Modül 2 hatasız ama p95 760–1.400 ms (hedef tutmuyor); Modül 3 (run 7, pano hızlandırması sonrası, aynı kurulum): 100 kullanıcıda 1.235 istekte 0 hata (run 6'da %1,4), tüm Modül 3 istekleri p95 11.000 ms (hedef 300 ms; tutmuyor). Gösterge panosu: ısınmış tek istek 1,4–1,5 sn'den 0,12–0,35 sn'ye indi (yaklaşık 4 kat; çıktı birebir aynı, 3 eşdeğerlik testi), Locust'ta tek kullanıcı p95 2.100 ms, 100 kullanıcıda p95 13–18 sn. QA-PERF-008 (5.000 çalışanda p95<500 ms) ölçülmedi ve tutmuyor. Kalan darboğaz: ayrılma skorları ve özeti. Run 6 hatalarının hepsi 503: PostgreSQL'in varsayılan 100 bağlantısı, 4 işçi × (20+20) havuzun isteyebileceği 160'tan az; bu bir çıkarımdır, farklı ayarla test edilmedi. Run 5 (SQLite, tek işçi) en kötü durumdur, hedef dağıtım değildir. Run 6 profilinde pano zamanı SQL değil Python döngüleriydi (N+1 yok); hızlandırma bunu hedefledi. Ortak sınırlar: yük üreticisi, sunucu ve veritabanı aynı makinede; senaryolar birer kez koştu; işçi kapalıydı. Pazar karşılaştırması: beş satıcı (Workday, SAP SuccessFactors, BambooHR, HiBob, Rippling), dört modül, yalnız satıcıların kendi sayfalarındaki beyanlar; SAP sayfaları 403 verdi, SAP sütunu ince. Satıcılar gecikme yayınlamadığı için hız karşılaştırması yok.

## Test ve süreç

**16. CI ve testler hakkında ne söyleyebilirsiniz?**
10 Aralık (SQLite, main 11e3ff6): backend 2.169 test toplandı, 2.160 geçti, 9 atlandı, 0 başarısız (analytics 421 test; 3 yeni pano eşdeğerlik testi dahil); Vitest 690 test (57 dosya); Playwright 78/78 (15 dosya), gerçek seed ile iki tam koşu (6,3 ve 6,6 dk). PostgreSQL tam koşusu 28 Kasım tarihli ve yenilenmedi: 2.032 testten 2.030 geçti, 2 atlandı (pytest özet basmadı, noktaları saydık). Satır kapsamı %97,7 de 28 Kasım tarihli, yenilenmedi. Test adları gereksinim kimliği taşır; katalogdaki 950 test adının 950'si dosyasında var (9 Aralık denetimi). Kodu bilerek bozduk, sekiz değişikliğin hepsini testler yakaladı (24 ve 28 Kasım). Dürüst sınır: CI'nin son koşusu 27 Kasım, Modül 1–3'ü kapsamıyor.

**17. Docker ile çalışıyor mu?**
Compose dosyası ve iki imaj tanımı var; CI'daki Docker smoke testi 27 Kasım'da geçti, ama bu Modül 1–3 eklenmeden önceydi. Ekip kendi makinesinde `docker compose up` hiç çalıştırmadı. Bu yüzden demo yerel yolla yapıldı. README ile rapor arasındaki fark budur: README CI sonucunu, rapor kendi makinemizde çalıştırmadığımızı söyler.

## Kapsam ve özellikler

**18. Hangi özellikler kısmi ve neden?**
10 Aralık durumu: 19 alt özelliğin hepsi kodda. 175 yaprak gereksinimden 170 uygulandı, 4 kısmi, 1 yapılmadı. Kısmi: FR-TIME-006 (izin defteri eşzamanlılık kanıtı yalnız PostgreSQL'de), FR-TIME-009 (izin talebi), FR-ESS-008 (mobil: kurulabilir duyarlı web, yerel uygulama ve service worker yok), FR-ATTR-009 (ayrılma modeli adaleti). Yapılmayan: FR-FORECAST-009 (kayıtlı tahminler için çift kayıt koruması). Bilinen sınırlar: Copilot kural tabanlı; belge işleme yalnız .txt ve .csv okur; giriş e-postası değişmez; erişim yönetimi yalnız kayıt tutar, gerçek bir sisteme bağlanmaz; ayrılma modeli sentetik veriyle eğitilir; bordro oranları kurgusaldır. 10 Aralık'ta kapananlar: fazla mesainin bordroya yansıması, aday verisinin silinmesi, belge işleme ve departman onay kuyruğu, işe alım önerisi ve işgücü tahsisi, self-servis ad/e-posta değişikliği talebi, kurulabilir web uygulaması, ayrılma modeli için adalet bloğu, iç terfinin Modül 1 kaydını güncellemesi. Kısmi satırların gerekçesi için `docs/requirements/REQUIREMENTS.md`'ye bakın.

**19. Mobil portal ne?**
Ayrı bir yerel mobil uygulama yok. Self-servis ekranları duyarlı web: 390 px genişlikte "My HR", "My time", ekip ve profil ekranları test edildi (ekran görüntüleri 34–37). Kurulabilir web uygulaması 10 Aralık'ta eklendi: ana ekrana eklenebilir; service worker yok, yani çevrimdışı çalışma yok. FR-ESS-008 bu yüzden "kısmi". Pazardaki ürünlerin yerel mobil uygulamaları bizden çok ileride.

**20. Kapsam neden değişti, hocanın mesajı ne?**
İlk metin "Implement only Marketing Automation Module" diyordu; dört modülün hiçbiri bu adı taşımıyor. 24 Kasım'da bunu Modül 4 olarak okuduk ve RC-001 olarak kaydettik. 27 Kasım'da hoca dört modülün de yapılması gerektiğini yazdı; 28 Kasım'da Modül 1–3 yapıldı. 1 Aralık tarihli güncel metin "Implement the whole HRM." diyor. Depoda yalnız ekibin mesaj kopyası var, orijinal değil.

**21. İş bölümü nasıl yapıldı?**
Mimari birimlere göre 12 birim, sabit tohumlu rastgele çekilişle dağıtıldı; her üye üç birimin sahibi, üç birimin gözden geçiricisi; kimse kendi birimini gözden geçirmez (`docs/report/assign_work.py`, rapor Tablo 9). Bu bir sahiplik planıdır; kimin hangi satırı yazdığının kaydı değildir. Kişisel katkı sorulursa her üye kendi deneyimini kendisi anlatır; bu belge kimsenin katkısını iddia etmez.

**22. Bir sonraki adımınız ne olurdu?**
Raporun sırası (§9.4): Compose'u Docker'la çalıştırıp dört modülü kapsayan temiz bir CI koşusu; her değişiklikten sonra PostgreSQL paketi ve kapsam; açık gereksinim satırlarını kapatmak; rol eşleştirme verisini tek sorguda yüklemek ve gösterge panelini ölçmek; ikinci giriş faktörü, oturuma bağlı CSRF token'ı ve Redis'e taşınan oran sınırlayıcılar; e-posta bildirimi ve outbox yaşı için alarm.
