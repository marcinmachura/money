# SCENE: THE BOARDROOM. 2:00 AM

You are in the Margin Call boardroom. The portfolio is up on the screen.

```dsl
GET_SHARES()
QUESTION()
SELECT_POSITIONS(ticker=msft)
```

Peter, run the technicals.

```dsl
FETCH_TA()
```

The floor is open. Peter, Jared, and Sam will debate until Sam calls a vote.

```dsl
GROUPCHAT(peter_sullivan, jared_cohen, sam_rogers)
```

The room goes quiet. John Tuld walks in only if there is a tie.

```dsl
VOTE()
```

> END OF SCENARIO
