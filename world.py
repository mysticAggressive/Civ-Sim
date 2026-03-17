import random
import math
import arcade
from unit import Unit, UnitManager
from town import Town, TownManager


class PerlinNoise:

    def __init__(self, seed=None):
        if seed is not None:
            random.seed(seed)
        self.permutation = list(range(256))
        random.shuffle(self.permutation)
        self.p = self.permutation * 2

    def fade(self, t):
        return t * t * t * (t * (t * 6 - 15) + 10)

    def lerp(self, t, a, b):
        return a + t * (b - a)

    def grad(self, hash_val, x, y):
        h = hash_val & 15
        u = x if h < 8 else y
        v = y if h < 4 else x if h == 12 or h == 14 else 0
        return (u if (h & 1) == 0 else -u) + (v if (h & 2) == 0 else -v)

    def noise(self, x, y):
        X = int(math.floor(x)) & 255
        Y = int(math.floor(y)) & 255

        x -= math.floor(x)
        y -= math.floor(y)

        u = self.fade(x)
        v = self.fade(y)

        a = self.p[X] + Y
        aa = self.p[a]
        ab = self.p[a + 1]
        b = self.p[X + 1] + Y
        ba = self.p[b]
        bb = self.p[b + 1]

        res = self.lerp(v,
                       self.lerp(u, self.grad(self.p[aa], x, y),
                                self.grad(self.p[ba], x - 1, y)),
                       self.lerp(u, self.grad(self.p[ab], x, y - 1),
                                self.grad(self.p[bb], x - 1, y - 1)))

        return (res + 1) / 2


class TerrainType:
    GRASSLAND = {'name': 'Grassland', 'color': (144, 238, 144), 'char': '.'}
    FOREST = {'name': 'Forest', 'color': (34, 139, 34), 'char': 'T'}
    FOOTHILLS = {'name': 'Foothills', 'color': (105, 105, 105), 'char': 'n'}
    MOUNTAINS = {'name': 'Mountains', 'color': (211, 211, 211), 'char': 'M'}


class WorldGenerator:
    FOREST_MAX_FOOD = 5.0  # food available per forest tile before depletion

    def __init__(self, width, height, seed=None):
        self.width = width
        self.height = height
        self.seed = seed if seed is not None else random.randint(0, 1000000)
        self.noise_gen = PerlinNoise(self.seed)
        self.terrain_map = []
        self.forest_food = {}  # tracks remaining food per forest tile: (x,y) -> food
        self.unit_manager = None  # Will be set by WorldDisplay
        self.town_manager = None  # Will be set by WorldDisplay

    def generate(self, octaves=4, persistence=0.5, scale=50.0):
        self.terrain_map = []
        self.forest_food = {}

        for y in range(self.height):
            row = []
            for x in range(self.width):
                elevation = self._get_elevation(x, y, octaves, persistence, scale)
                terrain = self._elevation_to_terrain(elevation)
                row.append(terrain)
                # Initialize forest food supply
                if terrain['name'] == 'Forest':
                    self.forest_food[(x, y)] = self.FOREST_MAX_FOOD
            self.terrain_map.append(row)

        return self.terrain_map

    def _get_elevation(self, x, y, octaves, persistence, scale):
        total = 0
        frequency = 1
        amplitude = 1
        max_value = 0

        for _ in range(octaves):
            sample_x = x / scale * frequency
            sample_y = y / scale * frequency

            noise_value = self.noise_gen.noise(sample_x, sample_y)
            total += noise_value * amplitude

            max_value += amplitude
            amplitude *= persistence
            frequency *= 2

        return total / max_value

    def _elevation_to_terrain(self, elevation):
        if elevation < 0.55:
            return TerrainType.GRASSLAND
        elif elevation < 0.60:
            return TerrainType.FOREST
        elif elevation < 0.65:
            return TerrainType.FOOTHILLS
        else:
            return TerrainType.MOUNTAINS

    def get_terrain_at(self, x, y):
        if 0 <= x < self.width and 0 <= y < self.height:
            return self.terrain_map[y][x]
        return None

    def gather_food(self, x, y, amount):
        if (x, y) not in self.forest_food:
            return 0.0

        available = self.forest_food[(x, y)]
        gathered = min(amount, available)
        self.forest_food[(x, y)] -= gathered

        # Convert to grassland when depleted
        if self.forest_food[(x, y)] <= 0:
            self.terrain_map[y][x] = TerrainType.GRASSLAND
            del self.forest_food[(x, y)]

        return gathered

    def print_map(self, use_colors=False):
        for row in self.terrain_map:
            line = ''
            for terrain in row:
                if use_colors:
                    line += terrain['char']
                else:
                    line += terrain['char']
            print(line)

    def get_statistics(self):
        stats = {
            'Grassland': 0,
            'Forest': 0,
            'Foothills': 0,
            'Mountains': 0
        }

        total = self.width * self.height

        for row in self.terrain_map:
            for terrain in row:
                stats[terrain['name']] += 1

        print("Terrain Distribution:")
        for terrain_name, count in stats.items():
            percentage = (count / total) * 100
            print(f"{terrain_name}: {count} tiles ({percentage:.1f}%)")

        return stats


