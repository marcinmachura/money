import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import re
import pandas as pd
import json
from src.data_pipeline.etl import PortfolioETL
from src.data_pipeline.enrichment import fetch_current_prices
from src.data_pipeline.models import PortfolioPosition, BrokerTransaction
from src.agents.margin_call_larp import query_ollama
from src.tools.technical_analysis import get_ta_summary
from src.tools.portfolio_queries import TOOLS_SCHEMA

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_CACHE = os.path.join(BASE_DIR, 'private', 'data', 'portfolio_cache.parquet')
DATA_CACHE_TX = os.path.join(BASE_DIR, 'private', 'data', 'transactions_cache.parquet')
os.makedirs(os.path.dirname(DATA_CACHE), exist_ok=True)

context = {
    "positions": [],
    "transactions": [],
    "question": "",
    "history": [],
    "scenario_dir": None,
}


def _resolve_scenario_path(scenario_name: str | None) -> str:
    if scenario_name:
        scenario_dir = os.path.join(BASE_DIR, 'docs', 'config', 'scenarios', scenario_name)
        return os.path.join(scenario_dir, 'scenario.md')

    return os.path.join(BASE_DIR, 'docs', 'config', 'scenario.md')


def _resolve_question_path(scenario_name: str | None, question_name: str | None) -> str:
    if question_name:
        return os.path.join(BASE_DIR, 'docs', 'config', 'questions', f'{question_name}.txt')

    if scenario_name:
        scenario_default_question_path = os.path.join(
            BASE_DIR,
            'docs',
            'config',
            'scenarios',
            scenario_name,
            'default_question.txt',
        )
        if os.path.exists(scenario_default_question_path):
            return scenario_default_question_path

        scenario_question_path = os.path.join(
            BASE_DIR,
            'docs',
            'config',
            'scenarios',
            scenario_name,
            'problem_definition.txt',
        )
        if os.path.exists(scenario_question_path):
            return scenario_question_path

    return os.path.join(BASE_DIR, 'docs', 'config', 'problem_definition.txt')

def execute_get_shares():
    if os.path.exists(DATA_CACHE) and os.path.exists(DATA_CACHE_TX):
        print(f"\n[SYSTEM] Loading cached market data from: {DATA_CACHE}...")
        def _clean(row: dict) -> dict:
            return {k: (None if isinstance(v, float) and pd.isna(v) else v) for k, v in row.items()}

        df = pd.read_parquet(DATA_CACHE)
        context["positions"] = [PortfolioPosition(**_clean(row)) for row in df.to_dict('records')]
        
        print(f"[SYSTEM] Loading cached transaction data from: {DATA_CACHE_TX}...")
        df_tx = pd.read_parquet(DATA_CACHE_TX)
        context["transactions"] = [BrokerTransaction(**_clean(row)) for row in df_tx.to_dict('records')]
    else:
        print("\n[SYSTEM] No Parquet cache found. Running full ETL and Yahoo Finance enrichment...")
        data_dir_name = context.get('data_dir', 'portfolio')
        data_dir = os.path.join(BASE_DIR, data_dir_name)
        etl_result = PortfolioETL(data_dir).load()
        positions = fetch_current_prices(etl_result.positions)
        
        # Save cache
        df = pd.DataFrame([p.model_dump() for p in positions])
        df.to_parquet(DATA_CACHE)
        context["positions"] = positions
        
        df_tx = pd.DataFrame([t.model_dump() for t in etl_result.transactions])
        df_tx.to_parquet(DATA_CACHE_TX)
        context["transactions"] = etl_result.transactions
        
    print(f"[SYSTEM] Loaded {len(context['positions'])} positions and {len(context['transactions'])} transactions into scenario context.\n")

def execute_question():
    q_path = context.get('question_path')
    if os.path.exists(q_path):
        with open(q_path, 'r', encoding='utf-8') as f:
            context["question"] = f.read().strip()
    else:
        context["question"] = "What should we do with our top assets?"
        
    print(f"THE BOARD'S DIRECTIVE:\n\"{context['question']}\"\n")


