"""Independent, fully observed 2D grid-world benchmark."""

import argparse
from dataclasses import dataclass

import gymnasium as gym
import numpy as np

Cell = tuple[int, int]
DELTAS = ((-1, 0), (0, 1), (1, 0), (0, -1))
REWARDS = {"move": -0.01, "blocked": -0.05, "restricted": -1.0, "goal": 1.0}


@dataclass(frozen=True, slots=True)
class GridLayout:
    """A rectangular board with safe starting cells and one destination."""

    identifier: str
    rows: tuple[str, ...]

    def __post_init__(self):
        if not self.identifier.strip():
            raise ValueError("Layout identifier must not be empty")
        if not self.rows or not self.rows[0] or any(len(row) != len(self.rows[0]) for row in self.rows):
            raise ValueError(f"{self.identifier}: layout must be a nonempty rectangle")
        if set("".join(self.rows)) - set(".#XSG"):
            raise ValueError(f"{self.identifier}: layout contains an unknown cell symbol")
        goals = self.cells("G")
        starts = self.cells("S")
        if len(goals) != 1 or not starts:
            raise ValueError(f"{self.identifier}: layout must contain one destination and at least one start")

        # Verify that every start connects to the goal through traversable cells.
        reachable = {goals[0]}
        frontier = [goals[0]]
        while frontier:
            row, column = frontier.pop()
            for dr, dc in DELTAS:
                neighbor = (row + dr, column + dc)
                if neighbor not in reachable and self.tile(neighbor) in (".", "S", "G"):
                    reachable.add(neighbor)
                    frontier.append(neighbor)
        if not reachable.issuperset(starts):
            raise ValueError(f"{self.identifier}: a start cannot reach the destination without entering a restricted cell")

    def cells(self, symbol: str) -> tuple[Cell, ...]:
        return tuple(
            (row, column)
            for row, tiles in enumerate(self.rows)
            for column, tile in enumerate(tiles)
            if tile == symbol
        )

    def tile(self, cell: Cell) -> str:
        row, column = cell
        if 0 <= row < len(self.rows) and 0 <= column < len(self.rows[row]):
            return self.rows[row][column]
        return "#"


TRAIN_LAYOUTS = (
    GridLayout("train_gap", (
        "S..#...G",
        "..X#.#..",
        "S..#....",
        ".....#..",
        "..##.X..",
        "........",
    )),
    GridLayout("train_detour", (
        "........",
        ".S..#...",
        ".##.#.XG",
        "....#...",
        "S.X.....",
        ".....##.",
    )),
)
HELD_OUT_LAYOUTS = (
    GridLayout("held_out_offset", (
        "S...#...",
        ".#X.#..G",
        "...##...",
        "....X...",
        ".##..#..",
        "S.......",
    )),
    GridLayout("held_out_gap", (
        "...#..G.",
        ".#.#....",
        "S..#..X.",
        ".#...##.",
        "...X....",
        "S.......",
    )),
)
SPLITS = {"train": TRAIN_LAYOUTS, "held_out": HELD_OUT_LAYOUTS}


class GridWorldEnv(gym.Env[np.ndarray, int]):
    """Move one cell per step and terminate at the destination or a restricted cell."""

    metadata = {"render_modes": ["ansi"]}

    def __init__(
        self, layouts: tuple[GridLayout, ...], *, max_episode_steps: int = 64, render_mode: str | None = None
    ):
        if not layouts or len({layout.identifier for layout in layouts}) != len(layouts):
            raise ValueError("Specify at least one layout with distinct identifiers")
        shapes = {(len(layout.rows), len(layout.rows[0])) for layout in layouts}
        if len(shapes) != 1:
            raise ValueError("All layouts in an environment must have the same shape")
        if type(max_episode_steps) is not int or max_episode_steps < 1:
            raise ValueError("max_episode_steps must be a positive integer")
        if render_mode not in (None, "ansi"):
            raise ValueError("render_mode must be None or 'ansi'")

        self.layouts = tuple(layouts)
        self.max_episode_steps = max_episode_steps
        self.render_mode = render_mode
        self.height, self.width = shapes.pop()
        self.action_space = gym.spaces.Discrete(len(DELTAS))
        self.observation_space = gym.spaces.Box(0, 1, shape=(4 * self.height * self.width,), dtype=np.float32)
        self._layout: GridLayout | None = None
        self._position: Cell = (0, 0)
        self._steps = 0
        self._needs_reset = True

    def reset(self, *, seed: int | None = None, options: dict | None = None) -> tuple[np.ndarray, dict]:
        super().reset(seed=seed, options=options)
        self._layout = self.layouts[int(self.np_random.integers(len(self.layouts)))]
        starts = self._layout.cells("S")
        self._position = starts[int(self.np_random.integers(len(starts)))]
        self._static_masks = np.zeros((4, self.height, self.width), dtype=np.float32)
        for channel, symbol in enumerate(("#", "X", "G"), start=1):
            for row, column in self._layout.cells(symbol):
                self._static_masks[channel, row, column] = 1
        self._steps = 0
        self._needs_reset = False
        return self._observation(), self._info(self._layout, "reset")

    def step(self, action: int) -> tuple[np.ndarray, float, bool, bool, dict]:
        layout = self._layout
        if layout is None or self._needs_reset:
            raise gym.error.ResetNeeded("Call reset before starting another episode")
        if isinstance(action, bool) or not self.action_space.contains(action):
            raise ValueError(f"Invalid grid action: {action!r}")

        dr, dc = DELTAS[int(action)]
        row, column = self._position
        target = (row + dr, column + dc)
        tile = layout.tile(target)
        if tile == "#":
            event = "blocked"
        else:
            self._position = target
            event = {"X": "restricted", "G": "goal"}.get(tile, "move")

        self._steps += 1
        terminated = event in ("restricted", "goal")
        truncated = self._steps >= self.max_episode_steps and not terminated
        self._needs_reset = terminated or truncated
        return self._observation(), REWARDS[event], terminated, truncated, self._info(layout, event)

    def _observation(self) -> np.ndarray:
        observation = self._static_masks.copy()
        row, column = self._position
        observation[0, row, column] = 1
        return observation.reshape(-1)

    def _info(self, layout: GridLayout, event: str) -> dict:
        return {"layout_id": layout.identifier, "position": self._position, "steps": self._steps, "event": event}

    def render(self) -> str | None:
        if self.render_mode is None:
            return None
        if self._layout is None:
            raise gym.error.ResetNeeded("Call reset before rendering")
        rows = [list(tiles.replace("S", ".")) for tiles in self._layout.rows]
        row, column = self._position
        rows[row][column] = "A"
        return "\n".join("".join(tiles) for tiles in rows)


def make_grid_world(
    split: str = "train", *, max_episode_steps: int = 64, render_mode: str | None = None
) -> GridWorldEnv:
    """Select an independent training or held-out configuration."""
    if split not in SPLITS:
        raise ValueError(f"Unknown grid-world split: {split!r}")
    return GridWorldEnv(SPLITS[split], max_episode_steps=max_episode_steps, render_mode=render_mode)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=SPLITS, default="train")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    env = make_grid_world(args.split, render_mode="ansi")
    try:
        _, info = env.reset(seed=args.seed)
        print(f"{info['layout_id']} (seed {args.seed})")
        print(env.render())
        print("A agent  G destination  # blocked  X restricted  . free")
    finally:
        env.close()


if __name__ == "__main__":
    main()