class WorldDisplay(arcade.Window):

    def __init__(self, world_generator, tile_size=10, viewport_width=1200, viewport_height=800):
        self.world = world_generator
        self.tile_size = tile_size
        self.viewport_width = viewport_width
        self.viewport_height = viewport_height

        super().__init__(viewport_width, viewport_height, "CivWorld")
        arcade.set_background_color(arcade.color.BLACK)

        self.camera = None
        self.camera_x = 0
        self.camera_y = 0
        self.camera_speed = 20
        self.text_objects = None
        self.unit_text = None
        self.town_text = None
        self.unit_manager = UnitManager()
        self.town_manager = TownManager()

        # Link managers to world for cross-references
        self.world.unit_manager = self.unit_manager
        self.world.town_manager = self.town_manager

        # Statistics update timer
        self.stats_timer = 0
        self.stats_update_interval = 5.0  # Update stats every 5 seconds

        # Unit selection menu
        self.selected_unit = None
        self.menu_width = 250
        self.menu_height = 300
        self.menu_padding = 10
        self.menu_tab = "info"  # "info" or "inv"
        self.tab_height = 30
        self.tab_width = 60

    def setup(self):
        self.camera = arcade.camera.Camera2D()
        self.camera_x = 0
        self.camera_y = 0
        self.camera.position = (self.viewport_width / 2, self.viewport_height / 2)
        self.text_objects = {
            'Forest': arcade.Text(
                "T", 0, 0, arcade.color.BLACK,
                font_size=self.tile_size, anchor_x="center", anchor_y="center"
            ),
            'Foothills': arcade.Text(
                "^", 0, 0, arcade.color.BLACK,
                font_size=self.tile_size - 2, anchor_x="center", anchor_y="center"
            ),
            'Mountains': arcade.Text(
                "M", 0, 0, arcade.color.BLACK,
                font_size=self.tile_size + 2, anchor_x="center", anchor_y="center"
            ),
        }
        self.unit_text = arcade.Text(
            Unit.SYMBOL, 0, 0, arcade.color.WHITE,
            font_size=self.tile_size, anchor_x="center", anchor_y="center"
        )
        from unit import Town
        self.town_text = arcade.Text(
            Town.SYMBOL, 0, 0, arcade.color.YELLOW,
            font_size=self.tile_size + 4, anchor_x="center", anchor_y="center"
        )
        self.unit_manager.units.clear()
        self.unit_manager.spawn_units(100, self.world)

    def on_draw(self):
        self.clear()

        # Activate the camera
        with self.camera.activate():
            start_x = max(0, int(self.camera_x / self.tile_size) - 1)
            end_x = min(self.world.width, int((self.camera_x + self.viewport_width) / self.tile_size) + 2)
            start_y = max(0, int(self.camera_y / self.tile_size) - 1)
            end_y = min(self.world.height, int((self.camera_y + self.viewport_height) / self.tile_size) + 2)

            for y in range(start_y, end_y):
                for x in range(start_x, end_x):
                    terrain = self.world.get_terrain_at(x, y)
                    if terrain is None:
                        continue

                    color = terrain['color']
                    screen_x = x * self.tile_size
                    screen_y = y * self.tile_size

                    arcade.draw_lbwh_rectangle_filled(
                        screen_x,
                        screen_y,
                        self.tile_size,
                        self.tile_size,
                        color
                    )

                    char_x = screen_x + self.tile_size / 2
                    char_y = screen_y + self.tile_size / 2

                    text_obj = self.text_objects.get(terrain['name'])
                    if text_obj is not None:
                        text_obj.position = (char_x, char_y)
                        text_obj.draw()

            # Draw towns
            for town in self.town_manager.towns:
                if start_x <= town.x < end_x and start_y <= town.y < end_y:
                    screen_x = town.x * self.tile_size + self.tile_size / 2
                    screen_y = town.y * self.tile_size + self.tile_size / 2
                    self.town_text.position = (screen_x, screen_y)
                    self.town_text.draw()

            # Draw units
            for unit in self.unit_manager.units:
                if start_x <= unit.x < end_x and start_y <= unit.y < end_y:
                    screen_x = unit.x * self.tile_size + self.tile_size / 2
                    screen_y = unit.y * self.tile_size + self.tile_size / 2
                    self.unit_text.position = (screen_x, screen_y)
                    self.unit_text.draw()

        # Draw unit info menu (outside camera transform so it stays fixed on screen)
        if self.selected_unit is not None:
            self._draw_unit_menu()

    def _draw_unit_menu(self):
        """Draw the unit info menu in the top right corner."""
        unit = self.selected_unit
        if unit is None:
            return

        # Menu position (top right)
        menu_x = self.viewport_width - self.menu_width - self.menu_padding
        menu_y = self.viewport_height - self.menu_height - self.menu_padding

        # Draw background panel
        arcade.draw_lbwh_rectangle_filled(
            menu_x, menu_y, self.menu_width, self.menu_height,
            (40, 40, 40, 230)
        )
        arcade.draw_lbwh_rectangle_outline(
            menu_x, menu_y, self.menu_width, self.menu_height,
            arcade.color.WHITE, 2
        )

        # Draw tabs at the top of the menu
        tab_y = self.viewport_height - self.menu_padding - self.tab_height

        # Info tab
        info_tab_x = menu_x
        info_tab_color = (80, 80, 80) if self.menu_tab == "info" else (50, 50, 50)
        arcade.draw_lbwh_rectangle_filled(
            info_tab_x, tab_y, self.tab_width, self.tab_height, info_tab_color
        )
        arcade.draw_lbwh_rectangle_outline(
            info_tab_x, tab_y, self.tab_width, self.tab_height, arcade.color.WHITE, 1
        )
        arcade.draw_text(
            "Info", info_tab_x + self.tab_width / 2, tab_y + self.tab_height / 2,
            arcade.color.WHITE, 12, anchor_x="center", anchor_y="center"
        )

        # Inv tab
        inv_tab_x = menu_x + self.tab_width
        inv_tab_color = (80, 80, 80) if self.menu_tab == "inv" else (50, 50, 50)
        arcade.draw_lbwh_rectangle_filled(
            inv_tab_x, tab_y, self.tab_width, self.tab_height, inv_tab_color
        )
        arcade.draw_lbwh_rectangle_outline(
            inv_tab_x, tab_y, self.tab_width, self.tab_height, arcade.color.WHITE, 1
        )
        arcade.draw_text(
            "Inv", inv_tab_x + self.tab_width / 2, tab_y + self.tab_height / 2,
            arcade.color.WHITE, 12, anchor_x="center", anchor_y="center"
        )

        # Content area starts below tabs
        text_x = menu_x + 15
        text_y = tab_y - 20
        line_height = 22

        if self.menu_tab == "info":
            self._draw_info_tab(unit, text_x, text_y, line_height)
        else:
            self._draw_inv_tab(unit, text_x, text_y, line_height)

    def _draw_info_tab(self, unit, text_x, text_y, line_height):
        """Draw the Info tab content."""
        # Race (with Lord prefix if applicable)
        race_text = unit.unit_type.value
        if unit.is_lord:
            race_text = f"(Lord) {race_text}"
        arcade.draw_text(
            f"Race: {race_text}",
            text_x, text_y, arcade.color.WHITE, 14
        )
        text_y -= line_height

        # Health
        health_color = arcade.color.GREEN if unit.health > 50 else arcade.color.RED
        arcade.draw_text(
            f"Health: {unit.health:.1f}",
            text_x, text_y, health_color, 14
        )
        text_y -= line_height

        # Hunger
        hunger_color = arcade.color.GREEN if unit.hunger > 40 else arcade.color.ORANGE
        arcade.draw_text(
            f"Hunger: {unit.hunger:.1f}%",
            text_x, text_y, hunger_color, 14
        )
        text_y -= line_height + 10

        # Stats header
        arcade.draw_text(
            "Stats:",
            text_x, text_y, arcade.color.YELLOW, 14, bold=True
        )
        text_y -= line_height

        # Individual stats
        stats = [
            ("Strength", unit.strength),
            ("Agility", unit.agility),
            ("Mana", unit.mana),
            ("Sociability", unit.sociability),
            ("Independence", unit.independence),
            ("Ambition", unit.ambition),
            ("Neuroticism", unit.neuroticism),
            ("Morality", unit.morality),
        ]

        for stat_name, stat_value in stats:
            arcade.draw_text(
                f"  {stat_name}: {stat_value}",
                text_x, text_y, arcade.color.WHITE, 12
            )
            text_y -= line_height - 4

    def _draw_inv_tab(self, unit, text_x, text_y, line_height):
        """Draw the Inventory tab content."""
        # Inventory header
        arcade.draw_text(
            "Inventory:",
            text_x, text_y, arcade.color.YELLOW, 14, bold=True
        )
        text_y -= line_height + 5

        # Food
        arcade.draw_text(
            f"  Food: {unit.food:.1f}",
            text_x, text_y, arcade.color.WHITE, 14
        )
        text_y -= line_height

        # Wood
        arcade.draw_text(
            f"  Wood: {unit.wood:.1f}",
            text_x, text_y, arcade.color.WHITE, 14
        )
        text_y -= line_height

        # Stone
        arcade.draw_text(
            f"  Stone: {unit.stone:.1f}",
            text_x, text_y, arcade.color.WHITE, 14
        )

    def on_mouse_press(self, x, y, button, modifiers):
        """Handle mouse clicks for unit selection."""
        if button != arcade.MOUSE_BUTTON_LEFT:
            return

        # Check if clicking on the menu (to keep it open or switch tabs)
        if self.selected_unit is not None:
            menu_x = self.viewport_width - self.menu_width - self.menu_padding
            menu_y = self.viewport_height - self.menu_height - self.menu_padding
            tab_y = self.viewport_height - self.menu_padding - self.tab_height

            # Check if clicking on Info tab
            info_tab_x = menu_x
            if (info_tab_x <= x <= info_tab_x + self.tab_width and
                tab_y <= y <= tab_y + self.tab_height):
                self.menu_tab = "info"
                return

            # Check if clicking on Inv tab
            inv_tab_x = menu_x + self.tab_width
            if (inv_tab_x <= x <= inv_tab_x + self.tab_width and
                tab_y <= y <= tab_y + self.tab_height):
                self.menu_tab = "inv"
                return

            # Check if clicking elsewhere on menu (keep it open)
            if (menu_x <= x <= menu_x + self.menu_width and
                menu_y <= y <= menu_y + self.menu_height):
                return  # Clicked on menu, don't close it

        # Convert screen coordinates to world coordinates
        world_x = int((x + self.camera_x) / self.tile_size)
        world_y = int((y + self.camera_y) / self.tile_size)

        # Check if any unit is at this position
        clicked_unit = None
        for unit in self.unit_manager.units:
            if unit.x == world_x and unit.y == world_y and unit.is_alive():
                clicked_unit = unit
                break

        # Update selection
        if clicked_unit is not None:
            self.selected_unit = clicked_unit
        else:
            # Clicked outside - close menu
            self.selected_unit = None

    def on_update(self, delta_time):
        self.unit_manager.update(delta_time, self.world)
        self.town_manager.update(delta_time, self.world)

        # Update statistics periodically
        self.stats_timer += delta_time
        if self.stats_timer >= self.stats_update_interval:
            self.stats_timer = 0
            self._print_statistics()

    def _print_statistics(self):
        """Print statistics to console."""
        print("\n" + "=" * 60)
        print("LIVE STATISTICS")
        print("=" * 60)

        # Unit statistics
        alive = self.unit_manager.get_alive_units()
        type_counts = {'Human': 0, 'Elf': 0, 'Dwarf': 0}
        total_hunger = 0
        total_food = 0
        total_wood = 0
        total_stone = 0
        potential_lords = 0

        for unit in alive:
            type_counts[unit.unit_type.value] += 1
            total_hunger += unit.hunger
            total_food += unit.food
            total_wood += unit.wood
            total_stone += unit.stone
            if unit.is_potential_lord:
                potential_lords += 1

        print(f"\nUnit Statistics:")
        print(f"  Total alive: {len(alive)}/{len(self.unit_manager.units)}")
        for unit_type, count in type_counts.items():
            print(f"  {unit_type}: {count}")
        if alive:
            avg_hunger = total_hunger / len(alive)
            print(f"  Average hunger: {avg_hunger:.1f}%")
            print(f"  Total food held: {total_food:.1f}")
            print(f"  Total wood held: {total_wood:.1f}")
            print(f"  Total stone held: {total_stone:.1f}")
        print(f"  Potential Lords: {potential_lords}/{len(alive)}")

        # Town statistics
        print(f"\nTown Statistics:")
        print(f"  Total towns: {len(self.town_manager.towns)}")
        for town in self.town_manager.towns:
            print(f"  {town.name}: {len(town.citizens)} citizens at ({town.x}, {town.y})")

        print("=" * 60 + "\n")

    def on_key_press(self, key, _modifiers):
        if key == arcade.key.ESCAPE or key == arcade.key.Q:
            self.close()
        elif key == arcade.key.R:
            # Regenerate world with new seed
            self.world.seed = random.randint(0, 1000000)
            self.world.noise_gen = PerlinNoise(self.world.seed)
            self.world.generate()
            self.setup()
        elif key == arcade.key.W:
            self.move_camera(0, self.camera_speed)
        elif key == arcade.key.S:
            self.move_camera(0, -self.camera_speed)
        elif key == arcade.key.A:
            self.move_camera(-self.camera_speed, 0)
        elif key == arcade.key.D:
            self.move_camera(self.camera_speed, 0)

    def move_camera(self, dx, dy):
        new_x = self.camera_x + dx
        new_y = self.camera_y + dy

        max_x = self.world.width * self.tile_size - self.viewport_width
        max_y = self.world.height * self.tile_size - self.viewport_height

        self.camera_x = max(0, min(new_x, max_x))
        self.camera_y = max(0, min(new_y, max_y))

        self.camera.position = (
            self.camera_x + self.viewport_width / 2,
            self.camera_y + self.viewport_height / 2,
        )


if __name__ == "__main__":
    print("Generating world...")
    # Use random seed for varied results each run
    world = WorldGenerator(width=400, height=300)
    world.generate(octaves=4, persistence=0.5, scale=30.0)

    # Create managers and spawn units for statistics
    unit_manager = UnitManager()
    town_manager = TownManager()
    world.unit_manager = unit_manager
    world.town_manager = town_manager
    unit_manager.spawn_units(100, world)

    print("\n")
    world.get_statistics()

    print("\n")
    unit_manager.get_statistics()

    # Count potential lords
    potential_lords = [u for u in unit_manager.units if u.is_potential_lord]
    print(f"\nPotential Lords: {len(potential_lords)}/{len(unit_manager.units)}")

    print("\n")
    town_manager.get_statistics()

    print("\nOpening arcade window...")
    print("Controls:")
    print("  WASD - Move camera")
    print("  R - Regenerate world with new seed")
    print("  Q or ESC - Quit")

    window = WorldDisplay(world, tile_size=10, viewport_width=1200, viewport_height=800)
    window.setup()
    arcade.run()