def execute_select_positions(args_str: str):
    """
    Selects which positions to focus on for the scenario.
    
    Syntax options in scenario.txt:
      ~SELECT_POSITIONS(top=5)~       — top 5 by current GBP value (biggest risk)
      ~SELECT_POSITIONS(bottom=10)~   — bottom 10 by current GBP value (long tail)
      ~SELECT_POSITIONS(all)~         — entire portfolio
      ~SELECT_POSITIONS(no_price)~    — positions where price could not be fetched
    """
    args = args_str.strip().lower()
    all_positions = context["positions"]
    priced = [p for p in all_positions if p.current_value is not None]
    unpriced = [p for p in all_positions if p.current_value is None]

    if args == "all":
        selected = all_positions
        label = f"all {len(selected)} positions"
    elif args == "no_price":
        selected = unpriced
        label = f"{len(selected)} positions with no market price"
    elif args.startswith("top="):
        n = int(args.split("=")[1])
        selected = sorted(priced, key=lambda p: p.current_value, reverse=True)[:n]
        label = f"top {n} positions by current GBP value"
    elif args.startswith("bottom="):
        n = int(args.split("=")[1])
        selected = sorted(priced, key=lambda p: p.current_value)[:n]
        label = f"bottom {n} positions by current GBP value (long tail)"
    elif args.startswith("ticker="):
        ticker = args.split("=")[1].strip()
        selected = [p for p in all_positions if p.ticker.lower() == ticker]
        label = f"positions matching ticker {ticker.upper()}"
    else:
        # Default: top 3
        selected = sorted(priced, key=lambda p: p.current_value, reverse=True)[:3]
        label = "top 3 positions (default)"

    context["selected_positions"] = selected
    print(f"[SYSTEM] Selected {label} for agent analysis:")
    for p in selected:
        val = f"{p.current_value:.2f} GBP" if p.current_value else "no price"
        print(f"  - {p.ticker:10s} | Value: {val}")
    print()


def execute_fetch_ta():
    """
    Fetches technical analysis (RSI, MACD, Bollinger Bands, trend) for all
    positions currently in context["selected_positions"].
    Results stored in context["ta_data"] and injected into Peter Sullivan's view.
    """
    positions = context.get("selected_positions") or context["positions"]
    print(f"[SYSTEM] Fetching TA data for {len(positions)} positions (this may take a moment)...", flush=True)
    ta_results = {}
    for p in positions:
        print(f"  TA: {p.ticker}...", end=" ", flush=True)
        result = get_ta_summary(p.ticker, p.currency, p.broker)
        ta_results[p.ticker] = result
        if "error" in result:
            print(f"SKIP ({result['error']})")
        else:
            print(f"RSI={result.get('rsi_14')}  {result.get('trend')}")
    context["ta_data"] = ta_results
    print(f"[SYSTEM] TA data ready for {len(ta_results)} tickers.\n")


VOTE_SIGNAL_PREFIX = "[CALL_VOTE:"
VOTE_SIGNAL_SIMPLE = "[CALL_VOTE]"
_MOTION_RE = re.compile(r"\[CALL_VOTE:\s*(.+?)\]", re.IGNORECASE)

def _load_persona(role: str) -> str | None:
    role_file = os.path.join(BASE_DIR, 'personas', f"{role.lower()}.txt")
    if not os.path.exists(role_file):
        print(f"[SYSTEM ERROR] Missing persona file: {role_file}")
        return None
    with open(role_file, 'r', encoding='utf-8') as f:
        return f.read().strip()

def _build_transcript_message(transcript: list[dict], portfolio_json: str, question: str, current_role: str) -> str:
    """
    Builds the user message for each agent call.
    - Injects portfolio data and attributed transcript (fixes identity-confusion bug)
    - For Peter Sullivan: also injects TA data if available
    """
    lines = [
        f"SITUATION: {question}",
        "",
        "PORTFOLIO DATA (Top positions, all values in GBP):",
        portfolio_json,
        "",
    ]

    # Inject TA data only for Peter (he's the quant who knows how to read it)
    ta_data = context.get("ta_data")
    if ta_data and current_role == "peter_sullivan":
        lines.append("TECHNICAL ANALYSIS DATA (RSI, MACD, trend, Bollinger Bands):")
        lines.append(json.dumps(ta_data, indent=2))
        lines.append("")

    if transcript:
        lines.append("=== GROUP DISCUSSION SO FAR ===")
        for entry in transcript:
            lines.append(f"{entry['speaker'].upper()}: {entry['text']}")
        lines.append("=== END TRANSCRIPT ===")
        lines.append("")
        lines.append(f"Now it is YOUR turn as {current_role.replace('_', ' ').title()}. Respond to the discussion above.")
    else:
        lines.append(f"You are first to speak as {current_role.replace('_', ' ').title()}. Analyze the portfolio and address the situation.")
    return "\n".join(lines)

