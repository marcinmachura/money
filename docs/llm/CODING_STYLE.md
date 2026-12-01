# CODING_STYLE.md

Ten dokument definiuje ostateczne wytyczne techniczne oraz zbiór zasad "Do's & Don'ts" podczas implementacji systemu monitorowania portfela. Głównym założeniem systemu jest prostota organizacyjna (KISS) oraz absolutna separacja warstw.

## 1. Język i Typowanie (Python w stylu F#)

**DO (Rób tak):**
*   Pisz kod w **Pythonie**, ale z surowością rodem ze statycznie typowanych języków funkcyjnych (takich jak F#).
*   Używaj **Pydantic v2** do definiowania struktur, walidacji klas i modeli (wszystkie transakcje i zgrupowane portfele to obiekty klasy, a nie "magiczne słowniki").
*   Stosuj kompletne adnotacje typów (Type Hinting) wszędzie – każda funkcja musi mieć zadeklarowany typ wejściowy i zwracany.
*   Wykorzystuj **Pyright** ustawionego w tryb **strict**. Jeśli kontroler typów wyrzuca ostrzeżenia, kod nie jest gotowy.
*   Zarządzaj zależnościami restrykcyjnie, używając **uv** (lub odpowiednika z *plikiem *.lock*), aby zminimalizować ryzyko ataku *package-injection*.
*   Używaj środowiska Conda opartego na pliku `money.yml` (wymagany Python 3.13). Instalowanie nowych zależności musi być odzwierciedlone w tym pliku.

**DON'T (Unikaj tego):**
*   Zakaz używania Node.js / JavaScript (traktowane jako ostateczność/tortury).
*   Nie pisz kodu bazującego na polimorfizmie rzutowanym w locie (`Any` lub zgadywanie typów).

## 2. Architektura i Separation of Concerns (Izolacja logiki)

**DO (Rób tak):**
*   **Separuj Logikę Biznesową od Frameworków LLM.** Algorytmy giełdowe (rozliczanie zysków, reguły podatkowe, identyfikacja B&B) muszą być zwykłymi, czystymi funkcjami w Pythonie. 
*   **Wykorzystaj framework LangGraph**, gdy potrzebujesz orkiestracji (hierarchical / groupchat / handoff). Agent to tylko nakładka na wyżej wymienioną, niezależną logikę biznesową. 
*   Zawsze zaczynaj implementację od najprostszego skryptu proceduralnego podpiętego pod terminal, by z czasem ubierać go w bardziej zaawansowane zachowania LLM w momentach, gdy faktycznie potrzebujesz agenta decyzyjnego.

**DON'T (Unikaj tego):**
*   Nigdy nie zamykaj logiki portfela ukrytej głęboko zintegrowanej w jednym bloku z Promptami i mechaniką agentów. Chcemy móc całkowicie wymienić framework w przyszłości bez przepisywania matematycznego "rdzenia" finansowego.

## 3. Przetwarzanie i Integracja Danych (KISS)

**DO (Rób tak):**
*   **Mniej kodu to lepszy kod.** Pisz kod zwięzły i czytelny (KISS). 
*   Dane przechowuj na dysku w zwykłych plikach tekstowych lub CSV wrzucanych manualnie przez użytkownika z wyciągów brokerskich.
*   Używaj **Pandas** jako formatu wsadowego i środowiska wektorowego do agregacji danych podczas ładowania ich do pamięci, ujednolicając wszystko do docelowych form (słowników/klas Pydantic).

**DON'T (Unikaj tego):**
*   Nie instaluj żadnych ciężkich, korporacyjnych systemów do bazodanówek (Postgres) ani dużych silników dla relacji. Stan oblicza się w locie i "zapomina".
*   Zakaz stosowania narzędzi data engineering oznaczonych jako "Pokemon-sounding names" (Airflow, dbt, Dagster, Mage, itp.). Mają to być czyste, czytelne w debugowaniu bloki/pętle iterujące po plikach umieszczonych w folderze. Ogranicz zewnętrzny *tooling* do absolutnego zera na tej płaszczyźnie.

## 4. Wyjście (Output)

**DO (Rób tak):**
*   Finalny wynik kalkulacji wstrzykuj do czytelnego, generowanego pliku (np. `Report.md`) lub bezpośrednio w Standard Output terminala. Agenci LLM zaczytują te informacje, by prowadzić debatę nad podjętymi już na surowo wnioskami matematycznymi.

## Język (ludzki).
DO (rób tak) Dokumentacje w plikach .md plisz po polsku
ALE programy .py, zmienne i komentarze w nich pisz po angielsku

