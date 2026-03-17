import math
from enum import Enum


class LordOrder(Enum):
    """Orders that a Lord can give to citizens."""
    GATHER_WOOD = "gather_wood"
    GATHER_STONE = "gather_stone"
    GATHER_FOOD = "gather_food"
    SOCIALIZE = "socialize"


class TownChest:
    """Storage container for town resources."""

    def __init__(self):
        self.wood = 0.0
        self.stone = 0.0
        self.food = 0.0

    def deposit_wood(self, amount):
        """Deposit wood into the chest."""
        self.wood += amount
        return amount

    def deposit_stone(self, amount):
        """Deposit stone into the chest."""
        self.stone += amount
        return amount

    def deposit_food(self, amount):
        """Deposit food into the chest."""
        self.food += amount
        return amount

    def withdraw_wood(self, amount):
        """Withdraw wood from chest. Returns actual amount withdrawn."""
        withdrawn = min(amount, self.wood)
        self.wood -= withdrawn
        return withdrawn

    def withdraw_stone(self, amount):
        """Withdraw stone from chest. Returns actual amount withdrawn."""
        withdrawn = min(amount, self.stone)
        self.stone -= withdrawn
        return withdrawn

    def withdraw_food(self, amount):
        """Withdraw food from chest. Returns actual amount withdrawn."""
        withdrawn = min(amount, self.food)
        self.food -= withdrawn
        return withdrawn


