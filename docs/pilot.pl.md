# Protokół pilotażu

[English](pilot.md) · **Polski**

Pilotaż jest ostatnim warunkiem wersji 1.0 (rozdział 1 planu, warunek 7):
dwa tygodnie codziennej nauki w dwóch lub trzech językach, w czacie
i w terminalu, kończą się bez otwartego błędu blokującego. Pilotaż odbywa
się na wersji 1.0.0-rc.4.

## Przed pierwszą sesją

- **VocabBot 1.0.0-rc.4** zainstalowany jako wtyczka w Claude Code (oraz
  w Codex CLI, jeśli pilotaż obejmuje Codexa) i jako program `vocabbot`
  (`uv tool install vocabbot`, z PyPI). Wersję pokazuje `vocabbot --version`.
- **Folder nauki poza repozytorium**, najlepiej w folderze synchronizowanym,
  na przykład `OneDrive/VocabBot`. Folder nauki nigdy nie trafia do
  repozytorium.
- **Python 3.10 lub nowszy** w ścieżce PATH; `python --version` odpowiada.
- **Ten plik i plik notatek** obok siebie, według szablonu poniżej.

## Scenariusze

| # | Scenariusz | Prośba albo polecenie | Co sprawdzić |
|---|---|---|---|
| 1 | Konfiguracja z testem | „skonfiguruj VocabBota”, test dla jednego języka | test pokazuje pytania bez odpowiedzi; plan powstaje po jednym potwierdzeniu; prognoza pochodzi z silnika |
| 2 | Sesja w czacie | „sesja” przez trzy dni | jedna karta naraz (ustawienie planu `batch`, domyślnie 1); nowe słowo od razu jako pytanie i w całości po pierwszej odpowiedzi; żadna odpowiedź przed oceną; utrwalanie na końcu; licznik w każdej wiadomości; odnośnik do nagrania obok IPA odtwarza słowo; w Claude i ChatGPT karta z przyciskiem odtwarzania; nowe słowa dnia w podsumowaniu; hasła „nowe” i „powtórki” zmieniają etap, „więcej słów” i „jeszcze powtórki” dodają karty do dnia; hasło „pokaż” pokazuje odpowiedź do własnej oceny, a „tłumaczenie” tłumaczenie zdania; hasła „nie chcę tego słowa” i „zapisz notatkę: …” |
| 3 | Sesja w terminalu | `vocabbot drill` przez trzy dni | wpisywanie ä, ß, ñ, é, ç; zapis poprawnej odpowiedzi od razu; zaznaczona różnica po pomyłce; klawisze ocen; `/cofnij`, `/znam`, `/koniec`; `/nowe`, `/powtorki`, `/wiecej` i wybór po liście dnia; kolory i symbole w Twoim terminalu |
| 4 | Zmiana drogi w trakcie dnia | początek w czacie, dokończenie w terminalu | ta sama kolejność, bez powtórzonych kart |
| 5 | Słowo znane przed kursem | „to słowo znałem” | ocena „znane wcześniej” tylko przy pierwszym pokazaniu; limit nowych słów bez zmian; gdy większość z dziesięciu nowych słów była znana, jedna propozycja wyższego poziomu albo testu poziomującego |
| 6 | Zmiana oceny | „to była literówka, zalicz” | zmiana tylko tej karty; wiersz oznaczony w dzienniku |
| 7 | Własne słowa | tekst albo zdjęcie strony | podgląd z podziałem na własne, przesunięte i pominięte; zapis po potwierdzeniu; „popraw moje słowo …” zachowuje powtórki |
| 8 | Zgłoszenie błędu w haśle | „to tłumaczenie jest złe” | karta znika z kolejki do wycofania zgłoszenia; na stronie sesji „Zgłoś błąd” wysyła opis, a `vocabbot-server reports` pokazuje go bez loginu |
| 9 | Zmiana planu | „mniej nowych słów”, „dodaj trzeci język” | podgląd, potwierdzenie, nowa prognoza |
| 10 | Trener | „przegląd tygodnia”, „ciągle mylę …” | liczby zgodne ze `vocabbot status`; treść modelu oznaczona jako wygenerowana |
| 11 | Dzień wolny i zaległości | dzień bez nauki, potem sesja | zaległe powtórki następnego dnia; po dłuższej przerwie przychodzą w częściach, bez nowych słów; prognoza się aktualizuje |
| 12 | Dwa komputery | ten sam folder na drugim komputerze (`vocabbot use`) | wspólny stan; `vocabbot doctor` wykrywa kopie konfliktowe i łączy je po potwierdzeniu |
| 13 | Harmonogram dopasowany do Ciebie | po dwóch tygodniach: `vocabbot status`, `vocabbot replay`, `vocabbot plan fit` | profil obecności zgadza się z Twoim tygodniem; dzień przed pomijanym dniem proponuje powtórki przed terminem; `plan fit` zapisuje parametry tylko przy wyniku lepszym niż FSRS-6 |
| 14 | Konto na komputerze | `vocabbot login` z istniejącym folderem, potem `vocabbot login --code` na drugim komputerze | podgląd liczy odpowiedzi po obu stronach; przed potwierdzeniem nic się nie zmienia; drugi komputer pobiera konto; `status` pokazuje ostatnią synchronizację i 0 czekających wierszy |
| 15 | Telefon w przeglądarce | strona `/app/` serwera w telefonie, dodana do ekranu głównego | karty dnia, „Pokaż” z kafelkami ocen, nagrania, notatki, postępy i plan; sesja toczy się dalej w terminalu od tej samej karty |
| 16 | Bez sieci | odpowiedzi w terminalu przy wyłączonej sieci, potem przy włączonej | odpowiedzi czekają w folderze; następne polecenie je wysyła; strona konta pokazuje komputer z datą ostatniego użycia |
| 17 | Rodziny słów | co najmniej 14 dni nauki innych słów w każdym języku (`together=none`), potem `together=all` dla dwóch albo trzech języków przez co najmniej 14 dni, z tymi samymi językami i tą samą liczbą nowych słów | podgląd pokazuje prognozę przed zmianą i po niej; pojęcie wchodzi do języków zestawu tego samego dnia; karty rodziny stoją obok siebie; wynik pokazuje tabelę rodziny bez słów kart czekających dziś; `status` podaje `families` i `mixups_30` |

