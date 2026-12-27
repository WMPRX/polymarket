#!/usr/bin/env bash
# Son surumu indirir, botu ve paneli baslatir. Kayitlar (data/) korunur.
set -euo pipefail
cd "$(dirname "$0")"
if [ "${1:-}" != "--indirme" ]; then git pull --ff-only; exec bash "$0" --indirme; fi

if ! grep -qs '^PANEL_PORT=' .env; then
  for p in 8080 8090 8181 8585 0; do
    [ "$p" = 0 ] && { echo "Bos port bulunamadi; .env dosyasina PANEL_PORT=... yaz."; exit 1; }
    (exec 3<>"/dev/tcp/127.0.0.1/$p") 2>/dev/null || break
  done
  echo "PANEL_PORT=$p" >> .env
fi
port=$(grep '^PANEL_PORT=' .env | tail -1 | cut -d= -f2)

docker compose up -d --build
echo "Panel bekleniyor..."
ok=""
for _ in $(seq 30); do
  if docker compose exec -T web python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8080/health', timeout=3)" 2>/dev/null; then ok=1; break; fi
  sleep 1
done
docker compose ps
[ -n "$ok" ] || { echo "Panel acilmadi. Son satirlar:"; docker compose logs --tail 30 web; exit 1; }
echo
echo "Panel : http://SUNUCU_IP:$port   (bu makinenin adresleri: $(hostname -I 2>/dev/null || true))"
if grep -qs '^PANEL_SIFRE=.' .env; then echo "Sifre : .env dosyasindaki PANEL_SIFRE"; else echo "Sifre : $(docker compose exec -T web cat data/panel-sifresi.txt)"; fi
echo "Adres acilmazsa sunucu saglayicinin guvenlik duvarinda TCP $port portunu ac."
