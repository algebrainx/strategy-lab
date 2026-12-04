# strategy-lab

**Lokale Backtesting-Engine, Strategie-Galerie und MCP-Server in einem abhängigkeitsfreien Python-Paket.**
Einfache Handelsstrategien laufen auf dem eigenen Rechner, erscheinen als Galerie aus Karten (Equity-Sparkline,
Kennzahlen, Filter, Sortierung) und können von KI-Agenten per MCP aufgelistet, ausgeführt, verglichen und optimiert werden.

*English: [README.md](README.md)*

![Galerie](docs/gallery.png)

> **Wichtig.** Backtests sind **keine Prognosen**. Die mitgelieferten Demodaten sind **synthetisch** (seed-basierter
> Zufallsgenerator) und sagen nichts über echte Märkte aus. Kosten sind nur vereinfacht modelliert, Parameter-Suchen
> neigen zu Overfitting, und nichts hier ist Anlageberatung. Das Repo enthält **keinen Live-Handel**.

## Schnellstart (60 Sekunden)

Nur Python 3.9+ nötig, keine Pakete.

```bash
git clone https://github.com/algebrainx/strategy-lab && cd strategy-lab
python -m stratlab list                  # Strategien
python -m stratlab compare               # alle Strategien auf synthetischen Daten
python -m stratlab gallery               # schreibt strategy-gallery.html (per Doppelklick/file:// nutzbar)
python -m stratlab serve                 # Galerie + JSON-API auf http://127.0.0.1:8765
python -m stratlab optimize sma_cross    # In-Sample vs. Out-of-Sample, mit Overfitting-Warnung
python -m unittest discover -s tests     # Tests
```

Eigene Daten: `python -m stratlab sample-data -o data/sample.csv`, dann `python -m stratlab run sma_cross --csv data/sample.csv`.
Spaltennamen der CSV sind flexibel (date/time, open, high, low, close, volume).

## MCP einrichten

```bash
claude mcp add strategy-lab -- python -m stratlab mcp
claude mcp add strategy-lab -e STRATLAB_DATA_DIR=/pfad/zu/data -- python -m stratlab mcp
```

Für Claude Desktop siehe [`examples/mcp-config.json`](examples/mcp-config.json). Tools: `list_strategies`,
`describe_strategy`, `run_backtest`, `compare_strategies`, `optimize_strategy`, `generate_gallery`. CSV-Eingaben und
Ausgaben sind auf `STRATLAB_DATA_DIR` (Standard `./data`) beschränkt; Pfad-Traversal wird abgelehnt. Größen sind begrenzt
(max. 20.000 Bars, max. 500 Grid-Kombinationen).

## Kein Lookahead

Signale entstehen am Bar-Schluss und werden zum **Open des nächsten Bars** ausgeführt (mit Gebühren und Slippage in bps).
Das ist im Engine-Code erzwungen und getestet, u. a. mit einem Präfix-Test, der jede Strategie auf verkürzten Daten
laufen lässt und identische Equity-Werte verlangt.

## Docker

```bash
docker build -t strategy-lab .
docker run --rm strategy-lab compare
docker run --rm -p 127.0.0.1:8765:8765 strategy-lab serve --host 0.0.0.0
```

Im Container muss `serve` mit `--host 0.0.0.0` laufen, damit der Port erreichbar ist; veröffentliche ihn nur auf
`127.0.0.1` (keine Authentifizierung). Unter Windows Ordner einbinden: `-v "${PWD}\data:/data"` (PowerShell) bzw.
`-v "%cd%\data:/data"` (cmd); der Ordner muss in Docker Desktop freigegeben sein.

## Grenzen

Synthetische Daten; vereinfachte Kosten (keine Liquidität, Spreads, Steuern); Tagesbars (252 Perioden/Jahr, Risikofreier
Zins 0); ein Instrument, eine Position. Details im englischen [README](README.md#limitations).

## Lizenz

MIT, siehe [LICENSE](LICENSE). Keine Anlageberatung.