## Mierniki

| Miernik | Cel | Pomiar |
|---|---|---|
| Odpowiedzi pokazane przed oceną | 0 | obserwacja każdej karty w czacie |
| Oceny niepochodzące z silnika | 0 | `vocabbot status` (udział zmienionych ocen) i własne zmiany |
| Zmiany bez potwierdzenia | 0 | każdy wiersz `log/decisions.md` odpowiada Twojemu potwierdzeniu |
| Błędne hasła | zapisane | zgłoszenia `flag` z notatką; cel z Etapu 2 to najwyżej 3% dla A1–A2 i 5% dla B1–B2 |
| Minuty dziennie | zapisane | porównanie z prognozą `vocabbot forecast` |
| Trwałość z 30 dni | blisko 90% | `vocabbot status` po dwóch tygodniach |
| Rodziny słów (scenariusz 17) | porównanie obu okresów | pomyłki języków na 100 wpisanych odpowiedzi, trwałość każdego języka z 30 dni, powtórki i minuty dziennie, trafność pierwszej i kolejnych kart bloku (`status`, `families`) oraz błąd FSRS-6 dla kart z odpowiednikiem (`vocabbot replay`, grupy `sibling` i `alone`) |

## Błędy

**Blokujące:** odpowiedź pokazana przed oceną, ocena lub termin spoza
silnika, zapis bez potwierdzenia, utrata albo uszkodzenie dziennika, awaria
przerywająca sesję. Każdy taki błąd zostaje odtworzony na danych
syntetycznych, dostaje test i poprawkę przed wersją 1.0.

**Nieblokujące:** sformułowania, kolejność informacji, błędne hasło
pojedynczego słowa, wolne działanie. Każdy zostaje zapisany i poprawiony,
gdy poprawka jest tania; błędne hasła wracają do potoku kursów.

## Szablon notatek

Notatki opisują przebieg własnymi słowami i nie zawierają danych osobowych.

```
Scenariusz: 2 · sesja w czacie
Data: <dzień> · Gospodarz: Claude Code <wersja> · Model: <model>
O co poprosiłem:
Co się stało:
Czego oczekiwałem:
Blokujący: tak / nie
Karta lub hasło (identyfikator z wyniku):
```

## Koniec pilotażu

Pilotaż kończy się po dwóch tygodniach nauki, gdy wszystkie scenariusze
zostały przeprowadzone (scenariusz, który nie pasuje, dostaje notatkę), żaden
błąd blokujący nie pozostaje otwarty, a mierniki są zapisane. Notatki
otwierają prace nad wersją 1.0.
