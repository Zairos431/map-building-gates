"""The fixed prompts used for teacher data, training and evaluation.

Two formats:
- "center": rooms give center [x, z] and size [width, depth] (LoRA v1).
- "bounds": rooms give their edges, "x": [x_min, x_max] and "z": [z_min, z_max].
  Neighbors then share an edge number, which a small model can copy instead of
  computing center +/- half size.
- "links": bounds rooms with no sides; a links list says which rooms connect and
  the converter works out the wall from the geometry (LoRA v4).
"""

_COMMON_RULES = """- ids are unique snake_case across rooms, grunts and health packs; at least 2 rooms; width and depth >= 4.
- Room interiors must not overlap; neighbors touch on a shared edge.
- Each side is "wall", "door" or "open". Every door or open side must meet a door or open side of a neighbor on the exact same edge line.
- A door on a z side is 3.0 wide centered on the room's center x; on an x side it is 2.2 wide centered on the room's center z. Facing doors must overlap by at least 0.5.
- The start must reach the goal through doors. A room in the middle of the path needs at least 2 connected exits.
- start_pos is inside the start room, at least 0.75 from every wall.
- At least one grunt; every grunt at least 0.75 from its room's walls; at least one grunt in the goal room or on the path.
- Health packs are optional, at least 0.5 from walls.
- Every room color is a key in palette; palette values are [r, g, b] from 0 to 1."""

SYSTEM = (
    """You design small first-person-shooter map slices as JSON.
Return only one JSON object with keys: title, start, goal, start_pos, rooms, palette, grunts, health.

Coordinates are meters on a flat floor, written [x, z]. x = 0 is the center line. The map grows toward -z: the goal room's center z must be lower than the start room's.
Each room: {"id", "purpose", "center": [x, z], "size": [width_x, depth_z], "color", "look", "sides": {"plus_z", "minus_z", "plus_x", "minus_x"}}.
A room spans x from center_x - width/2 to center_x + width/2, and z from center_z - depth/2 to center_z + depth/2.
Rules:
"""
    + _COMMON_RULES
)

SYSTEM_BOUNDS = (
    """You design small first-person-shooter map slices as JSON.
Return only one JSON object with keys: title, start, goal, start_pos, rooms, palette, grunts, health.

Coordinates are meters on a flat floor, written [x, z]. x = 0 is the center line. The map grows toward -z: the goal room's center z must be lower than the start room's.
Each room: {"id", "purpose", "x": [x_min, x_max], "z": [z_min, z_max], "color", "look", "sides": {"plus_z", "minus_z", "plus_x", "minus_x"}}.
plus_z is the edge at z_max, minus_z at z_min, plus_x at x_max, minus_x at x_min. Two rooms are neighbors when one room's z_min equals the other's z_max (or x_min equals x_max), and the door goes on those two facing sides.
Rules:
"""
    + _COMMON_RULES
)

_LINK_RULES = (
    _COMMON_RULES.replace(
        """- Each side is "wall", "door" or "open". Every door or open side must meet a door or open side of a neighbor on the exact same edge line.
- A door on a z side is 3.0 wide centered on the room's center x; on an x side it is 2.2 wide centered on the room's center z. Facing doors must overlap by at least 0.5.""",
        """- Two linked rooms must touch: one room's x_max equals the other's x_min (east-west neighbors) or one room's z_min equals the other's z_max (north-south neighbors).
- A door between north-south neighbors is 3.0 wide centered on each room's center x, so their center x values must be within 2.5 of each other.
- A door between east-west neighbors is 2.2 wide centered on each room's center z, so their center z values must be within 1.7 of each other.""",
    )
)

SYSTEM_LINKS = (
    """You design small first-person-shooter map slices as JSON.
Return only one JSON object with keys: title, start, goal, start_pos, rooms, links, palette, grunts, health.

Coordinates are meters on a flat floor, written [x, z]. x = 0 is the center line. The map grows toward -z: the goal room's center z must be lower than the start room's.
Each room: {"id", "purpose", "x": [x_min, x_max], "z": [z_min, z_max], "color", "look"}.
links lists which rooms connect: [["room_a", "room_b", "door"], ...]; the third item is "door" or "open" (no wall at all).
Rules:
"""
    + _LINK_RULES
)

PROMPTS = {"center": SYSTEM, "bounds": SYSTEM_BOUNDS, "links": SYSTEM_LINKS}


def user_message(brief: str) -> str:
    return f"Design brief: {brief}"


def chat(brief: str, answer: str | None = None, fmt: str = "center") -> list[dict]:
    messages = [
        {"role": "system", "content": PROMPTS[fmt]},
        {"role": "user", "content": user_message(brief)},
    ]
    if answer is not None:
        messages.append({"role": "assistant", "content": answer})
    return messages