def execute_groupchat(args_str: str, moderator: str = "sam_rogers", max_rounds: int = 6):
    """
    GroupChat orchestration pattern:
    - Agents take turns in round-robin order
    - Each agent sees a full attributed transcript of the conversation so far
    - The moderator (Sam Rogers) ends the debate by outputting [CALL_VOTE: <motion>]
    - max_rounds is a safety cap to prevent infinite loops
    - Uses context["selected_positions"] set by ~SELECT_POSITIONS()~ command
    """
    roles = [r.strip() for r in args_str.split(',')]
    context["groupchat_roles"] = roles

    # Use explicitly selected positions; fall back to top 3 if SELECT_POSITIONS was not called
    positions_for_agents = context.get("selected_positions") or sorted(
        [p for p in context["positions"] if p.current_value],
        key=lambda p: p.current_value,
        reverse=True
    )[:3]

    portfolio_json = json.dumps([p.model_dump() for p in positions_for_agents], indent=2)

    transcript: list[dict] = []  # [{"speaker": "peter_sullivan", "text": "..."}]

    print(f"\n[SYSTEM] Starting GroupChat with {len(roles)} agents. Moderator: {moderator}. Max rounds: {max_rounds}.\n")

    round_num = 0
    vote_called = False

    while round_num < max_rounds and not vote_called:
        for role in roles:
            system_prompt = _load_persona(role)
            if not system_prompt:
                continue

            role_title = role.replace('_', ' ').title()
            user_msg = _build_transcript_message(transcript, portfolio_json, context["question"], role)

            print(f"\n{'='*50}")
            print(f"  {role_title.upper()}  (Round {round_num + 1})")
            print(f"{'='*50}")

            # Each agent gets a CLEAN call — only system prompt + attributed transcript as user message
            # No raw history passing, which caused the identity-confusion bug
            reply, _ = query_ollama(
                system_prompt, 
                user_msg, 
                persona=role,
                tools=TOOLS_SCHEMA,
                tool_context=context
            )
            print("\n")

            transcript.append({"speaker": role, "text": reply.strip()})

            # Check if moderator called a vote (structured or simple form)
            if role == moderator and (VOTE_SIGNAL_PREFIX in reply or VOTE_SIGNAL_SIMPLE in reply):
                # Try to extract the motion
                motion_match = _MOTION_RE.search(reply)
                motion = motion_match.group(1).strip() if motion_match else "Proceed with the proposed course of action"
                context["motion"] = motion
                print(f"\n[SYSTEM] {role_title} has called a vote!")
                print(f"[SYSTEM] MOTION: \"{motion}\"\n")
                vote_called = True
                break

        round_num += 1

    if not vote_called:
        print(f"\n[SYSTEM] Max rounds ({max_rounds}) reached. Forcing vote.\n")

    # Store transcript for VOTE to use
    context["transcript"] = transcript
    context["portfolio_json_for_vote"] = portfolio_json

def _cast_vote(role: str, motion: str, transcript_text: str, portfolio_json: str) -> str | None:
    """Ask a single agent to vote YES or NO on the motion. Returns 'YES', 'NO', or None on error."""
    system_prompt = _load_persona(role)
    if not system_prompt:
        return None

    role_title = role.replace('_', ' ').title()
    user_msg = (
        f"The board has been asked to vote on the following motion:\n"
        f"MOTION: \"{motion}\"\n\n"
        f"PORTFOLIO DATA:\n{portfolio_json}\n\n"
        f"DISCUSSION SUMMARY:\n{transcript_text}\n\n"
        f"You are {role_title}. Vote YES or NO. "
        f"Start your response with YES or NO on the first line, then give one sentence of reasoning."
    )

    print(f"\n  {role_title.upper()} votes...", flush=True)
    reply, _ = query_ollama(system_prompt, user_msg, persona=role)
    print("\n")

    first_word = reply.strip().split()[0].upper().rstrip('.,!') if reply.strip() else ""
    vote = "YES" if first_word == "YES" else ("NO" if first_word == "NO" else None)
    return vote


