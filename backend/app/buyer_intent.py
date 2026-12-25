"""Bounded interpretation of buyer messages tied to an order prompt."""
import re

from address_quality import normalized
from verification import parse_reply


def interpret(text):
    value = normalized(text).replace(",", " ").strip(" !.۔")
    if value == "no cancel":
        return "UNCLEAR"
    reply = parse_reply(text)
    if reply != "UNCLEAR":
        return reply
    if re.search(r"\b(?:address|pata|location|landmark)\b.{0,32}\b(?:change|update|galat|wrong|badal|tabdeel)\b"
                 r"|\b(?:change|update|wrong|new)\b.{0,24}\b(?:address|pata|location)\b", value):
        return "address_change"
    if re.search(r"\b(?:what day|when will|delivery date|delivery time|eta|kab)\b", value):
        return "delivery_inquiry"
    if re.search(r"\b(?:delay|reschedule|hold off|later|tomorrow|kal|parson|baad mein|baad me)\b", value):
        return "delay"
    if re.search(r"\b(?:refund|discount|return|price|kitne|paisa|paise|payment)\b", value):
        return "staff_request"
    if "?" not in text:
        if re.fullmatch(
            r"(?:(?:ok|okay|yes|ji|haan|han|please|pls|plz)\s+)*"
            r"(?:(?:i\s+)?(?:confirm|approve)(?:\s+(?:my|by|this|the)\s+order|\s+it)?|"
            r"(?:send|dispatch)(?:\s+(?:my|by|this|the)\s+order|\s+it))"
            r"(?:\s+(?:please|pls|plz|thanks|thank\s+you|shukriya))?",
            value,
        ):
            return "CONFIRM"
        if re.fullmatch(
            r"(?:(?:ok|okay|no|ji|nahi|nahin|please|pls|plz)\s+)*"
            r"(?:cancel|cancle|cancell)(?:\s+(?:my|by|me|this|the)\s+order|\s+it)?"
            r"(?:\s+(?:please|pls|plz|thanks|thank\s+you|shukriya))?|"
            r"(?:please\s+)?(?:don'?t|do\s+not)\s+send\s+(?:my|the|this)\s+order(?:\s+please)?",
            value,
        ):
            return "DENY"
    if re.fullmatch(r"(?:please )?(?:i want to keep (?:it|my order|this order)|"
                    r"ji (?:mera )?order confirm kar (?:dein|den|do)|"
                    r"(?:haan |han )?(?:mera )?order (?:bhej|send kar) (?:dein|den|do))(?: please)?", value):
        return "CONFIRM"
    if re.fullmatch(r"(?:please )?(?:i (?:want to cancel|do not want) (?:it|my order|this order)|"
                    r"(?:mera |yeh )?order cancel kar (?:dein|den|do)|"
                    r"mujhe (?:yeh )?order nahi chahiye)(?: please)?", value):
        return "DENY"
    return "UNCLEAR"
