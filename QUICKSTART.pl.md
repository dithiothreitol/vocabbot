# Szybki start

[English](QUICKSTART.md) · **Polski**

## 1. Instalacja

**Claude Code** (terminal, IDE, karta Code w aplikacji desktopowej):

```
/plugin install vocabbot --marketplace dithiothreitol/vocabbot
```

**Codex CLI**:

```
codex plugin marketplace add dithiothreitol/vocabbot
codex plugin add vocabbot@vocabbot
```

**Cowork** w aplikacji desktopowej Claude: marketplace
`dithiothreitol/vocabbot` albo plik `vocabbot.plugin` z wydania (Add >
Upload plugin), a następnie folder przeznaczony na naukę otwarty w Coworku.

**Sam terminal**: `uv tool install vocabbot` (albo `pipx install vocabbot`).

**Bez instalacji**: konto na serwerze VocabBota, na przykład na
[vocabbot.run](https://vocabbot.run), zakładane z kodem zaproszenia. Strona
sesji działa wtedy w przeglądarce komputera i telefonu, a sekcja 6 opisuje
połączenie z aplikacją czatu.

Pozostałe drogi wymagają Pythona 3.10 lub nowszego. W Windows polecenie
`python --version` pokazuje działający interpreter, ponieważ `python3` bywa
aliasem Sklepu Microsoft, który niczego nie uruchamia.

## 2. Konfiguracja

Konfigurację uruchamia prośba „skonfiguruj VocabBota” albo polecenie
`/vocabbot:vocab-start`. VocabBot pyta o:

- język bazowy, polski albo angielski: język znaczeń, tłumaczeń i rozmowy,
  domyślnie ten, w którym piszesz;
- języki nauki, od jednego do trzech spośród angielskiego, niemieckiego,
  hiszpańskiego, francuskiego, włoskiego, portugalskiego (w odmianie
  z Portugalii), norweskiego (bokmål), greckiego i ukraińskiego;
- poziom każdego języka: A1–A2 dla początkujących, B1–B2 dla
  średniozaawansowanych albo krótki test poziomujący w razie wątpliwości;
- liczbę nowych słów dziennie dla wszystkich języków razem (domyślnie 15)
  oraz dni wolne;
- przy dwóch językach lub większej ich liczbie: czy każde nowe słowo ma
  pojawiać się od razu we wszystkich (tak jest domyślnie; warto wtedy wybrać ten
  sam poziom każdego języka), czy każdy język ma mieć własne słowa;
- folder nauki (domyślnie `~/VocabBot`; folder synchronizowany, na przykład
  w OneDrive, pozwala uczyć się na dwóch komputerach).

VocabBot pokazuje plan w kilku wierszach: języki i poziomy, liczbę nowych słów,
informację, czy są wspólne dla języków, przewidywane minuty dziennie w pierwszych tygodniach oraz daty wprowadzenia
całych poziomów. Zapis następuje po potwierdzeniu, a każde ustawienie można
później zmienić.

W terminalu ta sama konfiguracja mieści się w dwóch poleceniach:

```
vocabbot quiz --lang de
vocabbot init --lang de:a1-a2 --lang es:a1-a2 --new 15 --set days_off=sun
```

Opcja `--base en` w obu poleceniach daje znaczenia i program po angielsku,
a w istniejącym planie robi to polecenie `vocabbot plan set base=en`; ustawienie
`base=pl` przywraca polski.

Opcja `--set together=none` daje każdemu językowi własne słowa, a w istniejącym
planie polecenie `vocabbot plan set together=all` ustawia wspólne.

## 3. Codzienna sesja

Sesję w czacie rozpoczyna „sesja” albo „uczymy się”, a w terminalu polecenie
`vocabbot drill`. Obie drogi korzystają z tego samego folderu i tej samej
kolejności, więc sesja rozpoczęta w jednym miejscu może skończyć się
w drugim.

- Pytanie pokazuje znaczenie i zdanie z luką. Przypominasz sobie
  słowo, piszesz „pokaż” (na stronie sesji jest przycisk, w terminalu sam
  Enter), oglądasz odpowiedź i oceniasz się tak jak w SuperMemo: wiem, prawie
  albo nie wiem.
- Słowo możesz też wpisać, a wtedy ocenia je silnik. Rzeczowniki wymagają
  rodzajnika, w norweskim nieokreślonego („en bok” albo „ei bok”); w angielskim
  i ukraińskim wpisuje się je bez rodzajnika. Znak „?” oznacza „nie wiem”.
- Słowa greckie i ukraińskie wymagają liter tego języka, dlatego dodaj jego
  klawiaturę na komputerze albo w telefonie. Słowo wpisane literami łacińskimi
  jest rozpoznawane i daje najwyżej „prawie”. Odpowiedź pokazuje, jak czyta się
  słowo.
- Nowe słowo pojawia się od razu jako takie pytanie. „Wiem” oznacza słowo znane
  przed kursem i takie słowo zostawia dzienny limit bez zmian. Po „nie wiem”
  słowo wraca tego samego dnia w utrwalaniu. Ustawienie planu `new_words=show`
  pokazuje każde nowe słowo przed pytaniem.
- Wpisane słowo silnik ocenia od razu: wiem, prawie albo nie wiem, z podanym
  powodem. Brak rodzajnika przy rzeczowniku daje „nie wiem”, a wielka litera
  w językach innych niż niemiecki jest tylko uwagą. Gdy
  wpiszesz inne dobre słowo o tym samym znaczeniu, pytanie wraca bez zapisu
  oceny. Słowa z błędną odpowiedzią wracają pod koniec sesji.
- W terminalu poprawna odpowiedź zapisuje się od razu i zwija się do
  jednego wiersza. Po pomyłce sesja pokazuje Twoją odpowiedź obok poprawnej
  z zaznaczonymi różnicami; Enter zapisuje proponowaną ocenę, a klawisze 1,
  2 i 3 wybierają inną (utrwalanie ma dwie oceny, 1 i 3). Przy odpowiedzi
  polecenie `/znam` oznacza nowe słowo jako znane, `/cofnij` zmienia ocenę
  poprzedniej odpowiedzi, a w utrwalaniu także pierwszą ocenę tego dnia
  (klawisz p), `/pomoc` pokazuje polecenia, a `/koniec` (albo q przy wyborze
  klawisza) kończy sesję z zachowaniem postępu.
- Wybierasz, czego się uczysz. W czacie hasło „nowe” przenosi sesję do
  nowych słów przy czekających powtórkach, „powtórki” wraca do powtórek,
  „więcej słów” dodaje nowe słowa ponad dzienną liczbę, „jeszcze powtórki”
  zaczyna następną turę powtórek. W terminalu te same wybory dają polecenia
  `/nowe`, `/powtorki`, `/utrwalanie` i `/wiecej`, a po liście dnia sesja
  proponuje klawisze n (5 kolejnych nowych słów), p (następna tura 10
  powtórek) i Enter (koniec). Powtórki odłożone na później zachowują termin
  i otwierają następny dzień.
- Karta ma więcej możliwości, tak jak w SuperMemo. Tłumaczenie zdania podaje
  hasło „tłumaczenie” (w terminalu `/t`, na karcie przycisk), a ustawienie
  `sentence_translation=shown` pokazuje je od razu. Plan może wymagać
  wpisywania: `typed_until=21` nowych i młodych słów, a `answer_mode=type`
  wszystkich. Hasło „nie chcę tego słowa” (w terminalu `/pomin`) odkłada słowo, a „przywróć
  słowo …” je przywraca. Hasło „zapisz notatkę: …” (w terminalu `/notatka …` po odpowiedzi) zapisuje Twoją
  notatkę, którą odtąd widać przy odpowiedzi na to słowo.
- Sesję w jednym języku daje w czacie prośba „dziś tylko niemiecki”,
  a w terminalu `vocabbot drill --lang de`. Karty pozostałych języków
  czekają ze swoim terminem.
- Po przerwie zaległe powtórki przychodzą w częściach, a nowe słowa czekają,
  aż zaległości znikną. Ustawienie `day_minutes`, na przykład
  `vocabbot plan set day_minutes=15`, mieści każdy dzień w podanym czasie.
- `vocabbot` bez polecenia pokazuje plan dnia, a Enter zaczyna sesję.
- Ocena zmienia się wyłącznie na wyraźną prośbę („to była literówka,
  zalicz”).

## 4. Własne słowa

Prośba „Dodaj do niemieckiego: der Feierabend = koniec dnia pracy”, wklejony
tekst albo zdjęcie strony podręcznika. VocabBot pokazuje, co doda: własne
słowa, słowa z kursu przesunięte na początek kolejki oraz słowa pominięte,
ponieważ są już w nauce. Zapis następuje dopiero po potwierdzeniu.

Na stronie sesji zakładka Plan zawiera kartę „Własne słowa”: formularz nowego
słowa, listę Twoich słów z przyciskiem „Popraw” i odkładanie słowa.

Prośba „popraw moje słowo Feierabend: po pracy” zmienia własne słowo
i zachowuje jego powtórki. W terminalu `vocabbot words list` pokazuje własne
słowa z identyfikatorami kart, a `vocabbot words add --lang de --replace
<karta> --stdin` przyjmuje poprawiony wiersz.

Błąd w haśle kursu zgłasza prośba „to tłumaczenie jest złe” albo przycisk
„Zgłoś błąd” na stronie sesji. Słowo czeka wtedy poza powtórkami, dopóki go nie
przywrócisz. Autor kursów czyta tylko zgłoszenia, które mu wyślesz, i widzi
w nich hasło, datę i opis, bez loginu.

## 5. Postępy i plan

- Karty pytają z języka bazowego. Prośba „pytaj mnie też z niemieckiego na polski”,
  wybór „Kierunek” na stronie sesji albo `vocabbot plan set
  directions=produce,recognize` dodaje karty na język bazowy. Każda karta liczy się
  jak nowe słowo, więc kurs trwa około dwa razy dłużej.
- „Jak mi idzie?”, „przegląd tygodnia” albo polecenia `vocabbot status`
  i `vocabbot forecast`.
- „Mniej nowych słów”, „dodaj francuski”, „wstrzymaj hiszpański”, „niedziele
  wolne” albo `vocabbot plan set new_per_day=10`. Każda zmiana powstaje
  najpierw jako podgląd.
- Język bazowy zmienia się na stronie sesji (karta Plan, „Język znaczeń
  i tłumaczeń”), prośbą „zmień język znaczeń na angielski” w czacie albo
  poleceniem `vocabbot plan set base=en`. Powtórki i terminy zostają.
- „Wyjaśnij mi słowo …”, „ciągle mylę …”: trener wyjaśnia słowa, proponuje
  skojarzenia i zestawia słowa z różnych języków.
- Po dwóch tygodniach plan uwzględnia Twoją obecność: terminy omijają dni
  tygodnia, w które zwykle się nie uczysz, liczba nowych słów mieści się
  w Twoim zwykłym czasie, a dzień przed takim dniem proponuje powtórki
  przed terminem. Ustawienie `presence=off` w planie to wyłącza.
- `vocabbot replay` porównuje harmonogram dopasowany do Twojego dziennika
  z FSRS-6 na późniejszej części dziennika, a `vocabbot plan fit` zapisuje
  dopasowane parametry języka tylko tam, gdzie przewidują lepiej, i dopiero
  po potwierdzeniu.

## 6. Kilka urządzeń

Zalecaną drogą jest konto na serwerze VocabBota, które przechowuje zapis
nauki dla każdego urządzenia. Na [vocabbot.run](https://vocabbot.run) konto
zakłada się z kodem zaproszenia: odnośnik z zaproszenia
(`/app/login?invite=KOD`) otwiera formularz z wpisanym kodem.

- **Komputer.** `vocabbot login` loguje program przez przeglądarkę i łączy
  folder nauki z kontem. Gdy folder i konto mają różne plany, wybierasz
  opcją `--plan folder` albo `--plan account`; połączenie jest podglądem
  z liczbą odpowiedzi po obu stronach i zapisuje się po potwierdzeniu. Na
  komputerze bez folderu `vocabbot login` pobiera konto do `~/VocabBot`. Bez
  przeglądarki na tym komputerze `vocabbot login --code` pokazuje kod do
  potwierdzenia w telefonie.
- **Na co dzień.** Folder synchronizuje się sam: pobiera przed `today`,
  `next`, `drill` i `status`, a wysyła po każdej odpowiedzi. Bez sieci
  odpowiedzi czekają w folderze; `vocabbot status` pokazuje ostatnią
  synchronizację i to, co czeka, a `vocabbot sync` synchronizuje od razu.
- **Telefon.** Aplikacja czatu połączona z serwerem albo strona sesji
  serwera (`https://<serwer>/app/`) w przeglądarce, którą dodasz do ekranu
  głównego. Sesja zaczęta na jednym urządzeniu toczy się dalej na innym od
  tej samej karty. Adres serwera dla aplikacji czatu to
  `https://<serwer>/mcp`; [docs/server.pl.md](docs/server.pl.md) opisuje
  podłączenie Claude i ChatGPT.
- **Strona konta** (`/account`) pokazuje połączone aplikacje i komputery
  i je odłącza, pobiera dane jako archiwum zip (`vocabbot import <plik.zip>`
  otwiera je jako folder), zmienia hasło, przechowuje opcjonalny adres e-mail
  do odzyskania hasła i usuwa konto. `vocabbot logout` kończy połączenie
  komputera.

Bez konta folder nauki w folderze synchronizowanym działa na obu
komputerach. Na drugim komputerze polecenie `vocabbot use <folder>` raz
wskazuje go programowi, a opcja `--learner <folder>` albo zmienna
`VOCABBOT_HOME` robią to samo dla jednego polecenia lub jednej powłoki.
Wiersze kopii konfliktowych, które tworzy synchronizacja dysku, liczą się od
razu, a `vocabbot doctor --merge` porządkuje pliki po potwierdzeniu.

## 7. Usunięcie

Usunięcie folderu nauki i folderu `~/.vocabbot/` usuwa dane. Wtyczkę
odinstalowuje `/plugin uninstall vocabbot` (Claude Code) albo
`codex plugin remove vocabbot`, a program `uv tool uninstall vocabbot`.