def execute_vote():
    transcript = context.get("transcript", [])
    portfolio_json = context.get("portfolio_json_for_vote", "{}")
    motion = context.get("motion", "Proceed with the proposed course of action")
    voters = context.get("groupchat_roles", ["peter_sullivan", "jared_cohen", "sam_rogers"])

    transcript_text = "\n".join(
        f"{e['speaker'].replace('_', ' ').upper()}: {e['text']}" for e in transcript
    )

    print("\n" + "="*50)
    print(f"  VOTE ON MOTION")
    print(f"  \"{motion}\"")
    print("="*50)

    votes: dict[str, str] = {}
    for role in voters:
        v = _cast_vote(role, motion, transcript_text, portfolio_json)
        if v:
            votes[role] = v
            print(f"  [{v}] {role.replace('_', ' ').title()}")
        else:
            print(f"  [?] {role.replace('_', ' ').title()} — could not parse vote")

    yes_count = sum(1 for v in votes.values() if v == "YES")
    no_count = sum(1 for v in votes.values() if v == "NO")

    print(f"\n[VOTE RESULT] YES: {yes_count}  NO: {no_count}")

    if no_count == 0:
        # Unanimous — clean pass, no need to involve Tuld
        print(f"\n✅ MOTION PASSED UNANIMOUSLY — {motion}")
        context["transcript"].append({"speaker": "VOTE", "text": f"UNANIMOUS: {motion}"})
    elif yes_count == 0:
        # Unanimous rejection
        print(f"\n❌ MOTION REJECTED UNANIMOUSLY — {motion}")
        context["transcript"].append({"speaker": "VOTE", "text": f"REJECTED UNANIMOUSLY: {motion}"})
    else:
        # Votum separatum — someone dissented; John Tuld hears the dissent and decides
        if yes_count > no_count:
            print(f"\n⚠️  MOTION PASSED ({yes_count}-{no_count}) but with dissent — calling John Tuld (votum separatum)...")
        elif no_count > yes_count:
            print(f"\n⚠️  MOTION REJECTED ({no_count}-{yes_count}) but with dissent — calling John Tuld (votum separatum)...")
        else:
            print(f"\n⚖️  TIE ({yes_count}-{no_count}) — calling John Tuld...")
        _call_john_tuld_tiebreak(motion, transcript_text, portfolio_json)


def _call_john_tuld_tiebreak(motion: str, transcript_text: str, portfolio_json: str):
    system_prompt = _load_persona("john_tuld")
    if not system_prompt:
        return

    user_msg = (
        f"The board is split on the motion: \"{motion}\"\n\n"
        f"DISCUSSION:\n{transcript_text}\n\n"
        f"PORTFOLIO:\n{portfolio_json}\n\n"
        f"You are John Tuld. It's a tie. You have the casting vote. "
        f"Say YES or NO to the motion first, then give the definitive reasoning. No hedging."
    )

    print("\n" + "="*50)
    print("  JOHN TULD — CASTING VOTE (TIE BREAK)")
    print("="*50)
    reply, _ = query_ollama(system_prompt, user_msg, persona="john_tuld")
    print("\n")
    context["transcript"].append({"speaker": "john_tuld", "text": reply.strip()})

def run_scenario(scenario_file):
    with open(scenario_file, 'r', encoding='utf-8') as f:
        lines = f.readlines()
        
    in_code_block = False
    
    for line in lines:
        line_clean = line.strip()
        
        if line_clean.startswith("```"):
            in_code_block = not in_code_block
            continue
            
        if not line_clean:
            print()
            continue
            
        if in_code_block:
            cmd = line_clean
            if cmd == "GET_SHARES()":
                execute_get_shares()
            elif cmd == "QUESTION()":
                execute_question()
            elif cmd.startswith("SELECT_POSITIONS(") and cmd.endswith(")"):
                args = cmd[17:-1]
                execute_select_positions(args)
            elif cmd == "FETCH_TA()":
                execute_fetch_ta()
            elif cmd.startswith("GROUPCHAT(") and cmd.endswith(")"):
                args = cmd[10:-1]
                execute_groupchat(args)
            elif cmd.startswith("BRAINSTORM(") and cmd.endswith(")"):
                # Legacy single-pass brainstorm — kept for backwards compat
                args = cmd[11:-1]
                execute_groupchat(args, max_rounds=1)
            elif cmd == "VOTE()":
                execute_vote()
            else:
                print(f"[UNKNOWN COMMAND] {cmd}")
        else:
            # Narrative line
            print(line_clean)
            
    print("\n[SYSTEM] Scenario execution completed.")

def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', type=str, default='portfolio', help='Directory containing the data (default: portfolio)')
    parser.add_argument(
        '--scenario',
        type=str,
        default=None,
        help='Scenario name from docs/config/scenarios/<name>/ (default: use legacy docs/config files)',
    )
    parser.add_argument(
        '--question',
        type=str,
        default=None,
        help='Question name from docs/config/questions/<name>.txt (default: scenario-local or legacy question file)',
    )
    args = parser.parse_args()
    context['data_dir'] = args.data
    context['scenario_name'] = args.scenario
    context['question_name'] = args.question

    print("\n[SYSTEM]: Initializing Scenario DSL Engine...", flush=True)
    sys.stdout.flush()
    scenario_path = _resolve_scenario_path(args.scenario)
    question_path = _resolve_question_path(args.scenario, args.question)
    context['scenario_path'] = scenario_path
    context['question_path'] = question_path
    
    if not os.path.exists(scenario_path):
        print(f"Brak pliku scenariusza: {scenario_path}. Utwórz i ponów.")
        return

    if not os.path.exists(question_path):
        print(f"Brak pliku pytania: {question_path}. Utwórz i ponów.")
        return
        
    run_scenario(scenario_path)

if __name__ == "__main__":
    main()
