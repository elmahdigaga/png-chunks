# png-chunks

Un script Python qui liste les chunks d'un fichier PNG au format CSV : type, taille,
CRC lu et recalculé, et entropie des données.

```console
$ python3 challenges.py tests/data/basn0g01.png
type, size, CRC, CRC_ref, entropy
IHDR,13,0x5b014759,0x5b014759,0.99
gAMA,4,0x31e8965f,0x31e8965f,2.00
IDAT,91,0xd02f14c9,0xd02f14c9,6.17
IEND,0,0xae426082,0xae426082,0.00
```

Python 3.9+, biblio standard uniquement.

## Ce que lit le script

Un PNG commence par une signature de 8 octets, puis enchaîne des chunks jusqu'à IEND.
Chaque chunk a la même forme :

```
┌──────────────┬──────────┬────────────────────┬─────────┐
│ longueur (4) │ type (4) │ données (longueur) │ CRC (4) │
└──────────────┴──────────┴────────────────────┴─────────┘
               └──── couverts par le CRC ──────┘
```

La longueur est un entier big-endian qui ne compte que les données. Le CRC-32 porte sur le
type et les données :

```
offset  0          8                33          49                   152          164
        ├──────────┼────────────────┼───────────┼────────────────────┼────────────┤
        │signature │ IHDR (13)      │ gAMA (4)  │ IDAT (91)          │ IEND (0)   │
```

## Les colonnes

| Colonne   | Contenu |
|-----------|---------|
| `type`    | le type du chunk ; un octet non ASCII est affiché `\xNN` |
| `size`    | la taille des données, en octets |
| `CRC`     | le CRC-32 **lu** dans le fichier |
| `CRC_ref` | le CRC-32 **recalculé** sur le type et les données |
| `entropy` | l'entropie de Shannon des données, en bits par octet (de 0 à 8), deux décimales |

Quelques choix d'interprétation de l'énoncé :

- `CRC` puis `CRC_ref` suivent l'ordre de « lu et calculé ». Quand ils diffèrent, le chunk
  est corrompu : le script le montre et continue.
- L'en-tête est recopié tel quel, espaces compris. Pour relire la sortie avec le module
  `csv`, utiliser `skipinitialspace=True`.
- Un chunk vide, comme IEND, a une entropie de 0.00.

> [!NOTE]
> Sur n octets, l'entropie ne peut pas dépasser log2(n) : il y a au plus n valeurs
> différentes. IHDR fait toujours 13 octets, donc son entropie est au plus
> log2(13) ≈ 3,70.

## Fichiers abîmés ou piégés

Le script ne fait pas confiance au fichier. Le CSV va sur stdout, les messages sur stderr.

| Cas | Ce qui se passe | Code de sortie |
|-----|-----------------|:---:|
| Signature invalide | `error:`, aucune ligne | 1 |
| Fichier tronqué | les chunks complets sont listés, puis `error:` avec l'offset | 1 |
| Longueur plus grande que le fichier | idem, sans tenter de lire | 1 |
| CRC faux | ligne normale, `CRC` ≠ `CRC_ref`, et `warning:` | 0 |
| Type invalide (autre chose que des lettres ASCII) | ligne normale, et `warning:` | 0 |
| IEND absent | `warning:` | 0 |
| Données après IEND | `warning:` avec leur taille et leur offset | 0 |

La longueur d'un chunk est comparée à ce qui reste dans le fichier avant toute lecture :
une longueur forgée, comme un chunk de 2 Go annoncé dans un fichier de 164 octets, est
signalée tout de suite, avec son offset.

Les données sont lues par blocs de 1 Mio : le CRC et le comptage des octets avancent au
fil de la lecture, et la mémoire reste la même quelle que soit la taille d'un chunk.

Pour les données après IEND, le script donne leur taille et leur offset, pour pouvoir les extraire.

## Tests

```console
$ python3 -m venv .venv && . .venv/bin/activate
$ pip install -r requirements-dev.txt
$ pytest
```

Les tests lancent le script comme un utilisateur et vérifient la sortie exacte, les
messages et les codes de sortie. Ils utilisent trois fichiers de
[PngSuite](http://www.schaik.com/pngsuite/), la suite de test de référence du format
(dont un CRC faux et une signature abîmée par un transfert 7 bits), et des fichiers
fabriqués à partir d'eux : tronqué, longueur forgée, données après IEND, IEND absent.

À chaque push, GitHub Actions relance les tests de Python 3.9 à 3.15.

## Limites et pistes

- Le script vérifie la structure, pas le sens : il ne contrôle ni l'ordre des chunks
  (IHDR en premier, IDAT consécutifs), ni les valeurs d'IHDR, ni le flux compressé d'IDAT.
- Sur un petit chunk, l'entropie est plafonnée par log2(taille).
