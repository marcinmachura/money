# 🏛️ State of the Union — Projekt "Margin Call"

*Stan na: 11 kwietnia 2026*

---

## 1. Co to jest

System do zarządzania portfelem inwestycyjnym oparty na **multi-agentowej symulacji typu "Margin Call"**. 
Składa się z dwóch warstw:

1. **Data Pipeline** — ETL, który wczytuje dane transakcyjne z wielu brokerów, oblicza stan portfela, wzbogaca go o ceny rynkowe i P/L.
2. **Board Room Simulator** — system agentów LLM (Peter Sullivan, Jared Cohen, Sam Rogers, John Tuld), którzy w "sali konferencyjnej" debatują nad stanem portfela i głosują nad rekomendacjami.

---

## 2. Architektura systemu

```mermaid
graph TD
    A["portfolio/<br>broker_accountType/"] --> B["ETL<br>(etl.py)"]
    B --> C["Parsers"]
    C --> C1["freetrade.py"]
    C --> C2["trading212.py"]
    C --> C3["ii.py"]
    C --> C4["manual_dat.py"]
    B --> D["build_portfolio_snapshot()"]
    D --> E["PortfolioPosition[]"]
    E --> F["enrichment.py<br>(Yahoo Finance + cache)"]
    F --> G["Pozycje z cenami + P/L"]
    G --> H["list_shares.py<br>(raport CLI)"]
    G --> I["main.py<br>(Scenario DSL Engine)"]
    I --> J["scenario.txt"]
    J --> K["GroupChat<br>Peter → Jared → Sam"]
    K --> L["VOTE"]
    L --> M{"Dissent?"}
    M -->|Tak| N["John Tuld<br>(casting vote)"]
    M -->|Nie| O["Decyzja jednomyślna"]
```

### Rozkład kodu (1254 linii)