class Town:
    """Represents a town founded by a lord and their followers."""
    SYMBOL = "♠"
    _next_faction_id = 1

    # Resource thresholds for lord orders
    WOOD_THRESHOLD = 1000
    STONE_THRESHOLD = 500
    FOOD_THRESHOLD = 5000

    # Town radius - citizens stay within this unless task requires leaving
    RADIUS = 50

    def __init__(self, x, y, founder):
        self.x = x
        self.y = y
        self.founder = founder
        self.lord = founder  # The lord of this town
        self.faction_id = Town._next_faction_id
        Town._next_faction_id += 1
        self.citizens = []
        self.name = f"Town_{self.faction_id}"
        self.chest = TownChest()
        self.current_order = LordOrder.GATHER_FOOD  # Start with food gathering

    def get_lord_order(self):
        """Determine what order the lord gives based on chest contents."""
        # Priority: Food > Wood > Stone > Socialize
        if self.chest.food < self.FOOD_THRESHOLD:
            return LordOrder.GATHER_FOOD
        elif self.chest.wood < self.WOOD_THRESHOLD:
            return LordOrder.GATHER_WOOD
        elif self.chest.stone < self.STONE_THRESHOLD:
            return LordOrder.GATHER_STONE
        else:
            return LordOrder.SOCIALIZE

    def update(self, delta_time, world):
        """Update town state and issue orders."""
        # Update the current order from the lord
        self.current_order = self.get_lord_order()

        # Lord also follows the order system (but manages the town)
        if self.lord and self.lord.is_alive():
            self._handle_lord_needs(world)

        # Citizens obey the lord's orders
        for citizen in self.citizens:
            if citizen.is_alive() and citizen != self.lord:
                self._handle_citizen_behavior(citizen, world)

    def _handle_lord_needs(self, world):
        """Handle the lord's personal needs from the chest."""
        lord = self.lord

        # Lord withdraws food when hungry (below 80%)
        if lord.hunger < 80.0 and lord.food < 1.0:
            withdrawn = self.chest.withdraw_food(1.0)
            lord.food += withdrawn

    def _handle_citizen_behavior(self, citizen, world):
        """Handle a citizen's behavior based on lord's orders."""
        # First, deposit any resources the citizen is carrying
        self._citizen_deposit_resources(citizen)

        # Citizen withdraws food when hungry (below 80%)
        if citizen.hunger < 80.0 and citizen.food < 1.0:
            withdrawn = self.chest.withdraw_food(1.0)
            citizen.food += withdrawn

        # Set citizen's current order for movement logic
        citizen.current_order = self.current_order
        citizen.home_town = self

    def _citizen_deposit_resources(self, citizen):
        """Have citizen deposit their resources into the town chest."""
        # Deposit all resources
        if citizen.wood > 0:
            self.chest.deposit_wood(citizen.wood)
            citizen.wood = 0.0

        if citizen.stone > 0:
            self.chest.deposit_stone(citizen.stone)
            citizen.stone = 0.0

        # Keep some food for personal use, deposit excess
        if citizen.food > 2.0:  # Keep 2 food for emergencies
            excess = citizen.food - 2.0
            self.chest.deposit_food(excess)
            citizen.food = 2.0

    def is_within_radius(self, x, y):
        """Check if a position is within the town's radius."""
        dist = math.sqrt((x - self.x)**2 + (y - self.y)**2)
        return dist <= self.RADIUS

    def get_nearest_resource_in_radius(self, unit, world, resource_type):
        """Find nearest resource of type within town radius."""
        nearest = None
        nearest_dist = float('inf')

        search_radius = min(unit.VISION_RADIUS, self.RADIUS)

        for dy in range(-search_radius, search_radius + 1):
            for dx in range(-search_radius, search_radius + 1):
                check_x = unit.x + dx
                check_y = unit.y + dy

                # Check if within unit's vision
                dist = math.sqrt(dx * dx + dy * dy)
                if dist > search_radius:
                    continue

                # Check if within town radius
                if not self.is_within_radius(check_x, check_y):
                    continue

                terrain = world.get_terrain_at(check_x, check_y)
                if terrain:
                    if resource_type == 'food' and terrain['name'] == 'Forest':
                        if dist < nearest_dist:
                            nearest_dist = dist
                            nearest = (check_x, check_y)
                    elif resource_type == 'wood' and terrain['name'] == 'Forest':
                        if dist < nearest_dist:
                            nearest_dist = dist
                            nearest = (check_x, check_y)
                    elif resource_type == 'stone' and terrain['name'] in ['Foothills', 'Mountain']:
                        if dist < nearest_dist:
                            nearest_dist = dist
                            nearest = (check_x, check_y)

        return nearest

    def get_nearest_resource_outside_radius(self, unit, world, resource_type):
        """Find nearest resource outside town radius when none inside."""
        nearest = None
        nearest_dist = float('inf')

        for dy in range(-unit.VISION_RADIUS, unit.VISION_RADIUS + 1):
            for dx in range(-unit.VISION_RADIUS, unit.VISION_RADIUS + 1):
                check_x = unit.x + dx
                check_y = unit.y + dy

                dist = math.sqrt(dx * dx + dy * dy)
                if dist > unit.VISION_RADIUS:
                    continue

                terrain = world.get_terrain_at(check_x, check_y)
                if terrain:
                    if resource_type == 'food' and terrain['name'] == 'Forest':
                        if dist < nearest_dist:
                            nearest_dist = dist
                            nearest = (check_x, check_y)
                    elif resource_type == 'wood' and terrain['name'] == 'Forest':
                        if dist < nearest_dist:
                            nearest_dist = dist
                            nearest = (check_x, check_y)
                    elif resource_type == 'stone' and terrain['name'] in ['Foothills', 'Mountain']:
                        if dist < nearest_dist:
                            nearest_dist = dist
                            nearest = (check_x, check_y)

        return nearest

    def __repr__(self):
        return (f"Town({self.name}, pos=({self.x}, {self.y}), "
                f"citizens={len(self.citizens)}, "
                f"chest=[W:{self.chest.wood:.0f}, S:{self.chest.stone:.0f}, F:{self.chest.food:.0f}])")


class TownManager:
    """Manages all towns in the simulation."""

    def __init__(self):
        self.towns = []

    def add_town(self, town):
        """Add a new town to the world."""
        self.towns.append(town)
        print(f"New town founded at ({town.x}, {town.y}) by {town.founder.unit_type.value}!")

    def get_town_at(self, x, y):
        """Get town at specific position."""
        for town in self.towns:
            if town.x == x and town.y == y:
                return town
        return None

    def get_town_by_faction(self, faction_id):
        """Get town by faction ID."""
        for town in self.towns:
            if town.faction_id == faction_id:
                return town
        return None

    def update(self, delta_time, world):
        """Update all towns."""
        for town in self.towns:
            town.update(delta_time, world)

    def get_statistics(self):
        """Print statistics about towns."""
        print(f"\nTown Statistics:")
        print(f"  Total towns: {len(self.towns)}")
        for town in self.towns:
            print(f"  {town.name}: {len(town.citizens)} citizens at ({town.x}, {town.y})")
            print(f"    Chest: Wood={town.chest.wood:.0f}, Stone={town.chest.stone:.0f}, Food={town.chest.food:.0f}")
            print(f"    Current Order: {town.current_order.value}")
