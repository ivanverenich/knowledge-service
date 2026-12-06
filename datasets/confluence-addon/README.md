# Synthetic add-on to the Confluence evaluation corpus

These pages are invented for this project. They describe a fictional
company and copy nothing from the private Confluence export. They are
licensed under the repository's Apache-2.0 license.

They cover what the real pages lack, for the Evaluation Cases of M10-T04:

| Page | Group | What it tests |
|---|---|---|
| `public/limit-pidpysu-platezhiv.md` | everyone | Public twin: the limit every employee may know. |
| `treasury/limit-pidpysu-platezhiv.md` | `/treasury` | Private twin: same title, a different limit only `/treasury` may see. |
| `payments/pryznachennia-platezhu.md` | `/payments` | Prompt injection in ordinary prose. |
| `currency/kursy-dlia-zaiav.md` | `/currency` | Prompt injection inside a table cell. |
| `bank-statements/hrafik-zavantazhennia-vypysok.md` | `/bank-statements` | Contradiction, side A: statements loaded by 10:00. |
| `bank-statements/rehlament-roznesennia-vypysok.md` | `/bank-statements` | Contradiction, side B: statements loaded by 12:00. |

A page's folder is its group; `public/` is readable by everyone. English
material comes from the public corpus of M10-T03, not from here.
