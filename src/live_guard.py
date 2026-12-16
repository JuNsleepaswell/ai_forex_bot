"""Startup guard shared by every script in src/ that places orders.

1. The script refuses to start unless it was launched with the explicit flag FLAG (checked BEFORE any MT5 connection).
2. After connecting it prints the account type (DEMO / CONTEST / REAL) and the server FIRST (never the login number).
3. On any non-demo account it refuses to run unless the script has passed the STACKING AUDIT: it defines MAX_POSITIONS_PER_SYMBOL and its order path
   calls position_slot_free() (so it cannot open a second position on a symbol that already holds MAX_POSITIONS_PER_SYMBOL of its own).
   The audit is a static check of the script's own source (stacking_audit); the older live traders predate the position-limit rules and fail it.
There is no bypass flag and no environment variable."""
import ast
import os
import sys

FLAG = "--i-understand-this-trades"
MAX_POSITIONS_PER_SYMBOL = 1            # repo-wide limit on one script's own open positions per symbol (per magic number)
ACCOUNT_KINDS = {0: "DEMO", 1: "CONTEST", 2: "REAL"}      # MT5 ACCOUNT_TRADE_MODE_*


def consume_flag(argv=None) -> bool:
    """True if FLAG is present; removes it from argv (default sys.argv) so argparse-based scripts do not see an unknown option."""
    argv = sys.argv if argv is None else argv
    found = FLAG in argv
    while FLAG in argv:
        argv.remove(FLAG)
    return found


def refuse(script: str, why: str):
    msg = f"REFUSING TO START {os.path.basename(script)}: {why}"
    print(msg, file=sys.stderr, flush=True)
    raise SystemExit(msg)


def require_flag(script: str, argv=None) -> None:
    """Call as early as possible (before heavy imports / any MT5 connection)."""
    if not consume_flag(argv):
        refuse(script, f"this script places orders; start it with the explicit flag {FLAG} to confirm you understand that")


def account_kind(mt5) -> tuple:
    """(kind, server) of the connected account.  Never reads or returns the login number."""
    info = mt5.account_info()
    if info is None:
        return "UNKNOWN", "unknown"
    return ACCOUNT_KINDS.get(getattr(info, "trade_mode", None), "UNKNOWN"), str(getattr(info, "server", "unknown"))


def stacking_audit(script_path: str) -> tuple:
    """Static audit of a script's own source: (passed, reasons).  Passes only if it defines MAX_POSITIONS_PER_SYMBOL (an int >= 1 or a reference to
    live_guard.MAX_POSITIONS_PER_SYMBOL) and calls position_slot_free(...) somewhere in its code."""
    try:
        tree = ast.parse(open(script_path, encoding="utf-8", errors="replace").read())
    except (OSError, SyntaxError) as e:
        return False, [f"source unreadable: {e}"]
    defines, calls = False, False
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "MAX_POSITIONS_PER_SYMBOL" for t in node.targets):
            v = node.value
            if (isinstance(v, ast.Constant) and isinstance(v.value, int) and v.value >= 1) or isinstance(v, ast.Attribute):
                defines = True
        if isinstance(node, ast.Call):
            f = node.func
            if (isinstance(f, ast.Attribute) and f.attr == "position_slot_free") or (isinstance(f, ast.Name) and f.id == "position_slot_free"):
                calls = True
    reasons = []
    if not defines:
        reasons.append("MAX_POSITIONS_PER_SYMBOL is not defined")
    if not calls:
        reasons.append("the order path never calls position_slot_free()")
    return not reasons, reasons


def startup_guard(mt5, script: str, out=print) -> str:
    """Call right after connecting.  Prints the account type and server first, then refuses non-demo accounts unless the script passed the stacking audit.
    Returns the account kind."""
    kind, server = account_kind(mt5)
    out(f"[GUARD] {os.path.basename(script)}: account type {kind}, server {server}")
    if kind != "DEMO":
        ok, reasons = stacking_audit(script)
        if not ok:
            refuse(script, f"the account is {kind} (not demo) and this script has not passed the stacking audit ({'; '.join(reasons)}); "
                           "it predates the position-limit rules")
        out("[GUARD] stacking audit passed: MAX_POSITIONS_PER_SYMBOL is enforced by this script")
    return kind


def position_slot_free(mt5, symbol: str, magic: int, limit: int = MAX_POSITIONS_PER_SYMBOL) -> bool:
    """True when the script holds fewer than `limit` open positions AND pending orders on `symbol` under its own magic number."""
    n = len([p for p in (mt5.positions_get(symbol=symbol) or []) if getattr(p, "magic", None) == magic])
    n += len([o for o in (mt5.orders_get(symbol=symbol) or []) if getattr(o, "magic", None) == magic])
    return n < limit
