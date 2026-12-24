# pano2gpx

Export de tracés **GPX** depuis les séquences (collections) du dump **GeoParquet
de Panoramax** — un fichier GPX par séquence, points ordonnés par horodatage
des images.

Aucune API HTTP n'est appelée : le dump Parquet est interrogé directement en
SQL via [DuckDB](https://duckdb.org), en local ou à distance (lectures par
plages HTTP, seules les zones utiles du fichier sont lues).

## Installation

```bash
uv sync
```

Le projet requiert Python ≥ 3.12. Lancez ensuite `uv run pano2gpx --help`.

## Source des données

- Dump GeoParquet officiel : <https://api.panoramax.xyz/data/geoparquet/panoramax.parquet>
  (export hebdomadaire, ~27 Go, schéma STAC en bêta).
- Vous pouvez aussi fournir un fichier `.parquet` téléchargé localement
  (`--source chemin/vers/fichier.parquet`).
- Licence du dump : **Licence Ouverte 2.0** ; photos **CC BY-SA** (vérifier le
  champ `license` par image). L'attribution reste à la charge de l'utilisateur
  s'il redistribue les tracés exportés.

> **Note réseau** : pour interroger le dump à distance, DuckDB télécharge son
> extension `httpfs` depuis duckdb.org (au premier usage uniquement). Il ne
> s'agit pas de l'API Panoramax.

## Usage

```bash
# Inspecter le schéma du dump et afficher des lignes d'exemple
uv run pano2gpx inspect --source https://api.panoramax.xyz/data/geoparquet/panoramax.parquet

# Lister les séquences d'une zone (bbox ouest,sud,est,nord)
uv run pano2gpx list --source … --bbox 2.30 48.83 2.38 48.89

# Exporter les séquences d'un auteur, filtrées par date
uv run pano2gpx export --source … --author mon_pseudo --since 2024-06-01 --until 2024-07-01 --output-dir out/

# Exporter les séquences « vélo »
uv run pano2gpx export --source … --transport bike --output-dir out/

# N'exporter que les traces d'au moins 5 km (longueur great-circle cumulée)
uv run pano2gpx export --source … --bbox 2.30 48.83 2.38 48.89 --min-length 5000 --output-dir out/

# Découvrir les tags sémantiques disponibles (requête coûteuse)
uv run pano2gpx tags --source … --bbox 2.30 48.83 2.38 48.89
```

### Filtres (communs à `list`, `export` et `tags`)

| Option | Description |
| --- | --- |
| `--bbox O S E N` | boîte englobante (longitudes/latitudes décimaux) |
| `--collection ID` | identifiant(s) de séquence (répétable, OU) |
| `--instance NOM` | nom d'instance Panoramax (répétable, OU) |
| `--since` / `--until` | bornes de date/heure de capture (ISO 8601) |
| `--author NOM` | compte Panoramax auteur des images (répétable, OU) |
| `--transport MODE` | tag sémantique `transport` : `car`, `bike`, `walk`, … (répétable, OU) |
| `--min-length MÈTRES` | longueur minimale du tracé en mètres — `list` et `export` uniquement |

### Sortie GPX

Un fichier par séquence, nommé `{horodatage_debut}_{collection}.gpx` (le
préfixe est l'heure de début de la séquence, ISO 8601 en UTC, précision à la
seconde). GPX 1.1 minimal : uniquement le tracé horodaté, `trkpt` avec
latitude/longitude et heure de capture. Les images sans géométrie ni
horodatage sont écartées et comptées dans le journal. `--min-photos N` ignore
les séquences de moins de N points.

`list` affiche la longueur de chaque tracé (colonne « longueur »).
`--min-length MÈTRES` ignore les séquences dont le tracé mesure moins de
MÈTRES mètres : longueur calculée comme la somme des distances great-circle
entre points consécutifs (formule de haversine, rayon WGS84), dans l'ordre
horodaté.

## Points d'attention

- **Auteur** : c'est le nom du *compte Panoramax* (colonne `providers`), pas
  l'auteur EXIF — le dump ne contient pas les données EXIF.
- **Transport** : tag sémantique rare (~5 M d'images sur ~125 M, déc. 2026) ;
  la plupart des séquences n'en ont pas. Le tag est typiquement porté au niveau
  de la séquence ; s'il ne couvre qu'une partie d'une séquence, seuls les
  points correspondants sont exportés.
- Les colonnes `providers`/`semantics` ne sont pas triées spatialement : des
  filtres auteur/transport seuls parcourent davantage le fichier qu'un filtre
  bbox (toujours par plages HTTP, sans téléchargement complet).
- Le schéma STAC GeoParquet étant en bêta, le SQL est centralisé dans
  `src/pano2gpx/source.py` pour absorber les évolutions ; `inspect` vérifie la
  présence des colonnes attendues.

### Vérifications effectuées sur le dump réel (décembre 2026)

- Le champ `bbox` d'une image est **exactement la géométrie du point**
  (comparé à la géométrie WKB) : l'export utilise donc `bbox.xmin/ymin` comme
  longitude/latitude, sans parsing WKB.
- Les identifiants de collection sont **uniques entre instances** (échantillon
  bbox Paris) : le regroupement par `collection` seul est suffisant.
- Requête distante DuckDB et export GPX réels testés de bout en bout.

## Développement

```bash
uv run pytest        # tests
uv run ruff check .  # lint
```

## Licence

Le code est publié sous **WTFPL** (Do What The F\*ck You Want To Public
License) — voir [LICENSE.txt](LICENSE.txt).

Note : cela ne concerne que le *code*. Les données traitées par l'outil
proviennent du dump GeoParquet de Panoramax, qui reste sous ses propres
licences (dump : Licence Ouverte 2.0 ; photos : CC BY-SA) — voir la section
« Source des données » ci-dessus.