| Moduł | Plik | LOC | Opis |
|-------|------|-----|------|
| **Parsers** | [freetrade.py](file:///home/mmachura/src/my/money/src/data_pipeline/parsers/freetrade.py) | 30 | Parser CSV z Freetrade |
| | [trading212.py](file:///home/mmachura/src/my/money/src/data_pipeline/parsers/trading212.py) | 40 | Parser CSV z Trading 212 |
| | [ii.py](file:///home/mmachura/src/my/money/src/data_pipeline/parsers/ii.py) | 49 | Parser CSV z Interactive Investor |
| | [manual_dat.py](file:///home/mmachura/src/my/money/src/data_pipeline/parsers/manual_dat.py) | 83 | Parser ręcznego formatu .dat |
| **ETL** | [etl.py](file:///home/mmachura/src/my/money/src/data_pipeline/etl.py) | 136 | Orkiestrator: skanowanie folderów, dedup, snapshot |
| | [models.py](file:///home/mmachura/src/my/money/src/data_pipeline/models.py) | 34 | Pydantic: BrokerTransaction, PortfolioPosition |
| | [enrichment.py](file:///home/mmachura/src/my/money/src/data_pipeline/enrichment.py) | 150 | Yahoo Finance ceny, FX, cache, ticker heurystyki |
| **CLI** | [list_shares.py](file:///home/mmachura/src/my/money/src/list_shares.py) | 119 | Raport: pozycje, P/L, Transfer Out z Book Cost |
| **Agents** | [margin_call_larp.py](file:///home/mmachura/src/my/money/src/agents/margin_call_larp.py) | 91 | Klient LLM (Ollama/OpenAI-compatible) |
| | [prompts.py](file:///home/mmachura/src/my/money/src/agents/prompts.py) | 18 | Hardcoded prompty (legacy, zastąpione plikami) |
| **Tools** | [technical_analysis.py](file:///home/mmachura/src/my/money/src/tools/technical_analysis.py) | 112 | RSI, MACD, Bollinger, trend detection |
| **Engine** | [main.py](file:///home/mmachura/src/my/money/src/main.py) | 385 | Scenario DSL: GET_SHARES, GROUPCHAT, VOTE |

---

## 3. Co udało się zrobić

### 3.1 Data Pipeline (Warstwa danych) ✅

Punkt startowy: jeden plik CSV z jednego brokera, wczytywany "na pałę". 

**Teraz:**
- **7 folderów brokerów** skanowanych automatycznie z `portfolio/broker_accountType/`
- **4 dedykowane parsery**: Freetrade, Trading 212, II, manual `.dat`
- **Pełna separacja odpowiedzialności** (single-responsibility): każdy parser to osobny plik
- **Model transakcyjny** zamiast "stanu konta" — system sumuje `BUY` / `SELL` / `TRANSFER_OUT` i oblicza niezamknięte pozycje
- **Deduplication** dla Trading 212 (nakładające się eksporty CSV)
- **Cross-validation** przygotowana (snapshot II vs wyliczenia ETL)
- **P/L w GBP** z historycznym kursem FX per transakcja
- **Transfer Out** jako osobna tabela z uśrednioną ceną zakupu i Book Cost w GBP
- **Cache** cen Yahoo Finance (`--cache cache.json`)

### 3.2 Board Room Simulator (Warstwa agentów) ✅

- **Scenario DSL** (`scenario.txt`) — deklaratywny skrypt sterujący symulacją:
  ```
  ~GET_SHARES()~
  ~QUESTION()~
  ~SELECT_POSITIONS(bottom=10)~
  ~FETCH_TA()~
  ~GROUPCHAT(peter_sullivan, jared_cohen, sam_rogers)~
  ~VOTE()~
  ```
- **GroupChat**: round-robin z attributed transcript (każdy agent widzi kto co powiedział)
- **Vote**: formalne głosowanie z `[CALL_VOTE: <motion>]`
- **Votum Separatum**: John Tuld wchodzi wyłącznie gdy jest brak jednomyślności
- **Konfigurowalne modele**: `config/model_mapping.yml` mapuje persony na modele (llama3, qwen3, deepseek-r1, phi4)
- **Technical Analysis** wstrzykiwany do Petera Sullivana (RSI, MACD, Bollinger Bands, trend)

---

## 4. Z czym długo walczyliśmy (lekcje)

### 4.1 Parsowanie Trading 212 — "Market buy" vs "Buy"
> **Problem**: Trading 212 używa egzotycznych nazw akcji jak `Market buy`, `Market sell`, `Stock distribution`, `Transfer out`. Pierwotny parser szukał dosłownie `BUY` i `SELL`, więc nie wczytywał żadnych transakcji.
> 
> **Rozwiązanie**: Rozbiliśmy to na `'BUY' in action_raw` (łapie `Market buy`), osobno `TRANSFER_OUT`, i `Stock distribution` → `BUY`.

### 4.2 Ujemne pozycje na GIA — paradoks księgowy
> **Problem**: Po naliczeniu transakcji z niepełnej historii (plik CSV obcięty datą), system pokazywał ujemną ilość akcji na rachunkach GIA/ISA, co jest fizycznie niemożliwe.
>
> **Rozwiązanie**: Dodaliśmy logikę warunkową: konta `CFD` zachowują ujemne pozycje (faktyczne shorty), a konta spot (`GIA`, `ISA`, `SIPP`) odsiewają pozycje ≤ 0 — to po prostu zamknięte/wytransferowane instrumenty.

### 4.3 Waluta — ciche przekłamanie
> **Problem**: Parser `.dat` zakodował all currencies na `GBP`. IGLN notowany w USD na Trading 212 wyglądał jak zakupiony za funty. CFD:BA.US (Boeing) w GBP dał zupełnie błędny P/L.
>
> **Rozwiązanie**: Multi-etapowe:
> 1. Parser `.dat` teraz czyta kolumnę waluty z danych
> 2. Trading 212 bierze walutę z `Currency (Total)` 
> 3. Enrichment nie nadpisuje `total_invested_gbp` jeśli ETL dostarczył ją explicite
> 4. Transfer Out wylicza Book Cost historycznym kursem USD/GBP z dnia zakupu

### 4.4 Contract value dla CFD na towary
> **Problem**: `CFD:GOLD, 0.013, 4690.41, USD, 4577.77` — pięciokolumnowy format z opcjonalną wartością kontraktu w GBP.
>
> **Rozwiązanie**: Parser `.dat` sprawdza: czy 4. kolumna to waluta (alpha) czy liczba? Jeśli waluta → currency. 5. kolumna → contract_value_gbp. Na tej podstawie oblicza contract_multiplier.

### 4.5 Separator dziesiętny `,` vs `.`
> **Problem**: `AMZN,1,220,57,USD` — polski przecinek zamiast kropki w pliku `.dat`. System widział `220` jako cenę i `57` jako kolejną kolumnę.
>
> **Rozwiązanie**: Naprawiliśmy dane źródłowe. Parser **nie** próbuje domyślać się intencji (too fragile).

### 4.6 Identity confusion w GroupChat
> **Problem**: Agenci zaczynali mówić "jako Peter" choć byli Jaredem. Wynikało to z przekazywania raw `history` do Ollama — model widział wcześniejsze assistant replies i myślał, że to on je napisał.
>
> **Rozwiązanie**: Każdy agent dostaje czyste wywołanie: system prompt + jeden user message z **attributed transcript** (nagłówki: `PETER SULLIVAN: ...`, `JARED COHEN: ...`). Zero raw history.

---

## 5. Obecna struktura katalogów

```
money/
├── config/
│   ├── llm_endpoint.yml           # URL + API key
│   └── model_mapping.yml          # persona → model
├── personas/
│   ├── peter_sullivan.txt         # Quant, ryzyko
│   ├── jared_cohen.txt            # Planner, rebalancing
│   ├── sam_rogers.txt             # Moderator, realiści + CALL_VOTE
│   └── john_tuld.txt              # CEO, tie-break
├── portfolio/
│   ├── 212_gia/                   # Trading 212 GIA (CSV × 4)
│   ├── 212_isa/                   # Trading 212 ISA (CSV × 4)
│   ├── freetrade_gia/             # Freetrade GIA (CSV × 1)
│   ├── ii_gia/                    # II GIA (transactions + snapshot)
│   ├── ii_sipp/                   # II SIPP (transactions + snapshot)
│   ├── xtb_isa/                   # XTB ISA (dat)
│   ├── xtd_cfd/                   # XTB CFD (dat)
│   └── fidelity_gia/              # Fidelity GIA (dat)
├── src/
│   ├── data_pipeline/
│   │   ├── parsers/               # 4 dedykowane parsery
│   │   ├── etl.py                 # orchestration + dedup
│   │   ├── models.py              # BrokerTransaction, PortfolioPosition
│   │   └── enrichment.py          # Yahoo Finance + FX + cache
│   ├── agents/
│   │   ├── margin_call_larp.py    # LLM client (Ollama/OpenAI)
│   │   └── prompts.py             # legacy hardcoded prompts
│   ├── tools/
│   │   └── technical_analysis.py  # RSI, MACD, Bollinger, trend
│   ├── list_shares.py             # CLI raport portfela
│   └── main.py                    # Scenario DSL Engine
├── docs/
│   ├── user/
│   │   ├── init.md                # Twoje notatki startowe
│   │   └── TODO.txt               # Backlog (ludzki)
│   ├── llm/
│   │   ├── CODING_STYLE.md        # Zasady dla agenta i kodu
│   │   └── CLAUDE_CODE.md         # Flagi środowiska dla LLM tooling
│   ├── config/
│   │   ├── scenario.md            # Deklaratywny scenariusz symulacji
│   │   └── problem_definition.txt # "Pytanie do zarządu"
│   └── generated/
│       ├── stateOfTheUnion.md     # Stan projektu i roadmapa
│       ├── plan.md                # Plan publikowalnego v0.1
│       ├── implementation.md      # Pierwotny opis celu projektu
│       ├── implementation_plan.md # Szczegółowy plan wdrożenia
│       └── steps.md               # Krótka lista kroków/checklista
├── cache.json                     # Cached Yahoo Finance prices
└── money.yml                      # Definicja środowiska Conda
```

---

## 6. Co dalej — Roadmap

### 🔴 Priorytet 1 — Dane (TODO sekcja A)

| # | Zadanie | Status | Komentarz |
|---|---------|--------|-----------|
| A.1 | ii (SIPP + GIA) | ✅ | Parser gotowy, snapshoty odczytywane |
| A.2 | Cross-validation Transfer Out ↔ ii | 🟡 | Przyczółek gotowy (`snapshot` flagowana), brak porównania |
| A.3 | Dłuższe dane z 212 (ISA + GIA) | ✅ | 4 pliki ISA, dedup działa |
| A.4 | Freetrade (ISA + GIA) | 🟡 | GIA działa, brak ISA danych |
| A.5 | IBKR | 🔴 | Brak parsera, brak danych |
| A.6 | Plus500 (dat) | 🔴 | Parser `.dat` gotowy, brak danych |
| A.7 | Fidelity | ✅ | MSFT wczytany z .dat w USD |
| A.8 | CFD log transakcji | 🟡 | Ręczny `.dat` działa, brak logów z brokera |

### 🟡 Priorytet 2 — Agenci (TODO sekcja B)

| # | Zadanie | Status | Propozycja rozwiązania |
|---|---------|--------|------------------------|
| B.1 | Sara Robertson (analiza fundamentalna) | 🔴 | Nowa persona + dedykowane narzędzie (sub-agent lub MCP) |
| B.2 | Eric Dale (risk management / kwantytatywna) | 🔴 | Persona z fokusem na VaR, korelacje, concentration risk |
| B.3 | Prompty zbyt spolegliwe | 🔴 | **Kluczowe**: prompty muszą prowokować napięcie, np. "jeśli nie zredukujemy tej pozycji dziś, poniesiemy X% dodatkowego ryzyka" |
| B.4 | Brak sensownego celu | 🔴 | **To jest główna słabość.** Agenci gadają, ale za ich debatami nie ma zdefiniowanego KPI. Propozycja niżej ↓ |

> [!IMPORTANT]
> **Brak sensownego celu** to największy problem systemu. Propozycje:
> 1. **Cel ilościowy**: "Zmniejsz concentration risk top-5 pozycji z 60% do 40% portfela w ciągu 3 miesięcy"
> 2. **Cel podatkowy**: "Zmaksymalizuj wykorzystanie ISA allowance; przenieś £20k w tax-efficient assets"  
> 3. **Cel risk-adjusted**: "Osiągnij Sharpe Ratio > 1.0 na poziomie portfela"
> 4. **Emergency mode**: System wykrywa czerwone flagi (>50% w jednym tickerze, lewarowane ETFy >20% portfela) i automatycznie uruchamia scenariusz

### 🟢 Priorytet 3 — Publikacja (TODO sekcja D)

| # | Zadanie | Status |
|---|---------|--------|
| D.1 | Fejkowe dane demo | 🔴 |
| D.2 | Audit kluczy/danych osobistych | 🔴 |
| D.3 | Git repo | 🔴 |
| D.4 | Separacja `private/` (gitignore) | 🔴 |

### 🔵 Priorytet 4 — Narzędzia (TODO sekcje G, H)

| Narzędzie | Status | Trudność |
|-----------|--------|----------|
| Capital Gain Tax Calculator | 🔴 | Średnia — wymaga FIFO/share pooling logic (UK rules) |
| Portfolio Snapshot → export (np. do Perplexity) | 🔴 | Łatwa — JSON/CSV dump istniejących danych |
| Analiza techniczna jako MCP | 🔴 | Średnia — wymaga MCP server wrappera |
| Analiza fundamentalna jako sub-agent | 🔴 | Trudna — wymaga dobrych źródeł (financial APIs) |
| Bloomberg Terminal (TUI) | 🔴 | Zabawa — ktoś to faktycznie zrobił: `openbb-terminal` |

---

## 7. Moje rekomendacje (opinia agenta kodującego)

### Najbliższe sesje powinny zaadresować:

1. **Cross-validation II snapshots** — mamy dane, mamy parser. Wystarczy napisać `cross_validate(snapshot, computed_positions)` i wypisać różnice. To da confidence w dane.

2. **Nadanie celu agentom** — bez tego sekcja B jest skazana na porażkę. Proponuję:
   - Dodać do `scenario.txt` komendę `~OBJECTIVE()~` ładowaną z pliku (np. `objective.txt`)
   - Obiektyw powinien być **mierzalny**: "Portfolio jest za bardzo skoncentrowane. Top 3 pozycje stanowią X%. Plan na 6 miesięcy."
   - Peter dostaje dane i cel → wylicza, gdzie jesteśmy vs cel
   - Jared planuje jak dojść do celu
   - Sam weryfikuje wykonalność

3. **Sara Robertson & Eric Dale** — ale dopiero PO ustaleniu celu. Sara mogłaby dostarczać macro view ("sektor tech jest overvalued bo P/E > 30"), Eric oblicza VaR i korelacje. Ale bez celu to są monologi.

4. **FIFO / Share Pooling (UK)** — to jest fundamentalne dla Capital Gains Tax i powinno w pewnym momencie trafić do `build_portfolio_snapshot()`. UK uses "Section 104 share pooling" (average cost basis), nie FIFO.

5. **Separacja danych prywatnych** — zanim pójdzie na GitHuba:
   ```
   money/
   ├── portfolio/          → .gitignore (cały folder)
   ├── portfolio_demo/     → git tracked (fejkowe dane)
   ├── cache.json          → .gitignore
   └── config/llm_endpoint.yml → .gitignore (ma API keys)
   ```

> [!TIP]
> **main.py wymaga małej aktualizacji** — `execute_get_shares()` na linii 32 nadal wywołuje `run_etl()` bez rozpakowywania drugiego elementu tuple (transactions). Wymaga fix: `positions, _ = run_etl(data_dir)`.
