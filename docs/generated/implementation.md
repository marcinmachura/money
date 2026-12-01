# Cel Projektu (wersja 0.1)

Zbudowanie pierwszej wersji (v0.1) systemu asystenta portfela opartego o wizję "Margin Call".
System ma za zadanie:
1. Skonsolidować pliki surowe z historiami transakcji od zróżnicowanych brokerów do ustrukturyzowanego formatu Pydantic/Pandas/Parquet.
2. Uruchomić w oparciu o lokalne modele z Ollama system wieloagentowy z podziałem na ściśle określone role (Peter Sullivan, John Tuld, itp.).
3. Przekazać agentom ustandaryzowane dane o portfelu. Ich zadaniem będzie wygenerowanie rekomendacji reallokacji kapitału, poczynając od największych pozycji i pozbycia się niechcianych ETFów, z uwzględnieniem pełnego kontekstu kont (ISA/GIA/SIPP).

## User Review Required

> [!WARNING]
> Ponieważ zgodnie z `docs/llm/CODING_STYLE.md` unikamy potężnych frameworków na rzecz KISS, system nie będzie korzystał z rozbudowanych i ciężkich silników ETL. Unikniem również zbyt pochopnego instalowania "czarnego pudełka" jakim bywa zaawansowany LangGraph. Część agentowa w v0.1 oprze się o czysty, sekwencyjny kod Pythona.

## Proposed Changes

### 1. Data Normalization (Zasady ETL w czystym Pandas)
Wyekstrahujemy logikę ładowania historii giełdowej (stare `uk_capital_gains_calculator.py` itp.) do czytelnych skryptów. Elementy kodu bedą tworzone po angielsku (wg. reguł), ale dokumenty projektowe po polsku.

#### [NEW] `src/data_pipeline/models.py`
- Definicja surowych struktur w **Pydantic v2** (np. `BrokerTransaction`, `PortfolioPosition`).
- Język: Kod całkowicie po angielsku, pliki opatrzone *Type Hintingiem* gotowym na ewaluację *Pyright strict`.

#### [NEW] `src/data_pipeline/etl.py`
- Funkcje parsujące pliki z katalogu `old/` i harmonizujące je do wspólnego widoku `pd.DataFrame`.
- Zbudowanie migawki (Snapshot): portfel zgrupowany sumarycznie, ułożony od największych pozycji do najmniejszych.

### 2. Multi-Agent Margin Call LARP System (Agenci LLM)
Skorzystamy z fundamentów testowych z `spikes/ollama_connection.py`. Mechanizm wyzwoli "spotkanie zarządu".

#### [NEW] `src/agents/margin_call_larp.py`
- Moduł orkiestracji (zamiast LangGraphu użyjemy prostego menedżera kolejności pytań do Ollama API za pomocą `requests`).
- Start od zaciągnięcia "twardych" statystyk do System Promptu roli analityka danych (Peter). Następnie pałeczkę przejmują planiści i ewaluatorzy (Jared i Sam), by na końcu rozstrzygnął (Tuld) ostateczną alokację.
- Wynik spotkania trafi jako tekst dyskusji strumieniowany do Terminala, plus krótkie podsumowanie rekomendowanej akcji do dokumentu.

#### [NEW] `src/agents/prompts.py`
- System Prompty dla głównych ról (angielskie) trzymane w słownikach. Przekazanie im reguł o `3k rocznie` zysków żony itp.

## Open Questions

> [!IMPORTANT]
> 1. Brak modelu *qwen3:8b*: Na jaki zainstalowany masz model (z wcześniej pobranej listy) przełożyć zapytania? Czy będzie to popularny `llama3:8b` czy `qwen2.5-coder:1.5b-base` a może `llama3.1:8b`? Uzyj Llama3.1:8b
> 2. LangGraph vs pętla w Pythonie: Zamierzam rozpocząć najprościej po Pythonowsku (`while`/`for` pętle między promptami ról). Zgadzasz się by LangGraph poczekał do v0.2?
> 3. Umiejscowienie logiki: Stworzę strukturę katalogu `src/` bazowo w głównym drzewie projektu, tak aby nie brudziła korzenia obok `docs/` i `old/`. Zgadzasz się?

## Verification Plan

### Automated Tests
- Skrypty muszą przejść 100% sprawdzenie klas **Pyright (strict)** bez ostrzeżeń.

### Manual Verification
- Uruchamiamy CLI narzędzia na suchych danych z portfela (u Ciebie lokalnie).
- Terminal wyświetli narracyjną kaskadę przemyśleń i obrad, wycelowanych na odpowiedź "Jak zaalokować akcje usuwając zbędny ballast z największych pozycji ETF". Będziesz mógł sprawdzić jakość rad Johna Tulda.


uzyj conda env nazywanego money