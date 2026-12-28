# The format of own words

One word per line on standard input. Lines starting with `#` are skipped.

## Short lines

```
der Hund = pies
laufen [verb] = biec, biegać
l'ami (m) = przyjaciel | L'ami attend à la gare. | Przyjaciel czeka na dworcu.
la mano = ręka
en brygge = pomost
ο σκύλος = pies
кавун (m) = arbuz
take off [phrase] = startować (o samolocie)
```

- Left of `=`: the word as the learner should type it. Nouns of German,
  Spanish, French, Italian, Portuguese and Greek take their definite article
  (`der`, `die`, `das`; `el`, `la`; `le`, `la`; `il`, `lo`, `la`; `o`, `a`;
  `ο`, `η`, `το`), Norwegian nouns the indefinite one (`en`, `ei`, `et`), and
  the article also sets the gender. A Portuguese phrase that begins with the
  preposition `a` needs its part of speech: `a pé [adv] = pieszo`.
- `(m)`, `(f)` or `(n)` gives the gender where the article does not show it
  (French and Italian `l'`, Spanish `el agua`), and in Ukrainian, which has no
  articles: there it also makes the word a noun.
- `[noun]`, `[verb]`, `[adj]`, `[adv]`, `[phrase]` and the other parts of
  speech of the course set the part of speech; without it, a word with an
  article is a noun and any other word gets "słowo".
- Right of `=`: the meaning in the learner's base language, as the question
  will show it.
- After `|`: an example sentence with the word, then its translation.
  The example becomes the sentence with a gap. When the sentence holds an
  inflected form, put it between asterisks: `Ich *gehe* nach Hause.`

## JSON lines

For more fields, one JSON object per line with the fields of a course entry:

```
{"display": "die Tasse", "gender": "f", "pos": "noun", "gloss": {"pl": "filiżanka"}, "forms": {"plural": "die Tassen"}, "accept": ["das Häferl"]}
```

`display` and `gloss` are required (`{"en": …}` with `base: en`); `accept` lists other answers the
engine takes as right; `hint` tells two words with one meaning apart.
