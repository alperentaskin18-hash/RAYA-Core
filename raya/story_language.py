"""Authored Turkish caption tracks for the supported procedural settings."""

CAPTIONS = {
    "space": [
        "İstasyondan ses gelmiyor.",
        "Mira yedek vericiyi kaldırıyor.",
        "Sol kraterin kıyısını işaret ediyor.",
        "Bir sıçrayışla yarığı geçiyorlar.",
        "Verici tepeye ulaşıyor.",
        "Dünya’dan yanıt geldi!",
    ],
    "tides": [
        "İskele nereye gitti?",
        "Su çizgisine bak.",
        "Önce şamandıra yükseldi.",
        "İkinci çizgi kayboldu.",
        "Kıyı içeri çekiliyor.",
        "Aynı liman, iki saat.",
        "Ay’ı izle.",
        "Çekim suyu kaldırır.",
        "Dünya dönüyor.",
        "Tepe körfeze ulaştı.",
        "Ölçek zamanı tutar.",
        "Ay yoluna devam eder.",
        "Şimdi basamaklara bak.",
        "Su bir an duruyor.",
        "İlk basamak göründü.",
        "Kaya suyun üstünde.",
        "Halat gevşedi.",
        "Kum yeni bir iz taşıyor.",
        "İki izi birleştir.",
        "Tepe önce geldi.",
        "Çukur sonra geçti.",
        "Döngü sürüyor.",
        "İskele yerinden oynamadı.",
        "Hareket eden denizdi.",
    ],
    "storm": [
        "Son ışık sırta vuruyor.",
        "Rüzgâr çamların arasına iniyor.",
        "Vadi yağmurda kayboluyor.",
        "Şafak yeniden tepede.",
    ],
}
STORIES = {
    "teleskop": (
        "space",
        "ilk-isik",
        "İlk ışık",
        [
            "Ay görünmüyor!",
            "Mira merceği kaldırıyor.",
            "Sol gökyüzünü işaret ediyor.",
            "Gölgeyi aşmak gerek.",
            "İkisi teleskobu çeviriyor.",
            "Ay artık odakta.",
        ],
    ),
    "deniz feneri": (
        "tides",
        "kiyi-isareti",
        "Kıyı işareti",
        [
            "Kıyı karardı mı?",
            "Ufukta bir parıltı.",
            "Fener yeniden döndü.",
            "Işık dalgayı geçti.",
            "Bir tekne kıyıyı buldu.",
            "Sonraki nöbet başlıyor.",
        ],
    ),
    "sis": (
        "storm",
        "sis-gecidi",
        "Sis geçidi",
        [
            "Geçit bir anda silindi.",
            "Çamların gölgesi yol gösteriyor.",
            "Sis çekilirken vadi açılıyor.",
            "Işık karşı yamaca ulaştı.",
        ],
    ),
}
TITLES = {
    "space": "Ay’da bağlantı",
    "tides": "Bir gelgit, iki saat",
    "storm": "Yağmurdan önce",
}
