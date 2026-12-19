# SIGNAL STATION

Lekka aplikacja PWA do cyfrowej komunikacji tekstowej i testowych sygnałów cyfrowych.
Nie wymaga konta ani logowania. Dane lokalne są przechowywane w przeglądarce danego urządzenia.

## Uruchomienie lokalne (Windows)

1. Zainstaluj Python 3.11+.
2. Rozpakuj projekt.
3. Otwórz PowerShell w folderze projektu.
4. Wykonaj:
   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   uvicorn app:app --host 127.0.0.1 --port 8000
   ```
5. Otwórz http://127.0.0.1:8000

## Instalacja jako aplikacja Windows

Uruchom aplikację w Chrome lub Edge przez HTTPS (albo localhost), a następnie użyj ikony instalacji w pasku adresu lub menu przeglądarki → Zainstaluj SIGNAL STATION.
Po instalacji aplikacja może uruchamiać się w osobnym oknie. Service Worker buforuje podstawowy interfejs do pracy offline.

## Tryby

- **Offline**: lokalne notatki/wiadomości i testowy generator sygnału w tym urządzeniu. Dane pozostają w IndexedDB przeglądarki.
- **Online**: połączenie z serwerem i wymiana wiadomości tekstowych w pokoju. Serwer nie wymaga konta. Każdy, kto zna nazwę pokoju, może do niego dołączyć, więc nie używaj poufnych danych.

## Ważne ograniczenie

Tryb offline sam w sobie nie łączy różnych urządzeń. Bez internetu można wymieniać wiadomości między urządzeniami tylko wtedy, gdy zostanie dodany osobny kanał łączności, np. lokalna sieć Wi-Fi/LAN i uruchomiony w niej serwer. Ten starter obsługuje offline na jednym urządzeniu oraz online przez serwer.

To jest komunikacja cyfrowa w aplikacji, a nie nadajnik/odbiornik fal radiowych. Nie wysyła sygnałów RF.
