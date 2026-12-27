# Polymarket futbol botu (yalnızca sanal işlem)

Beş büyük ligde canlı maç sonucu (1X2) olasılığını hesaplar, Polymarket fiyatıyla karşılaştırır ve **sanal** parayla işlem yapar.
Depoda gerçek emir gönderen kod, cüzdan veya özel anahtar yoktur.

## Önce sonucu oku: henüz kanıtlanmış bir avantaj yok

Ayarlar 2025–26 sezonunda seçildi, sonra kilitlenip 2026–27 sezonunda **bir kez** denendi. Fiyatlar gerçek Polymarket işlemleri, komisyon %5 oranıyla.

| Strateji | Ayar sezonu 2025–26 | Son sınav 2026–27 | %95 aralık (son sınav) |
|---|---|---|---|
| Karışım (0,5/0,5), eşik 2 sent, taker (`config.json`) | +%4,0 (284 işlem) | **−%7,9** (160) | −24,8 … +11,5 |
| Yalnız model, eşik 3 sent, taker | +%4,1 (700) | **−%7,4** (354) | −18,0 … +3,3 |
| Karışım, eşik 2 sent, limit emir (maker) | −%1,6 (1047) | **−%10,7** (458) | −20,0 … −1,3 |

Tahmin kalitesi (logloss, düşük iyi; korumalardan geçen anlar): 2025–26 model 0,5051 / piyasa 0,5049; 2026–27 model 0,4460 / piyasa 0,4441.
Model piyasa **kadar** iyi, daha iyi değil. Başabaş tahmin, komisyon ve makas yüzünden zarar demektir. **Gerçek parayla kullanma.**

### Backtest'te düzeltilen tuzak
İlk sürüm +%50 getiri gösteriyordu; sahteydi. ESPN'in son kaydında VAR'ın iptal ettiği goller yoktur, backtest iptali önceden "biliyordu".
Maç düzeyinde fiyat sıçraması koruması ve golden sonra 5 dk bekleme bu sızıntıyı kapatır; canlı motor da aynı korumaları kullanır.

### Bilinen sınırlar
- Backtest dolumu, sinyalden 3–18 sn sonraki ilk gerçek işlemin fiyatıdır; geçmiş emir defteri derinliği yoktur. Canlı bot gerçek deftere göre doldurur.
- 5 dk aralığı backtest'te işlemlerden (%2–98), canlıda orta fiyattan (en düşük–en yüksek) ölçülür.
- ESPN resmi/garantili bir API değildir. Piyasa golü ESPN'in olay saatinden ortanca 2 sn sonra fiyatlıyor; hız yarışı bu veriyle kazanılamaz.
- Canlı motor henüz oynanan bir maçta uçtan uca denenmedi; testler ve maç öncesi canlı bağlantılarla doğrulandı.

## Çalıştırma

```bash
pip install -r requirements.txt
python -m pytest -q
python -m polybot live --bankroll 1000    # data/live.db'ye yazar, Ctrl+C ile durur
python -m polybot report                  # işlemler, K/Z ve 10 dk sonraki fiyata göre avantaj
```

GitHub: **Actions → Sanal bot → Run workflow**. Kasa ve kayıtlar çalıştırmalar arasında önbellekle taşınır, `live-db` olarak da indirilebilir.
Önbellek kalıcı arşiv değildir (kullanılmazsa silinir). Özel depoda Actions dakikaları kotandan düşer; sürekli çalıştırma için küçük bir sunucu daha uygundur.

## Yapı

| Dosya | Görev |
|---|---|
| `polybot/model.py`, `params.json` | Dakika, skor durumu ve kırmızı karta bağlı Poisson modeli; maç öncesi fiyatla başlar |
| `polybot/strategy.py`, `config.json` | Komisyon, sinyal, çeyrek Kelly, limitler |
| `polybot/engine.py` | Sanal emir, gecikme, defter derinliği, risk, sonuçlandırma |
| `polybot/live.py` | Emir defteri ve skor WebSocket'leri, ESPN, kayıt |
| `scripts/` | Veri indirme, eğitim, backtest |

Risk sınırları: maç başına kasanın %1'i ve tek pozisyon, toplam açık risk %10, günlük zarar %5. Skor kaynakları çelişirse, veri bayatlarsa ya da fiyat sıçrarsa işlem yapmaz.

## Sonuçları yeniden üretme

```bash
python scripts/download_fixtures.py espn & python scripts/download_fixtures.py pm & wait
python scripts/download_fixtures.py link
python scripts/download_history.py trades & python scripts/download_history.py events & wait
bash scripts/download_odds.sh && python scripts/train.py
python scripts/build_snapshots.py 2025 && python scripts/backtest.py 2025 && python scripts/evaluate.py 2025 temiz
```
2026 sezonu artık "görülmüş" sayılır: yeni bir fikrin temiz sınavı ancak bundan sonra oynanacak maçlarla yapılabilir.
