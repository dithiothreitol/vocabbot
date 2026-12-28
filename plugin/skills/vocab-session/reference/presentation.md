# How the cards look in the chat

The examples use invented cards and the plan's defaults; the real ones come
from `next`.

## One card at a time (`batch` 1)

A new word, asked at once under the counter (a card without `reveal` ends
with "Wpisz słowo. Jeśli go nie pamiętasz, wpisz „?”." and never offers
"pokaż"):

```
Postęp: 6/25 · nowe 3/15 · powtórki 3/10

Nowe słowo · DE · pies (rzeczownik, z rodzajnikiem)
___ ist das treueste aller Tiere.

Napisz „pokaż”, aby zobaczyć odpowiedź i ją ocenić, albo wpisz słowo.
```

Its result, the first contact with the word, and the next card:

```
Postęp: 7/25 · nowe 4/15 · powtórki 3/10 · do utrwalenia 1

✗ nie wiem · der Hund (r.m., l.mn. die Hunde) /hʊnt/ [🔊 wymowa](https://upload.wikimedia.org/…) = pies · wróci dziś w utrwalaniu
Der Hund ist das treueste aller Tiere. · Pies jest najwierniejszy z wszystkich zwierząt.

ES · dom (rzeczownik, forma podstawowa z rodzajnikiem)
Vivimos en una ___ grande.

Napisz „pokaż”, aby zobaczyć odpowiedź i ją ocenić, albo wpisz słowo.
```

"pokaż" instead of an answer, at a card with `reveal: true`:

```
der Hund (r.m., l.mn. die Hunde) /hʊnt/ [🔊 wymowa](https://upload.wikimedia.org/…) = pies
Der Hund ist das treueste aller Tiere. · Pies jest najwierniejszy z wszystkich zwierząt.
Notatka: Hund brzmi jak angielskie hound.

Jaka ocena: wiem, prawie czy nie wiem?
```

A small slip, and the next card:

```
≈ prawie (literówka) · la mesa (r.ż., l.mn. las mesas) /ˈme.sa/ [🔊 wymowa](https://upload.wikimedia.org/…) = stół · wróci jutro
La mesa es de madera. · Stół jest z drewna.

FR · czytać (czasownik)
J'aime ___ le soir.

Napisz „pokaż”, aby zobaczyć odpowiedź i ją ocenić, albo wpisz słowo.
```

A new word the learner knew before the course:

```
✓ znane wcześniej · la mesa (r.ż., l.mn. las mesas) /ˈme.sa/ [🔊 wymowa](https://upload.wikimedia.org/…) = stół · wróci za 9 dni
La mesa es de madera. · Stół jest z drewna.
```

A stage ends, and the next one follows in the same message:

```
Postęp: 15/27 · nowe 15/15 · powtórki 0/12

✓ wiem · la mesa · wróci za 4 dni
Nowe słowa na dziś są zrobione. Czekają powtórki: 12.

DE · pies (rzeczownik, z rodzajnikiem)
___ ist das treueste aller Tiere.

Napisz „pokaż”, aby zobaczyć odpowiedź i ją ocenić, albo wpisz słowo.
```

The end of the day's list, after the summary:

```
Dzisiejsza lista jest zrobiona. Jutro: 23 powtórki i 15 nowych słów, około 12 minut.
Możesz wziąć kolejne nowe słowa („więcej słów”), następną turę powtórek („jeszcze powtórki”) albo zakończyć.
```

## Other settings of the plan

`sentence_translation: shown` puts the translation after the sentence:

```
DE · pies (rzeczownik, z rodzajnikiem)
___ ist das treueste aller Tiere. · Pies jest najwierniejszy z wszystkich zwierząt.
```

`new_words: show`: a new word comes alone in its message, and its question
follows after "dalej":

```
Nowe słowo · DE
der Hund (r.m., l.mn. die Hunde) /hʊnt/ [🔊 wymowa](https://upload.wikimedia.org/…) = pies
Der Hund ist das treueste aller Tiere. · Pies jest najwierniejszy z wszystkich zwierząt.

Napisz „dalej”, aby przejść do pytania, albo „znane”, jeśli to słowo było Ci znane przed kursem.
```

## Several cards (`batch` 2 or more)

Questions:

```
1. DE · pies (rzeczownik, z rodzajnikiem)
   ___ ist das treueste aller Tiere.
2. ES · stół (rzeczownik, z rodzajnikiem)
   ___ es de madera.
3. FR · czytać (czasownik)
   J'aime ___ le soir.

Odpowiedz numerami, np. „1. …”. Gdy nie pamiętasz, wpisz „?”.
```

Keep the order of `next`: the engine spreads the languages and keeps the cards
of one concept apart. With `new_words: show` introduce the new words of the
list together first and end the message.

Results:

```
1. ✓ wiem · der Hund · wróci za 4 dni
2. ≈ prawie (literówka) · la mesa /ˈme.sa/ [🔊 wymowa](https://upload.wikimedia.org/…) · wróci jutro
   La mesa es de madera. · Stół jest z drewna.
3. ✗ nie wiem · lire /liʁ/ [🔊 wymowa](https://upload.wikimedia.org/…) · wróci dziś w utrwalaniu
   J'aime lire le soir. · Lubię czytać wieczorem.
```

Error classes and parts of speech are named as in `shared/labels.md`. `back`
says when a card returns; `next_due` is the date itself.
