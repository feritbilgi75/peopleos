# Teslim e-postası şablonu / Submission e-mail template

CS411 Project #2 (PeopleOS). Bu dosya bir şablondur: gönderilmiş bir e-posta değildir. `[...]` ile işaretli yerleri ekip doldurur. E-posta adresleri ve Section TA adresi bu depoda yoktur; uydurulmadı.

This file is a template, not a sent e-mail. The team fills every place marked `[...]`. This repository holds no e-mail address of any member and no Section TA address, so none was invented.

## Son tarihler / Deadlines

| Ne / What | Son tarih / Due |
|---|---|
| Rapor (PDF) ve kod / Report (PDF) and code | 11 Aralık 2026, 23:59 / 11 Dec 2026, 23:59 |
| Sunum slaytı / Presentation slides | 12 Aralık 2026, 23:59 / 12 Dec 2026, 23:59 |

## Alıcılar / Recipients

- altunel@bilkent.edu.tr
- [Section TA adresi: ekip doldurur] / [Section TA address: the team fills this in]

## Konu / Subject

```
CS411 p#2 submission - [Ad][Soyad]
```

`[Ad][Soyad]` = e-postayı gönderen üyenin adı ve soyadı. / The first and last name of the member who sends the e-mail.

## Gövde / Body

```
Dear Instructor and TA,

We submit Project #2 (PeopleOS) of CS411. The team:

Mert Okhan İbrahimağaoğlu - [e-posta yazın] - 22201699
Hüseyin Deniz Kurtulan - [e-posta yazın] - 22203720
Burakhan Kaldırım - [e-posta yazın] - 22201808
Ferit Bilgi - [e-posta yazın] - 22102554

Attached: the report (CS411_Project2_Report.pdf) and the code
(CS411_Project2_Code_peopleos.zip). The README.md is at the root of the
zip, in the folder peopleos/. It explains how to run the system and
where the tests are.

[Repository link instead of the zip, if the team decides so: [bağlantı yazın].
The README.md is at the root of the repository.]

The presentation slides follow by 12 December 23:59.

Best regards,
[Ad] [Soyad]
```

Türkçe karşılığı (isteğe bağlı) / Turkish version (optional):

```
Sayın Hocam ve Asistan,

CS411 Project #2 (PeopleOS) teslimimiz ekte. Ekip:

Mert Okhan İbrahimağaoğlu - [e-posta yazın] - 22201699
Hüseyin Deniz Kurtulan - [e-posta yazın] - 22203720
Burakhan Kaldırım - [e-posta yazın] - 22201808
Ferit Bilgi - [e-posta yazın] - 22102554

Ekler: rapor (CS411_Project2_Report.pdf) ve kod (CS411_Project2_Code_peopleos.zip).
README.md zip içinde peopleos/ klasörünün kökündedir; çalıştırma ve test
yerlerini anlatır.

Sunum slaytı 12 Aralık 23:59'a kadar gönderilecektir.

Saygılarımla,
[Ad] [Soyad]
```

Ad ve öğrenci numaraları `docs/report/main.tex` kapağından alındı. Numaraların doğruluğunu ekip teyit eder; bu depo kanıtlayamaz. / Names and student numbers come from the cover of `docs/report/main.tex`. The team confirms that the numbers are right; this repository cannot prove them.

## Ekler / Attachments

| Dosya / File | Not |
|---|---|
| `CS411_Project2_Report.pdf` | Yalnızca PDF. Başka rapor biçimi eklenmez. / PDF only. No other report format. |
| `CS411_Project2_Code_peopleos.zip` | Kod paketi. Depo dosyalarından üretilir; `.env`, `.git`, `node_modules`, `.venv` ve veri tabanı dosyaları girmez. `peopleos/README.md` kökte olmalı. / The code package, built from the repository files; no `.env`, `.git`, `node_modules`, `.venv` or database files. `peopleos/README.md` must be at the root. |
| (ya da / or) depo bağlantısı | Depo görünürlüğü kullanıcının kararıdır (bkz. PROJECT_STATUS.md, Pending 4). Hocanın erişemediği bir bağlantı geçerli teslim sayılmaz; zip daha güvenlidir. / Repository visibility is the user's decision (see PROJECT_STATUS.md, Pending 4). A link the instructor cannot open is no delivery; the zip is safer. |

## Göndermeden önce kontrol listesi / Checklist before sending

- [ ] Konu tam olarak `CS411 p#2 submission - [Ad][Soyad]` biçiminde ve gönderenin adı yazılı. / Subject has the exact form and the sender's name.
- [ ] Alıcılarda `altunel@bilkent.edu.tr` ve Section TA adresi var. Section TA adresi ekipçe dolduruldu. / Both recipients are there; the Section TA address is filled in.
- [ ] Dört üyenin hepsi gövdede: ad, soyad, e-posta, öğrenci numarası. Köşeli parantez kalmadı. / All four members are in the body with name, e-mail and student number. No bracket is left.
- [ ] Öğrenci numaraları ekipçe teyit edildi. / The team confirmed the student numbers.
- [ ] Rapor PDF'i `CS411_Project2_Report.pdf` adıyla ekte, yalnızca PDF. Sayfa sınırı aşılmadı (kapak dahil 30 sayfa). / Report PDF attached under that name, PDF only, page limit kept (30 pages including the cover).
- [ ] Rapor PDF'i son sürüm: kapak tarihi, sayılar (tablo, işlem, port) ve kapsam metni güncel. / Report PDF is the latest version: cover date, counts and scope text are current.
- [ ] Kod zip'i en son commit'ten üretildi; belgeler son hâlinde (README, PROJECT_STATUS, TEST_REPORT). `README.md` zip kökünde. / Code zip built from the latest commit, with the final documents; `README.md` at the zip root.
- [ ] Zip içinde `.env`, gerçek sır, `.git`, `node_modules`, `.venv`, `.db` yok. / No `.env`, real secret, `.git`, `node_modules`, `.venv` or `.db` in the zip.
- [ ] Depo bağlantısı kullanılacaksa depo hocaya açık. / If a repository link is used, the repository is open to the instructor.
- [ ] Son tarih: rapor ve kod 11 Aralık 23:59. / Deadline: report and code 11 Dec 23:59.
- [ ] Slayt (`docs/presentation/slides.pdf`) 12 Aralık 23:59'a kadar ayrıca gönderilecek; sayılar raporla aynı. / Slides are sent separately by 12 Dec 23:59; the numbers match the report.
- [ ] Gönderilen e-postanın bir kopyası ekipte saklandı. / The team keeps a copy of the sent e-mail.
