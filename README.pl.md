<h1 align="center"><img src="https://raw.githubusercontent.com/dithiothreitol/vocabbot/main/docs/assets/logo.png" alt="VocabBot" width="480"></h1>

[English](README.md) · **Polski**

VocabBot uczy słownictwa w jednym, dwóch lub trzech językach równocześnie:
angielskim, niemieckim, hiszpańskim, francuskim, włoskim, portugalskim (odmiana
europejska), norweskim (bokmål), greckim i ukraińskim, od poziomu A1 do B2, dla
osób, których językiem bazowym jest polski albo angielski. Nauka przebiega tak jak w kursach słownictwa SuperMemo: nowe słowa
według częstości, trzy oceny każdej odpowiedzi, powtórki w dniu wyznaczonym
przez algorytm oraz utrwalanie słów z błędną odpowiedzią. Jeden silnik obsługuje trzy drogi nauki: program
`vocabbot` w terminalu, wtyczkę dla Claude'a i Codexa, która prowadzi tę samą
sesję w czacie, oraz serwer ze stroną sesji w przeglądarce i połączeniem
z aplikacjami czatu.

Serwer autora działa pod adresem [vocabbot.run](https://vocabbot.run); konto
zakłada się tam z kodem zaproszenia. Własny serwer opisuje
[docs/server.pl.md](docs/server.pl.md).

## Przebieg nauki

- **Dzień.** Dzień ma trzy etapy, tak jak w SuperMemo: powtórki zaplanowane
  na dziś, nowe słowa i utrwalanie, w którym każda karta z błędną
  odpowiedzią wraca aż do odpowiedzi „wiem”. Odpowiedź w utrwalaniu
  zachowuje termin powtórki.
- **Wybór uczącego się.** Uczący się przechodzi między etapami w dowolnej
  chwili: do nowych słów przy czekających powtórkach, z powrotem do powtórek
  oraz do utrwalania. Dzienna liczba nowych słów jest punktem startu
  i kolejne słowa dochodzą do dnia na prośbę, dowolną liczbę razy. Po
  powtórkach zaplanowanych na dziś następna tura podaje karty o najbliższych
  terminach, a algorytm uwzględnia krótszy odstęp w ich następnym terminie.
  Sesja może też objąć jeden wybrany język (`vocabbot drill --lang de`,
  a w czacie „dziś tylko niemiecki”).
- **Czas.** Przy 10 nowych słowach dziennie sesja zajmuje w symulacji około
  7 minut w pierwszym tygodniu i około 15 minut po dwóch miesiącach.
  Ustawienie `day_minutes` mieści dzień w podanej liczbie minut. Po przerwie
  zaległe powtórki wracają w częściach, a nowe słowa czekają, aż zaległości
  znikną.
- **Język bazowy.** Znaczenia, tłumaczenia zdań i wszystkie teksty programu,
  strony sesji i karty w czacie są w języku bazowym uczącego się, po polsku albo
  po angielsku (ustawienie planu `base`, wybierane przy zakładaniu konta albo
  poleceniem `vocabbot init --base en`). Można go zmienić w dowolnej chwili,
  a terminy powtórek zostają.
- **Karty.** Karta pokazuje znaczenie, część mowy i zdanie
  przykładowe z luką. Uczący się przypomina sobie słowo, ogląda odpowiedź
  i wybiera „wiem”, „prawie” albo „nie wiem”; może też słowo wpisać. Nowe
  słowo pojawia się od razu jako takie pytanie, tak jak w SuperMemo, a wynik
  pierwszej odpowiedzi pokazuje je w całości: rodzaj, formy, wymowę IPA,
  odnośnik do nagrania i przykład. „Wiem” przy pierwszej odpowiedzi oznacza słowo znane przed
  kursem i dodaje do dnia kolejne nowe słowo. Ustawienie planu
  `new_words=show` pokazuje nowe słowo przed pytaniem. Licznik dnia otwiera
  każdą wiadomość sesji w czacie.
- **Oceny.** Silnik porównuje wpisaną odpowiedź z hasłem według reguł języka.
  Zgodność daje „wiem”, drobne potknięcie (znak diakrytyczny, jedna litera
  w dłuższym słowie, inna forma słowa, inny rodzajnik tego samego rodzaju)
  daje „prawie”, pozostałe odpowiedzi dają „nie wiem”. Rodzajnik należy do
  rzeczownika niemieckiego, hiszpańskiego, francuskiego, włoskiego,
  portugalskiego, norweskiego i greckiego, więc jego brak albo zły rodzaj daje
  „nie wiem” z podanym powodem. Rzeczownik norweski ma rodzajnik nieokreślony
  („en bok” jest tak samo poprawne jak „ei bok”), a ukraiński nie ma rodzajnika.
  Słowo greckie lub ukraińskie wpisane literami łacińskimi jest rozpoznawane
  i daje najwyżej „prawie”; jego wynik pokazuje, jak czyta się słowo,
  a w ukraińskim także akcent. Wielka litera i łącznik są tylko uwagą, z wyjątkiem pisowni
  niemieckich rzeczowników. Pisownia brytyjska i amerykańska są równie
  poprawne, podobnie jak brazylijskie słowa i pisownia w portugalskim. Gdy
  uczący się wpisze inne słowo kursu o tym samym znaczeniu, silnik niczego nie
  zapisuje i pyta jeszcze raz. Słowo znane przed kursem ma ocenę „znane wcześniej”.
  Utrwalanie ma dwie oceny: „wiem” zdejmuje kartę z utrwalania, każda inna
  odpowiedź ją tam zostawia. Ocenę można zmienić tego samego dnia.
- **Kolejność powtórek.** Sesja podaje najpierw karty najbardziej zagrożone
  zapomnieniem. Gdy sesja kończy się wcześniej, na później zostają karty,
  którym dzień zwłoki szkodzi najmniej, a limit powtórek zatrzymuje karty
  najbardziej zagrożone. Ustawienie planu `review_order` zmienia kolejność
  na najpierw najbardziej zaległe, kolejność kursu, rosnące odstępy albo
  kolejność losową.
- **Obsługa karty.** Podstawą jest sposób znany z przycisku „Check”
  w SuperMemo: uczący się prosi o odpowiedź (hasłem „pokaż”, przyciskiem albo
  klawiszem Enter w terminalu) i sam ocenia przypomnienie. Każde słowo można
  też wpisać, a wtedy ocenia je silnik i pokazuje, na czym polega błąd. Plan
  może wymagać wpisywania: słów pamiętanych krócej niż `typed_until` dni (na
  przykład 21) albo wszystkich przy `answer_mode=type`. Tłumaczenie zdania
  pojawia się na prośbę uczącego się albo od razu przy ustawieniu
  `sentence_translation=shown`. Każdy wynik podaje termin powrotu karty
  („wróci za 4 dni”), chyba że plan ma `next_review=hidden`. Słowo, którego
  uczący się nie chce, trafia na bok i wraca na prośbę, a własna notatka do
  słowa pojawia się przy jego odpowiedzi. Przy słowie zapomnianym wiele razy
  wynik proponuje taką notatkę.
- **Kierunek.** Karty pytają z języka bazowego na język obcy. Ustawienie planu
  `directions=produce,recognize` dodaje karty na język bazowy, na których uczący
  się przypomina sobie znaczenie i sam je ocenia. Każda karta liczy się jak
  nowe słowo, a drugie karty słów już poznanych wchodzą na zmianę z nowymi
  słowami.
- **Harmonogram.** FSRS-6 wyznacza kolejną powtórkę dla trwałości 90%, czyli
  dla wartości stosowanej w kursach SuperMemo. Wyniki zgadzają się
  z biblioteką py-fsrs 6.3.3.
- **Kilka języków: te same słowa albo inne.** Uczący się wybiera przy
  zakładaniu planu i w dowolnej chwili później (`together`):
  - *te same słowa we wszystkich językach* (`together=all`, domyślnie w nowym
    planie): nowe słowo wchodzi tego samego dnia do wszystkich języków, jego
    karty stoją obok siebie, a karta z terminem przyprowadza swoją rodzinę
    w pozostałych językach, gdy minęła połowa ich odstępu. Wynik odpowiedzi
    pokazuje rodzinę z wyróżnionymi różnicami i regularną odpowiedniością
    końcówek („-ción”, „-zione”, „-tion”). Dzienna liczba nowych słów liczy
    karty, więc 15 dziennie to 5 słów w każdym z trzech języków. Wspólne są
    słowa z poziomów wybranych dla każdego języka, dlatego poziomy powinny być
    takie same;
  - *inne słowa w każdym języku* (`together=none`): każdy język ma własną
    kolejność, wagi dzielą między języki nowe słowa, a jedno pojęcie wchodzi
    do dwóch języków w odstępie co najmniej trzech dni.

  Lista (`together=es,it`) łączy tylko część języków planu, a `status` mierzy
  oba sposoby. W obu przypadkach języki spotykają się w jednej sesji, a silnik
  rozpoznaje odpowiedź udzieloną w innym z uczonych języków, także gdy jest
  jego pisownią różną o jedną literę albo jeden znak diakrytyczny („sempre”
  zamiast hiszpańskiego „siempre” zachowuje ocenę „prawie”, a `status` liczy ją
  jako pomyłkę języków).
- **Plan.** Języki, poziomy, wagi, liczba nowych słów, dni wolne, docelowa
  trwałość i kolejność języków są ustawieniami planu. Każda zmiana planu
  i własnych słów powstaje najpierw jako podgląd i trafia do folderu nauki
  dopiero po potwierdzeniu. Poprawka własnego słowa zachowuje jego powtórki.
- **Urządzenia.** Konto na serwerze VocabBota jest zapisem nauki na każdym
  urządzeniu. `vocabbot login` łączy z nim folder nauki na komputerze, a folder
  synchronizuje się potem sam i działa bez sieci; strona sesji serwera
  (`/app/`) prowadzi tę samą sesję w przeglądarce telefonu, bez aplikacji
  czatu. Sesja zaczęta na jednym urządzeniu toczy się dalej na innym od tej
  samej karty.

## Kursy

| Język | A1 | A2 | B1 | B2 |
|---|---|---|---|---|
| angielski | 1079 | 1253 | 1919 | 2035 |
| niemiecki | 1016 | 1162 | 1724 | 1747 |
| hiszpański | 1009 | 1126 | 1713 | 1733 |
| francuski | 1004 | 1140 | 1704 | 1731 |
| włoski | 1003 | 1134 | 1681 | 1758 |
| portugalski | 1012 | 1143 | 1709 | 1739 |
| norweski (bokmål) | 1019 | 1152 | 1697 | 1753 |
| grecki | 1001 | 1092 | 1619 | 1615 |
| ukraiński | 1004 | 1130 | 1659 | 1683 |

Kursy powstały z otwartych danych: poziomy z listy CEFR-J, tłumaczenia,
rodzaj, formy i wymowa z Wikisłownika (przez kaikki.org), kolejność z danych
wordfreq, a zdania przykładowe z polskimi i angielskimi tłumaczeniami z Tatoeby.
Claude Sonnet 5.5 przejrzał znaczenia i odpowiedniki wszystkich 6600 pojęć,
a także odpowiedniki 6700 pojęć w każdym języku dodanym później: włoskim,
portugalskim, norweskim, greckim i ukraińskim. W próbie 1200 haseł, pobranej
przed dodaniem portugalskiego, błędne znaczenie, odpowiednik lub rodzaj miało
1,2% haseł. Dla haseł bez zdania w Tatoebie zdanie napisał Claude Sonnet 5.5
i sprawdził je przegląd przykładów, dzięki czemu przykład ma 99,7% haseł;
ten sam model napisał angielskie znaczenia i te angielskie tłumaczenia zdań,
których nie ma w Tatoebie. Kursów norweskiego, greckiego i ukraińskiego nie
czytała jeszcze osoba, dla której to język ojczysty. Odnośnik do nagrania
w Wikimedia Commons (Wikisłownik, Lingua Libre) ma 63,5% haseł, od 98–99% haseł
angielskich do 6–69% portugalskich, w których czytają wyłącznie osoby
z Portugalii, i 1% greckich; pozostałe czyta synteza mowy. Zapis IPA jest rzadki
w kursie norweskim (13% haseł), bo Wikisłownik podaje go rzadko. Własne
słowa z dowolnego tekstu uzupełniają kurs.

## Instalacja

Wtyczka w Claude Code:

```
/plugin install vocabbot --marketplace dithiothreitol/vocabbot
```

Wtyczka w Codex CLI:

```
codex plugin marketplace add dithiothreitol/vocabbot
codex plugin add vocabbot@vocabbot
```

Program w terminalu, przez uv:

```
uv tool install vocabbot
vocabbot init --lang de:a1-a2 --lang es:a1-a2 --new 10
vocabbot drill
```

Jedynym wymaganiem jest Python 3.10 lub nowszy. [QUICKSTART.pl.md](QUICKSTART.pl.md)
prowadzi przez pierwszy tydzień nauki.

Serwer dla aplikacji czatu, z kontami dla wielu uczących się, działa na
Twojej maszynie w Dockerze, a Claude w przeglądarce i w telefonie, ChatGPT,
Claude Code oraz Codex łączą się z nim jak ze zdalnym serwerem MCP.
W Claude i ChatGPT sesja pokazuje też kartę z licznikiem dnia i przyciskiem,
który odtwarza nagranie słowa. Ten sam serwer ma stronę sesji w przeglądarce
(`/app/`, także w telefonie), stronę konta oraz synchronizację folderów nauki
(`vocabbot login`). [docs/server.pl.md](docs/server.pl.md) opisuje
uruchomienie i podłączenie.

## Dokumenty

- [QUICKSTART.pl.md](QUICKSTART.pl.md): instalacja, konfiguracja i codzienna sesja.
- [plugin/README.pl.md](plugin/README.pl.md) i [plugin/PRIVACY.pl.md](plugin/PRIVACY.pl.md): wtyczka i miejsce przechowywania danych.
- [docs/architecture.md](docs/architecture.md): silnik, gwarancje i kontrole (po angielsku).
- [docs/development-plan.pl.md](docs/development-plan.pl.md): plan etapów i ich wyniki.
- [docs/pilot.pl.md](docs/pilot.pl.md): protokół pilotażu przed wersją 1.0.
- [docs/server.pl.md](docs/server.pl.md): serwer dla aplikacji czatu, jego konta i podłączenie.
- [CHANGELOG.md](CHANGELOG.md): wersje (po angielsku).

## Rozwój

```
uv sync
uv run ruff format --check && uv run ruff check && uv run mypy && uv run pytest
uv run python scripts/build.py skills      # silnik i reguły w każdej umiejętności
uv run python scripts/validate.py          # kontrole repozytorium
uv run python scripts/session_test.py --check
```

Plik `CLAUDE.md` opisuje układ repozytorium i zasady zmian, a katalog
`tools/courses/` zawiera potok budowy kursów.

## Licencja

Kod jest udostępniony na licencji Apache-2.0 ([LICENSE](LICENSE)), przy czym
harmonogram jest przeniesieniem biblioteki py-fsrs (MIT). Kursy mają licencję
CC BY-SA 4.0. Plik [NOTICE](NOTICE) wymienia źródła i ich warunki.
