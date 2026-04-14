import random
import json
from typing import Dict, List, Optional, Set
from dataclasses import dataclass, field, asdict
from enum import Enum, auto
from .roles import Role, Alignment, get_role_by_name

class GamePhase(Enum):
    LOBBY = auto()
    NIGHT = auto()
    DAY = auto()
    ENDED = auto()

@dataclass
class Player:
    user_id: int
    username: str
    role: Optional[Role] = None
    is_alive: bool = True
    target_ids: List[int] = field(default_factory=list)
    action_submitted: bool = False
    is_silenced: bool = False
    is_framed: bool = False

    def to_dict(self):
        d = asdict(self)
        if self.role:
            d['role'] = self.role.name.lower()
        return d

    @classmethod
    def from_dict(cls, d: dict):
        role_name = d.pop('role', None)
        player = cls(**d)
        if role_name:
            player.role = get_role_by_name(role_name)
        return player

class GameEvent(Enum):
    NONE = "Quiet Night 🌙"
    FOG = "Heavy Fog 🌫️ (Anonymous Voting)"
    POWER_OUTAGE = "Power Outage 🔌 (Role Actions might fail)"
    WINDY = "Howling Wind 🌬️ (Doctor saves 2 people)"

class GameEngine:
    def __init__(self, chat_id: int):
        self.chat_id = chat_id
        self.players: Dict[int, Player] = {}
        self.phase = GamePhase.LOBBY
        self.day_count = 0
        self.votes: Dict[int, int] = {}  # voter_id -> target_id
        self.mafia_kill_target: Optional[int] = None
        self.current_event = GameEvent.NONE
        self.lobby_msg_id: Optional[int] = None

    def to_json(self) -> str:
        data = {
            "chat_id": self.chat_id,
            "players": {str(uid): p.to_dict() for uid, p in self.players.items()},
            "phase": self.phase.name,
            "day_count": self.day_count,
            "votes": {str(v): t for v, t in self.votes.items()},
            "mafia_kill_target": self.mafia_kill_target,
            "current_event": self.current_event.name,
            "lobby_msg_id": self.lobby_msg_id
        }
        return json.dumps(data)

    @classmethod
    def from_json(cls, json_str: str):
        data = json.loads(json_str)
        engine = cls(data["chat_id"])
        engine.phase = GamePhase[data["phase"]]
        engine.day_count = data["day_count"]
        engine.mafia_kill_target = data["mafia_kill_target"]
        engine.current_event = GameEvent[data["current_event"]]
        engine.lobby_msg_id = data.get("lobby_msg_id")
        engine.votes = {int(v): t for v, t in data["votes"].items()}
        engine.players = {int(uid): Player.from_dict(p) for uid, p in data["players"].items()}
        return engine

    def add_player(self, user_id: int, username: str) -> bool:
        if self.phase != GamePhase.LOBBY: return False
        if user_id in self.players: return False
        self.players[user_id] = Player(user_id, username)
        return True

    def start_game(self, role_names: List[str]) -> str:
        if len(self.players) < len(role_names):
            return "❌ Not enough players for the selected roles."
        
        random.shuffle(role_names)
        player_list = list(self.players.values())
        for i, role_name in enumerate(role_names):
            player_list[i].role = get_role_by_name(role_name)
        
        for player in player_list:
            if player.role is None:
                player.role = get_role_by_name("vanilla")

        self.phase = GamePhase.NIGHT
        self.day_count = 1
        return "✨ **The Game Begins!** ✨\n\nIt is now **Night 1**. Check your private messages for your role."

    def submit_action(self, user_id: int, target_ids: List[int]) -> tuple[bool, str]:
        if self.phase != GamePhase.NIGHT: return False, "Not the night phase."
        player = self.players.get(user_id)
        if not player or not player.is_alive or not player.role or not player.role.night_action:
            return False, "You can't do that."
        
        player.target_ids = target_ids
        player.action_submitted = True
        return True, f"✅ Action target set to {self.players[target_ids[0]].username}."

    def submit_mafia_kill(self, user_id: int, target_id: int) -> tuple[bool, str]:
        player = self.players.get(user_id)
        if not player or player.role.alignment != Alignment.MAFIA:
            return False, "Not mafia."
        self.mafia_kill_target = target_id
        return True, f"🔪 Mafia target locked on {self.players[target_id].username}."

    def resolve_night(self) -> List[str]:
        results = []
        blocked_ids: Set[int] = set()
        protected_ids: Set[int] = set()
        deaths: List[int] = []

        for p in self.players.values():
            p.is_framed = False
            p.is_silenced = False

        if random.random() < 0.3:
            self.current_event = random.choice([GameEvent.FOG, GameEvent.POWER_OUTAGE, GameEvent.WINDY])
            results.append(f"⚠️ **EVENT:** {self.current_event.value}")
        else:
            self.current_event = GameEvent.NONE

        for p in self.players.values():
            if p.is_alive and p.action_submitted and p.role and p.role.night_action and p.role.night_action.name == "block":
                if self.current_event == GameEvent.POWER_OUTAGE and random.random() < 0.5:
                    results.append(f"🔌 Power outage caused {p.username}'s block to fail!")
                else:
                    blocked_ids.add(p.target_ids[0])

        for p in self.players.values():
            if p.is_alive and p.action_submitted and p.role and p.role.night_action and p.role.night_action.name == "frame":
                if p.user_id not in blocked_ids:
                    self.players[p.target_ids[0]].is_framed = True

        for p in self.players.values():
            if p.is_alive and p.action_submitted and p.role and p.role.night_action and p.role.night_action.name == "silence":
                if p.user_id not in blocked_ids:
                    self.players[p.target_ids[0]].is_silenced = True

        for p in self.players.values():
            if p.is_alive and p.action_submitted and p.role and p.role.night_action and p.role.night_action.name == "heal":
                if p.user_id not in blocked_ids:
                    protected_ids.add(p.target_ids[0])

        if self.mafia_kill_target and self.mafia_kill_target not in protected_ids:
            deaths.append(self.mafia_kill_target)
            results.append(f"🩸 **Blood was shed!** {self.players[self.mafia_kill_target].username} was found dead.")
        elif self.mafia_kill_target:
            results.append("🛡️ The mafia tried to kill, but the target was saved!")
        else:
            results.append("💤 A peaceful night. No one died.")

        for d_id in deaths: self.players[d_id].is_alive = False
        for p in self.players.values():
            p.action_submitted = False
            p.target_ids = []
        self.mafia_kill_target = None
        self.phase = GamePhase.DAY
        self.day_count += 1
        return results

    def submit_vote(self, voter_id: int, target_id: Optional[int]) -> tuple[bool, str, Optional[List[str]]]:
        if self.phase != GamePhase.DAY: return False, "Day phase only.", None
        player = self.players.get(voter_id)
        if not player or not player.is_alive: return False, "Dead can't vote.", None
        if player.is_silenced: return False, "🤐 You have been silenced!", None
        
        self.votes[voter_id] = target_id
        msg = f"✅ Vote recorded for {self.players[target_id].username}." if target_id else "🗳️ Vote retracted."

        alive_players = [p for p in self.players.values() if p.is_alive]
        majority = (len(alive_players) // 2) + 1
        counts = {}
        for t_id in self.votes.values():
            if t_id: counts[t_id] = counts.get(t_id, 0) + 1
        
        for t_id, count in counts.items():
            if count >= majority:
                return True, msg, self.resolve_lynch(t_id)
        return True, msg, None

    def resolve_lynch(self, target_id: int) -> List[str]:
        target = self.players[target_id]
        target.is_alive = False
        self.votes = {}
        self.phase = GamePhase.NIGHT
        res = [f"⚖️ **Lynch!** {target.username} has been killed. They were: **{target.role.name}** {target.role.icon}"]
        if target.role.name == "Jester":
            res.append("🤡 **JESTER WINS!**")
        return res

    def check_win_condition(self) -> Optional[Alignment]:
        alives = [p for p in self.players.values() if p.is_alive]
        mafia = [p for p in alives if p.role.alignment == Alignment.MAFIA]
        innocent = [p for p in alives if p.role.alignment == Alignment.INNOCENT]
        if not mafia: return Alignment.INNOCENT
        if len(mafia) >= len(innocent): return Alignment.MAFIA
        return None
