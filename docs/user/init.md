# Idea: półautomatyczny system monitorowania portfela.

## Problem
Mam inwestycje rozsiane po różnych brokerach i różnych systemach fiskalnych:
1. SIPP
2. ISA
3. GIA (konto inwestycyjne)
4. CFD (tu nie ma B&B rule)
5. Konto inwestycyjne GIA żony, ona nie pracuje, więc ma 3k rocznie wolne od podatku od zysków kapitałowych i 12k rocznie wolne od podatku dochodowego/dywidendy. Mogę bez kosztów przekazywać jej akcje z mojego GIA
6. Konto inwestycyjne w USA/Fidelity ze stock bonus z MSFT (sell only)

Mam tam nakupione mnóstwo różnych inwestycji. Część planowanych i długofalowych, część spekulacyjnie, część zupełnie losowo/kaprysy. Dałoby się istotnie ograniczyć złożoność tego portfela przy podobnych stopach zwrotu, a jednocześnie spekulacyjnie rotować inwestycje między 1-5 tak by minimalizować podatki oraz "przesuwać" realnie niedostępne środki na SIPP do obrotu bierzącego GIA/ISA.

## Idea
System wieloagentowy oparty o role-play filmu Margin Call, gdzie by nawzajem kontestowali stwoje tezy inwestycyjne, robili research i pomogli mi stabilizować portfel.

### Wstępny pomysł na ten LARP

#### Scena i aktorzy
1. Peter Sullivan - geniusz/quant, czyli agent który ma zbierać wszystkie możliwe dane i wyekstrachować z nich kluczowe sygnały. 
2. Sarah Robertson - ona ma tworzyć model na podstawie którego będziemy przewidywać przyszłość i korygować go przyszłymi faktami
3. Jared Cohen - planowanie inwestycji: to jest ten cwaniak co wymyślił że jak kupimy short na SIPP i long na ISA to de facto przesuwamy pieniądze do ISA, o ile nasza predykcja jest poprawna. To jest gość który ma wymyślić plan inwestycyjny na następne pół roku
4. Eric Dale - krytyk, on ma na podstawie danych od Petera kontestować plany Simona i Sary. 
5. Will Emerson - gość od analizy technicznej ma podawać czysto mechanizne predykcje analizy technicznej

W tym gronie oni debatują i ustalają konsensus co robić.
Wchodzi tu:
6. Sam Rogers, on ma dbać by to było legalne i by dało się to wykonać i sprawdzać np czy nas nie zjedzą opłaty transakcyjnie. Parzyć co kupić lepiej na 212, co na FreeTrade etc. Odpowiadać za weryfikacje czy plan da się wykonać. On też ma być chairmanem tego wirtualnego spotkania.

no i jeszcze na koniec, jesliby nie było konsensusu, albo predykcje by się miały rozjeżdżać na białym koniu jest
7. John Tuld - on ma rostrzygać remisy, decydowac kiedy łapać spadające noże, a kiedy panikować. Ma reprezentować zarówno guzik "AZ-5" jak i planowanie długoterminowe (2-5 lat).

#### System
Dodatkowo powinieniem mieć wszystkie pobrane transakcje i stany portfela.
Plus mechanizm pobierania danych z sieci, zarówno dla "riserchu" agentów, jak i po prostu: ceny, wykresy

#### Cel
Pierwszym zadaniem byłaby konsolidacja portfela w nowym roku podatkowy. Pozbycie się toksycznych lewarowanych ETFów z "long term hold" i zasanawianie się czy obecny Fear&Greed index oznacza ze mam kupować czy sprzedawać.

## Otwarte kwestie
#### W czym to zaimplementować? 
Pomysł: python w wersji "jak F#" czyli pydantic + typing + pyright stric.

Do tego dane w plikach, format pandas, bez nadmiernego skupienia się na zaawansowanych frameworkach ETL. 

Framework: docelowo LangGraph.
Chodzi o to by "logika biznesowa" była wyizolowana od LLMów i formatów danych. W sensie możemy zacząć od prostego skrypu i agentów a jak się zaczną trudnośc: langgraph.
Zwłaszcza kwestia *orchestration* będzie trudna, bo nie wiem czy wybrać hierarchical, magentic one, groupchat etc.

#### Kwestia integracji z portfelem
Na razie chyba bym po prostu pobierał dane ręcznie do .csv i miał komplet narzędzi do ekstrakcji i konsolidacji takich danych. 

**Przy okazji powinno mi to na bierząco mówić:**
1. jakie aktywa są pod B&B rule
2. jaki jest mój stan portfela i zobowiązań podatkowych na dziś
3. jakie są plany inwestycyjne


Potem bym chciał trochę integrować te portfele bo obecnie mam:
1. (ISA) Saxo
2. (ISA) XTB
3. (ISA) FreeTrade
4. (ISA) Trading212
5. (GIA) Interactive Brokers
6. (GIA) FreeTrade
7. (GIA) Trading212
8. (GIA) Interactive Investors
9. (ESPP) Fidelity
10. (SIPP) Interactive Investors
11. (GIA) Saxo
12. (SIPP) Interactive Investors
13. (CFD) Plus500
14. (CFD) XTB
15. Krypto na CoinBase

Dużo za dużo i w sumie z takiego FreeTrade bym mógł wogóle zrezygnować. No ale to osobna kwestia, bo każde konto ma swoje wady i zalety i portfele akcji dostępnych są różne (np akcje z Polski czy Czeską zrbojenówkę mogę kupować tylko na SAXO)


 






