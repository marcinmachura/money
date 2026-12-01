# Pytania

To są konkretne pytania lub dyrektywy wrzucane do już zdefiniowanego scenariusza.

Każdy plik pytania trzymaj jako:

`docs/config/questions/<nazwa>.txt`

Przykłady:

```bash
python src/main.py --scenario default --question msft_trim
python src/main.py --scenario default --question tax_rotation
```

To pozwala używać tego samego `scenario.md` z wieloma różnymi pytaniami bez duplikowania całego scenariusza.