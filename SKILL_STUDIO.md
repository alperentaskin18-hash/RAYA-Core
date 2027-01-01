# R.A.Y.A. · Yetenek atölyesi

Windows'ta Python 3.11 veya 3.12 ve Tk kuruluysa kaynak ZIP'ini ayrı klasöre çıkarıp RAYA_Studio.pyw dosyasına çift tıklayın. Bu giriş etkin R.A.Y.A. profiliyle açılır. Gerekirse onayınızla PyPI'dan bağımlılıkları kullanıcıya özel Studio ortamına kurar. Genel Python ortamınıza paket eklemez. İlk kurulum için internet gerekir. ZIP ile otonom kaynak geliştirme yapılamaz, bu özellik bir Git çalışma kopyası ve ek koşullar gerektirir.

Uygulama zaten açıksa Studio → Yetenek atölyesi · 12 üzerinden bir araç seçin. Düzenlenebilir örneği değiştirip Çalıştır'a basın. Örnek girdiler gerçek performans sonucu değildir. Yerel uyarlamalar harici komut veya eklenti indirmez. Her aracın GitHub'daki SKILL.md kaynağı, sabit sürümü ve lisansı "Kaynak ve lisans" görünümünde çevrimdışı okunur. Dış kılavuzlardaki kurulum talimatları otomatik yürütülmez.

## Geliştirme

- Coding Quality Loop yerleşik weather, percent ve lines sözleşmelerindeki güvenilir beklenen değerleri kullanarak verilen aday çıktılarını karşılaştırır. Eksik örnekler PARTIAL olur.
- Mneme için proje ve dal adına göre yerel notları saklayın. Arama için note alanını boş bırakın. RAYA-Core / main görünümünde otonom doğrulama kayıtları hedef ve Git sürümü bilgisiyle gösterilir. Kaynak kodu ve oturum metinleri otomatik kaydedilmez.
- Improve için önce Hedef ve yetki ayarları bölümünde mevcut otonom sistemi yapılandırın. Çalıştır mevcut izinlerle sınırlı bir tur başlatır. Her yetkili hedef için en fazla bir çevrim bütçesi ayrılır. Mevcut kilit, zaman, kaynak ve izolasyon kuralları geçerlidir. Durdurma adım sınırında uygulanır. Zaten etkinleştirilmiş zamanlanmış görevleri durdurmak için Otonom geliştirme panelini kullanın. Windows’ta Git, WSL ve model gereksinimleri [burada](AUTONOMOUS.md). Birleştirme ve gönderme yapılmaz.
- Codebase Map yerel Python paketinde ve kaynak kopyasındaki tests klasöründe tanım, içe aktarma ve olası çağrıları satır numarasıyla bulur. Dinamik çağrılar kesin olarak çözülemez.
- Skillcheck yerel sözcük yönlendiricisini beklenen araçlarla karşılaştırır. Skill Eval aynı görev kimliğiyle sağlanan iki çıktıyı beklenen JSON ile karşılaştırır. Yerel A/B örneği yükle düğmesiyle 1–5 görev için id, task, skill ve expected değerlerini girin. skill için quality, memory, improve, map, check, eval, delta, video, voice, web, design veya qa seçin. Açık onayla her görev iki kez aynı yerel modelde çalışır. Bir çağrıya kılavuz alıntısı eklenir. Beklenen yanıt modele gönderilmez. JSON eşitliği, süre ve girdi/çıktı toplam token sayısı raporlanır. Bu deney kılavuz etkisini ölçer. Harici model çalıştıran orijinal CLI'lar kullanılmaz.
- DeltaReceipt iki ayrıntılı unittest raporu veya iki vaka sözlüğü okur. Eski hata, yeni hata, düzeltilen, atlanan ve eksik vakalar ayrıdır. Eşleşmeyen raporlarda sonuç sınırlıdır.

## Medya ve web

- Video Director ve Ctrl-H için studio bağımlılıkları (Pillow ve PyAV) gerekir. Yeni MP4 adı seçin. Sahneler yerelde çizilir. 30 fps, 540×960, 1080×1920, 1920×1080 ve 320×480 kullanılabilir. Anlatım için mono/stereo 16 bit PCM WAV seçin. Sahne süreleri sözcük sayısıyla tahmin edilir. Konuşma tanıma ve otomatik dublaj yapılmaz.
- Universal Web Dev ve UI Lab Lite, başlık, tanıtım ve kartlardan üç yerleşim oluşturur. Seçili temayı kendi başına çalışan tek bir HTML dosyasına kaydeder. Sunucu veya yayınlama gerekmez.
- Open QA, HTML dosyasını ağ erişimi olmadan denetler. Tarayıcı ölçümü studio veya webqa ile gelen Playwright ve Windows'ta Edge, Linux'ta Playwright Chromium veya Google Chrome gerektirir. Betikler kapalıyken 390 ve 1280 px genişlikte taşma ve incelenecek düğmeleri raporlar. Canlı uygulama işlemlerini kapsamaz.

## Sınırlar

Kurulum ekleri değiştiğinde uygulamanın Python ortamını güncelleyin. Eski kurulumlarda PyAV yoksa video işlevi hata bildirir. Kaynak klasörüne kopyalamak tek başına bağımlılıkları yüklemez. Dosyalar yeni adla, aynı dizinde ve sabit bağlantı destekleyen dosya sisteminde oluşturulur.

Modelden görüş al seçeneği onayınızla kısa alıntıları ve sorunuzu yalnızca yerel Ollama servisine gönderir. Gönderilecek metin önceden gösterilir. Uygun kurulu Qwen modeli ve bellek sınırı gerekir. Durdur yanıt beklenirken sonucu iptal eder. Model yanıtı kod olarak yürütülmez. Yerleşik eylemler ayrı Python uyarlamalarıdır. Harici repoların bütün komutlarını, servislerini veya referans dosyalarını paketlemez. Orijinal metinler ve MIT bildirimleri raya/skill_guides.json içindedir. Örnek video, ses, marka veya görsel alınmadı.
