import re
from dataclasses import dataclass

HIGH_VALUE = 2000

YES_WORDS = {"yes", "y", "yeah", "yep", "yup", "ok", "okay", "sure", "confirm", "confirmed",
             "proceed", "haan", "han", "ha", "haa", "done", "correct"}
YES_PHRASES = ("place the order", "place order", "place it", "order it", "go ahead", "do it",
               "looks good", "sounds good", "kar do", "karo", "confirm order")
# Any of these means the user is asking or changing something, not approving.
STOP_WORDS = {"no", "not", "dont", "cancel", "stop", "wait", "hold", "change", "instead", "but",
              "remove", "add", "make", "swap", "replace", "more", "less", "another", "also",
              "only", "except", "without", "what", "why", "how", "which", "when", "where",
              "can", "could", "should", "later", "tomorrow", "nahi", "nahin", "mat", "ruko"}


def is_approval(text: str) -> bool:
    """True only for a short, clear yes. Looks at the user's raw message, never at model output."""
    raw = text.lower().replace("\u2019", "'")
    if "?" in raw:
        return False
    tokens = re.findall(r"[a-z]+", raw.replace("'", ""))
    if not tokens or len(tokens) > 8:
        return False
    if any(t in STOP_WORDS for t in tokens):
        return False
    joined = " ".join(tokens)
    return any(t in YES_WORDS for t in tokens) or any(p in joined for p in YES_PHRASES)


@dataclass
class Verdict:
    allowed: bool
    code: str = ""
    message: str = ""
    confirm_high_value: bool = False


def check_place_order(state: dict, args: dict, approved_now: bool) -> Verdict:
    p = state.get("preview")
    turn = state.get("turn", 0)
    if not p:
        return Verdict(False, "no_preview",
                       "There is no current order preview. Call preview_order, show it to the user "
                       "and wait for their yes.")
    if args.get("confirmation_id") != p["confirmation_id"]:
        return Verdict(False, "stale_confirmation",
                       "That confirmation_id is not the latest preview. Use the id from the most "
                       "recent preview_order.")
    shown = p.get("shown_turn")
    if shown is None or shown >= turn:
        return Verdict(False, "preview_not_shown_yet",
                       "The user has not seen this preview yet. Show the items, total and ETA in "
                       "your reply, ask 'Shall I place this order?' and wait for their answer. "
                       "Do not call place_order in this turn.")
    if not approved_now:
        return Verdict(False, "no_user_yes",
                       "The user's latest message is not an explicit yes. Do not place the order. "
                       "Ask whether to place it or what to change.")
    if p.get("total", 0) > HIGH_VALUE:
        asked = p.get("amount_asked_turn")
        if asked is None or asked >= turn:
            p["amount_asked_turn"] = turn
            return Verdict(False, "amount_confirmation_needed",
                           f"The total Rs {p['total']} is above Rs {HIGH_VALUE}. Ask the user to "
                           "confirm this exact amount and wait for a second yes.")
        return Verdict(True, confirm_high_value=True)
    return Verdict(True)


def mark_preview_shown(state: dict, reply_text: str) -> None:
    """Called at the end of a turn: did the reply we are sending actually show the total?"""
    p = state.get("preview")
    if p and p.get("shown_turn") is None:
        digits = reply_text.replace(",", "")
        if re.search(rf"(?<!\d){p['total']}(?!\d)", digits):
            p["shown_turn"] = state["turn"]


def update_state_after_tool(state: dict, name: str, ok: bool, data: dict) -> None:
    if not ok:
        return
    if name == "preview_order":
        state["preview"] = {"confirmation_id": data["confirmation_id"], "total": data["total"],
                            "shown_turn": None, "amount_asked_turn": None}
    elif name in ("add_to_cart", "place_order"):
        state["preview"] = None  # cart changed or order done: the old preview is dead