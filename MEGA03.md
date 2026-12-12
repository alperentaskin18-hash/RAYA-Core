# REACTOR etkileşimi

Ana HUD'da tamamlanan işlem ve hatalar Konuşma ve işlem sonuçları alanında görünür. Teknik ayrıntılar son yapılandırılmış kaydı gösterir. PNG grafiklerinin önizlemesi kaydedilen dosyanın SHA-256 özeti doğrulandıktan sonra açılır. Metin belgelerinde önizleme sınırlıdır. Video kartı projeden üretilen temsili kareyi ve dosya konumunu gösterir. Harici dosya açma ve başka konuma kopyalama kullanıcı denetimindedir.

## Rotalar ve okuma yetkisi

Ayarlar → Etkileşim'de metin ve ses rotalarını ayrı seçin. Mevcut açık metin tercihi korunur. Yeni tercih girilmediyse, yapılandırılmış olduğunda metin için freegemini, ses için gemini-live kullanılır. Oturum süresi, cihazlar, dil, ses ve tuş ayarları onaya bağlanır. Metin için çıktı sınırında durma, yalnızca aynı rotada ve ek kota ayrılabilirse tek bir devam isteğine izin verir. Araç, görüntü ve yapılandırılmış yanıtlarda kısmi sonuç tamamlanmış sayılmaz.

HUD açık ve profil çevrimiçiyken daha önce keşfedilen kataloglar 300 saniyeden sonra yenilenir. İlk kez bir rotayı kullanırken AI Merkezi'nde Bağlan ve keşfet'i seçin. Keşif çıkarım için harcama kanıtı sağlamaz.

Google'ın tek kullanımlık erişim belirtecini kaydetmek otomatik yenileme için yeterli değildir. R.A.Y.A için kayıtlı **Desktop app** OAuth istemcisini kullanın. İstemci projede yetkili olmalı, hesabınız Gemini anahtarının sahibi olan sayısal proje için API anahtarı ve faturalandırma bilgilerini okuyabilmelidir. Bu işlem ödeme hesabı bağlamaz. Seçili profili kullanarak bir defa çalıştırın. Özel profil dizinleri için her komutta aynı `--profile` seçeneğini kullanın.

```powershell
python -m raya secret-set google-oauth-client
# Masaüstü istemciniz için Google bir istemci sırrı verdiyse
python -m raya secret-set google-oauth-secret
python -m raya cloud-google-login
```

Değerleri gizli giriş isteminde yazın. Tarayıcıda doğru Google hesabını seçin. AI Merkezi'ndeki **Google okuma izni** düğmesi de aynı oturumu başlatır. Salt okunur OAuth yetkisi, doğrulanmış hesap kimliği, anahtar/proje eşleşmesi ve faturalandırmanın kapalı olduğu kanıtı gereklidir. Yenileme yetkisi iptal edilmişse oturumu yeniden yetkilendirin. Kısayol ve dil tercihlerini değiştirmek için anahtarları yeniden girmek gerekmez.

## Yetki ve ses

MANUEL tek tek inceleme kullanır. AKILLI yalnızca izin verilen yerel işlemleri ve kullanıcının aynı içerik, tek rota, kimlik bilgisi ve bütçe için ayrıca önceden yetkilendirdiği sohbetleri otomatik çalıştırır. Yeni veri aktarımı veya harici konuma kaydetmek ayrı inceleme ister. OTOMATİK ek olarak, evrim düzeyi ve doğrulanmış izolasyon koşulları karşılanıyorsa sınırlandırılmış geliştirme görevini başlatabilir. Acil durdurma önceki yetkileri geçersiz kılar.

Ana ekrandaki mikrofon yerel ses kontrollerini açar. **Gemini Live** düğmesi seçili hesap ve cihazlara bağlı süreli bir oturum önerir. Kullanıcı onayından sonra gerçek PCM gönderilir. Varsayılan dil Türkçe, ses Charon'dur. Global tuşu etkinleştirmek için Ayarlar → Etkileşim'de seçin. F8 varsayılandır. Basılı tutma ve aç/kapat kipleri ayrı seçilir. Kayıt yalnızca izinli, etkin oturumda çalışır. Windows bir kısayolu ayıramazsa başka kombinasyon seçin. Mouse4 ve Mouse5 desteği sürücüye ve Windows kaydına bağlıdır.

## Doğrulama

```powershell
python -m unittest discover -s tests -v
python tools/evolution_acceptance.py live-fixture build/live-fixture
python tools/verify_package.py
```

SDK deneyi gerçek Google SDK türlerini ve bellek içi ses aygıtlarını kullanır. Hesap, hoparlör, mikrofon ve sistem genelindeki tuş olayları için fiziksel Windows kabulü gerekir. Linux sanal ekran ölçümü ve SDK çıktısı evidence/mega03 dizinindedir.
