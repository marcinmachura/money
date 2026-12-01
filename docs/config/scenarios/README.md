# Scenariusze

Każdy scenariusz trzymaj w osobnym katalogu:

`docs/config/scenarios/<nazwa>/scenario.md`
`docs/config/scenarios/<nazwa>/default_question.txt`

Jeżeli chcesz używać tego samego scenariusza z wieloma pytaniami, trzymaj pytania osobno w:

`docs/config/questions/<nazwa>.txt`

Przykład uruchomienia:

```bash
python src/main.py --scenario default
python src/main.py --scenario moj_drugi_case
python src/main.py --scenario default --question msft_trim
python src/main.py --scenario default --question etf_cleanup
```

Jeżeli nie podasz `--scenario`, aplikacja użyje starego układu kompatybilnego wstecznie:

- `docs/config/scenario.md`
- `docs/config/problem_definition.txt`

Kolejność wyboru pytania jest taka:

1. `--question <nazwa>` → `docs/config/questions/<nazwa>.txt`
2. pytanie lokalne dla scenariusza → `docs/config/scenarios/<scenariusz>/default_question.txt`
3. stary fallback → `docs/config/problem_definition.txt`