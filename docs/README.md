# Idea
System wieloagentowy który odgrywa naradę z filmu "Margin Call" ale dyskutuje o twoim portfolio

# funckcje dodatkowe
1. parsowanie danych z eksportu od brokerów (UK): 212, ii, SAXO, freetrade
2. częsciowy support: IBKR, Plus500, XTB, fidelity
3. obliczanie podatku (capital gains) w UK z uwzględnieniem B&B 

# Dokumentacja

Folder `docs/` został podzielony na cztery sekcje, żeby rozdzielić notatki użytkownika, instrukcje dla agentów, pliki konfiguracyjne scenariusza oraz dokumenty generowane lub planistyczne.

## Układ katalogów

- `docs/user/` — Twoje teksty robocze i notatki startowe (`TODO.txt`, `init.md`)
- `docs/llm/` — instrukcje dla LLM-ów i agentów (`CODING_STYLE.md`, `CLAUDE_CODE.md`)
- `docs/config/` — pliki sterujące scenariuszem i pytaniem wejściowym (`scenario.md`, `problem_definition.txt`)
- `docs/generated/` — dokumenty opisujące stan projektu, plany i artefakty planistyczne (`stateOfTheUnion.md`, `plan.md`, `implementation.md`, `implementation_plan.md`, `steps.md`)

Jeżeli pojawią się nowe dokumenty, najlepiej odkładać je od razu do jednej z tych sekcji zamiast odtwarzać dawny mieszany układ.
