from enum import Enum
from dataclasses import dataclass
from typing import List, Optional

class Alignment(Enum):
    INNOCENT = "Innocent 😇"
    MAFIA = "Mafia 🔫"
    NEUTRAL = "Neutral 🎭"

@dataclass
class RoleAction:
    name: str
    target_count: int
    priority: int
    can_self_target: bool = False

class Role:
    def __init__(self, name: str, icon: str, alignment: Alignment, info: str):
        self.name = name
        self.icon = icon
        self.alignment = alignment
        self.info = info
        self.night_action: Optional[RoleAction] = None
        self.day_action: Optional[RoleAction] = None

    def __str__(self):
        return f"{self.icon} {self.name}"

# --- Detailed Role Definitions ---

class VanillaInnocent(Role):
    def __init__(self):
        super().__init__(
            "Vanilla", "🚶",
            Alignment.INNOCENT,
            "You're a background character. Your only skill is voting, but don't worry, you'll probably vote the wrong guy anyway. 🤡"
        )

class Cop(Role):
    def __init__(self):
        super().__init__(
            "Cop", "🕵️‍♂️",
            Alignment.INNOCENT,
            "Imagine being a detective but having a 50% chance of failing. Use your night to find the Mafia before you get roasted. 🔦"
        )
        self.night_action = RoleAction("investigate", 1, 10)

class Doctor(Role):
    def __init__(self):
        super().__init__(
            "Doctor", "💉",
            Alignment.INNOCENT,
            "You give people bandages for bullet wounds. Save someone tonight so you can feel useful for once. 🚑"
        )
        self.night_action = RoleAction("heal", 1, 20, can_self_target=False)

class Roleblocker(Role):
    def __init__(self):
        super().__init__(
            "Roleblocker", "🚫",
            Alignment.INNOCENT,
            "Stop someone from doing their job. It's what you're best at anyway — being a distraction. 😤"
        )
        self.night_action = RoleAction("block", 1, 5, can_self_target=False)

class Jester(Role):
    def __init__(self):
        super().__init__(
            "Jester", "🎭",
            Alignment.NEUTRAL,
            "Your life is a joke. Your only goal is to make people regret voting you. Be annoying, be bold, be a clown. 🤡🔥"
        )

class Framer(Role):
    def __init__(self):
        super().__init__(
            "Framer", "🖼️",
            Alignment.MAFIA,
            "Lies are your best friend. Make a good guy look like a criminal because the Cop isn't that smart anyway. 😈"
        )
        self.night_action = RoleAction("frame", 1, 2)

class Silencer(Role):
    def __init__(self):
        super().__init__(
            "Silencer", "🤐",
            Alignment.MAFIA,
            "Tired of someone's constant yapping? Shut them up for a day so everyone can finally have some peace. 🤫"
        )
        self.night_action = RoleAction("silence", 1, 3)

class MafiaMember(Role):
    def __init__(self):
        super().__init__(
            "Mafioso", "🔪",
            Alignment.MAFIA,
            "You're the bad guy. Kill people quietly, and try not to get caught by a bunch of villagers who can't even agree on a lunch menu. 💀"
        )

def get_role_by_name(name: str) -> Optional[Role]:
    roles = {
        "vanilla": VanillaInnocent,
        "cop": Cop,
        "doctor": Doctor,
        "roleblocker": Roleblocker,
        "jester": Jester,
        "framer": Framer,
        "silencer": Silencer,
        "mafioso": MafiaMember
    }
    role_class = roles.get(name.lower())
    return role_class() if role_class else None
