import random
import math
from enum import Enum
from town import Town, TownManager, LordOrder


class UnitType(Enum):
    HUMAN = "Human"
    ELF = "Elf"
    DWARF = "Dwarf"


class Unit:
    SYMBOL = "☻"
    HUNGER_DECAY_RATE = 100.0 / 1800.0  # ~0.0556% per second
    FOOD_GATHER_RATE = 0.2  # food per second from forest tiles
    WOOD_GATHER_RATE = 0.5  # wood per second from forest tiles
    STONE_GATHER_RATE = 0.1  # stone per second from foothills/mountain tiles
    FOOD_TO_HUNGER = 20.0  # 1 food fills 20% hunger
    VISION_RADIUS = 30  # tiles
    MOVE_SPEED = 4.0  # tiles per second
    HUNGER_THRESHOLD = 40.0  # below this, unit seeks food
    WORK_HUNGER_THRESHOLD = 40.0  # minimum hunger to perform work
    WORK_HEALTH_THRESHOLD = 50.0  # minimum health to perform work

    # Relationship constants
    RELATIONSHIP_RADIUS = 5  # tiles - must be within this distance to build relationships
    RELATIONSHIP_RATE = 0.5  # base relationship change per second when near another unit
    RELATIONSHIP_MIN = -100
    RELATIONSHIP_MAX = 100
    STAT_HIGH_THRESHOLD = 65  # above this is considered "high"
    STAT_LOW_THRESHOLD = 35  # below this is considered "low"

    # Unique ID counter
    _next_unit_id = 1

    # Lord/Town founding constants
    LORD_AMBITION_THRESHOLD = 70
    LORD_SOCIABILITY_THRESHOLD = 50
    TOWN_WOOD_COST = 25
    TOWN_STONE_COST = 10
    FOLLOWER_INDEPENDENCE_THRESHOLD = 70
    FOLLOWER_NEUROTICISM_THRESHOLD = 50
    REQUIRED_FOLLOWERS = 2
    TOWN_MIN_DISTANCE = 50  # minimum distance from other towns
    RECRUITMENT_RADIUS = 30  # tiles
    TOWN_INFLUENCE_RADIUS = 50  # radius where towns can recruit passing units
    TOWN_JOIN_INDEPENDENCE_THRESHOLD = 70  # units with independence < this may join
    TOWN_JOIN_SOCIABILITY_THRESHOLD = 50  # units with sociability > this may join
    TOWN_JOIN_NEUROTICISM_THRESHOLD = 60  # units with neuroticism > this may join

    def __init__(self, x, y, unit_type=None):
        # Assign unique ID
        self.unit_id = Unit._next_unit_id
        Unit._next_unit_id += 1

        self.x = x
        self.y = y
        self.unit_type = unit_type if unit_type else random.choice(list(UnitType))
        self.hunger = 75.0  # Starts at 75%
        self.health = 100.0  # Starts at 100
        self.food = 0.0  # Current food inventory
        self.wood = 0.0  # Current wood inventory
        self.stone = 0.0  # Current stone inventory
        self.is_gathering = False
        self.target_x = None
        self.target_y = None
        self.move_cooldown = 0.0  # time until next move

        self.strength = self._generate_trait()
        self.agility = self._generate_trait()
        self.mana = self._generate_trait()
        self.sociability = self._generate_trait()
        self.independence = self._generate_trait()
        self.ambition = self._generate_trait()
        self.neuroticism = self._generate_trait()
        self.morality = self._generate_trait()

        # Relationship memory: maps unit_id -> relationship score (-100 to 100)
        self.relationships = {}

        # Lord/Follower attributes
        self.is_potential_lord = (self.ambition >= self.LORD_AMBITION_THRESHOLD and
                                   self.sociability >= self.LORD_SOCIABILITY_THRESHOLD)
        self.is_lord = False
        self.lord = None  # Reference to lord if following
        self.followers = []  # List of followers if this is a lord
        self.faction_id = None  # Town/faction this unit belongs to
        self.founding_stage = None  # Track town founding progress

        # Citizen behavior attributes (set by town when citizen joins)
        self.current_order = None  # Current order from lord (LordOrder enum)
        self.home_town = None  # Reference to the town this citizen belongs to

    @staticmethod
    def _generate_trait():
        value = random.gauss(50, 15)
        return max(0, min(100, int(value)))

    def update(self, delta_time, world):
        """Update unit state based on elapsed time."""
        # Decrease hunger over time
        self.hunger -= self.HUNGER_DECAY_RATE * delta_time
        self.hunger = max(0.0, self.hunger)

        # Decrease health when starving (hunger < 1)
        if self.hunger < 1.0:
            self.health -= 1.0 * delta_time
            self.health = max(0.0, self.health)

        # Check if unit is on a resource tile and gather resources
        terrain = world.get_terrain_at(self.x, self.y)
        if terrain and terrain['name'] == 'Forest':
            self.is_gathering = True
            # Gather food
            food_to_gather = self.FOOD_GATHER_RATE * delta_time
            gathered_food = world.gather_food(self.x, self.y, food_to_gather)
            self.food += gathered_food
            # Gather wood
            wood_to_gather = self.WOOD_GATHER_RATE * delta_time
            self.wood += wood_to_gather
        elif terrain and terrain['name'] in ['Foothills', 'Mountain']:
            self.is_gathering = True
            # Gather stone
            stone_to_gather = self.STONE_GATHER_RATE * delta_time
            self.stone += stone_to_gather
        else:
            self.is_gathering = False

        # Auto-eat food when hungry (below 80%)
        if self.hunger < 80.0 and self.food >= 1.0:
            self.eat()

        # Lord behavior - town founding logic
        if self.is_potential_lord and self.faction_id is None and self.lord is None:
            self._handle_lord_behavior(world)

        # Check if unaffiliated unit should join a nearby town
        if self.faction_id is None and self.lord is None:
            self._check_town_influence(world)

        # Update relationships with nearby units
        self._update_relationships(delta_time, world)

        # Movement logic
        self.move_cooldown -= delta_time
        if self.move_cooldown <= 0:
            self._handle_movement(world)
            self.move_cooldown = 1.0 / self.MOVE_SPEED

    def _is_in_survival_mode(self):
        """Check if unit needs to prioritize food gathering for survival."""
        return self.hunger < self.HUNGER_THRESHOLD or self.health < self.WORK_HEALTH_THRESHOLD or self.food == 0

    def _is_gathering_for_town(self):
        """Check if unit is a potential lord gathering resources for town founding."""
        if not self.is_potential_lord:
            return False
        if self.faction_id is not None or self.lord is not None:
            return False
        # Check if still needs resources for town
        return self.wood < self.TOWN_WOOD_COST or self.stone < self.TOWN_STONE_COST

    def _handle_movement(self, world):
        """Handle unit movement decisions."""
        # Followers tether to their lord (pre-town founding phase)
        if self.lord is not None and self.lord.is_alive():
            # Stay near lord (within 5 tiles)
            dist_to_lord = math.sqrt((self.x - self.lord.x)**2 + (self.y - self.lord.y)**2)
            if dist_to_lord > 5:
                self.target_x = self.lord.x
                self.target_y = self.lord.y
        # Lords in recruiting phase actively search for units
        elif self.is_lord and self.founding_stage == 'recruiting':
            recruit = self._find_nearest_recruit(world)
            if recruit:
                self.target_x = recruit.x
                self.target_y = recruit.y
            else:
                # No recruits visible, wander to explore
                if self.target_x is None or (self.x == self.target_x and self.y == self.target_y):
                    self._wander(world)
        # Citizens obey lord orders
        elif self.faction_id is not None and self.home_town is not None:
            self._handle_citizen_movement(world)
        elif not self.is_gathering:
            if self._is_in_survival_mode():
                # Priority: Find food sources (forests)
                forest_tile = self._find_nearest_forest(world)
                if forest_tile:
                    self.target_x, self.target_y = forest_tile
                else:
                    self._wander(world)
            elif self._is_gathering_for_town():
                # Potential lord gathering resources for town founding
                needs_wood = self.wood < self.TOWN_WOOD_COST
                needs_stone = self.stone < self.TOWN_STONE_COST

                target_tile = None
                if needs_wood and needs_stone:
                    # Need both - find whichever is closer
                    forest = self._find_nearest_forest(world)
                    stone = self._find_nearest_stone(world)
                    if forest and stone:
                        forest_dist = math.sqrt((forest[0] - self.x)**2 + (forest[1] - self.y)**2)
                        stone_dist = math.sqrt((stone[0] - self.x)**2 + (stone[1] - self.y)**2)
                        target_tile = forest if forest_dist <= stone_dist else stone
                    else:
                        target_tile = forest or stone
                elif needs_wood:
                    target_tile = self._find_nearest_forest(world)
                elif needs_stone:
                    target_tile = self._find_nearest_stone(world)

                if target_tile:
                    self.target_x, self.target_y = target_tile
                else:
                    self._wander(world)
            else:
                # Not in survival mode: gather wood and stone resources
                resource_tile = self._find_nearest_resource(world)
                if resource_tile:
                    self.target_x, self.target_y = resource_tile
                else:
                    self._wander(world)

        # Move towards target if we have one
        if self.target_x is not None and self.target_y is not None:
            self._move_towards_target(world)
            # Clear target if reached
            if self.x == self.target_x and self.y == self.target_y:
                self.target_x = None
                self.target_y = None

    def _handle_citizen_movement(self, world):
        """Handle movement for citizens obeying lord's orders."""
        town = self.home_town

        # Survival mode overrides orders - but try to get food from chest first
        if self._is_in_survival_mode():
            # Try to return to town to get food from chest
            dist_to_town = math.sqrt((self.x - town.x)**2 + (self.y - town.y)**2)
            if dist_to_town > 5:
                # Return to town center to access chest
                self.target_x = town.x
                self.target_y = town.y
            else:
                # At town, find food if chest is empty
                if town.chest.food < 1.0:
                    forest_tile = self._find_nearest_forest(world)
                    if forest_tile:
                        self.target_x, self.target_y = forest_tile
            return

        # Already gathering, don't change target
        if self.is_gathering:
            return

        # Follow lord's orders
        if self.current_order == LordOrder.GATHER_WOOD:
            target = town.get_nearest_resource_in_radius(self, world, 'wood')
            if not target:
                # Need to leave town radius to find wood
                target = town.get_nearest_resource_outside_radius(self, world, 'wood')
            if target:
                self.target_x, self.target_y = target
            else:
                self._wander_in_town(world)

        elif self.current_order == LordOrder.GATHER_STONE:
            target = town.get_nearest_resource_in_radius(self, world, 'stone')
            if not target:
                # Need to leave town radius to find stone
                target = town.get_nearest_resource_outside_radius(self, world, 'stone')
            if target:
                self.target_x, self.target_y = target
            else:
                self._wander_in_town(world)

        elif self.current_order == LordOrder.GATHER_FOOD:
            target = town.get_nearest_resource_in_radius(self, world, 'food')
            if not target:
                # Need to leave town radius to find food
                target = town.get_nearest_resource_outside_radius(self, world, 'food')
            if target:
                self.target_x, self.target_y = target
            else:
                self._wander_in_town(world)

        elif self.current_order == LordOrder.SOCIALIZE:
            # Stay near the town center, wander within radius
            self._wander_in_town(world)

        else:
            # No order, return to town
            self._wander_in_town(world)

    def _wander_in_town(self, world):
        """Wander randomly within the town's radius."""
        if self.home_town is None:
            self._wander(world)
            return

        town = self.home_town
        # Pick a random point within town radius
        angle = random.uniform(0, 2 * math.pi)
        distance = random.uniform(0, town.RADIUS * 0.8)  # Stay well within radius
        target_x = town.x + int(math.cos(angle) * distance)
        target_y = town.y + int(math.sin(angle) * distance)

        # Clamp to world bounds
        target_x = max(0, min(world.width - 1, target_x))
        target_y = max(0, min(world.height - 1, target_y))

        self.target_x = target_x
        self.target_y = target_y

    def _update_relationships(self, delta_time, world):
        """Update relationships with nearby units based on proximity and personality."""
        if not hasattr(world, 'unit_manager'):
            return

        for other in world.unit_manager.units:
            if other == self or not other.is_alive():
                continue

            # Check if within relationship radius
            dist = math.sqrt((self.x - other.x)**2 + (self.y - other.y)**2)
            if dist > self.RELATIONSHIP_RADIUS:
                continue

            # Calculate relationship modifier based on stats
            modifier = self._calculate_relationship_modifier(other)

            # Update relationship score
            change = self.RELATIONSHIP_RATE * modifier * delta_time
            current = self.relationships.get(other.unit_id, 0)
            new_value = max(self.RELATIONSHIP_MIN, min(self.RELATIONSHIP_MAX, current + change))
            self.relationships[other.unit_id] = new_value

    def _calculate_relationship_modifier(self, other):
        """
        Calculate the relationship modifier based on personality traits.

        Rules:
        - Sociability: High sociability ONLY impacts positively (unique)
                      Low sociability negatively impacts with high sociability others
        - Independence, Neuroticism, Morality:
                      Same levels (both high or both low) = positive
                      Opposite levels (one high, one low) = negative
        - Strength, Agility, Mana, Ambition: Don't affect relationships
        """
        modifier = 1.0  # Base positive modifier

        # Helper to check stat levels
        def is_high(stat):
            return stat >= self.STAT_HIGH_THRESHOLD

        def is_low(stat):
            return stat <= self.STAT_LOW_THRESHOLD

        # Sociability - unique: high never impacts negatively
        if is_high(self.sociability):
            # High sociability always adds positive influence
            modifier += 0.5
        elif is_low(self.sociability):
            # Low sociability has negative impact with high sociability others
            if is_high(other.sociability):
                modifier -= 1.0

        # Other's sociability effect on this unit
        if is_high(other.sociability):
            # Being around high sociability people is pleasant
            modifier += 0.3

        # Independence - similar levels bond, opposite levels clash
        if is_high(self.independence) and is_high(other.independence):
            modifier += 0.4
        elif is_low(self.independence) and is_low(other.independence):
            modifier += 0.4
        elif (is_high(self.independence) and is_low(other.independence)) or (is_low(self.independence) and is_high(other.independence)):
            modifier -= 0.4

        # Neuroticism - similar levels bond, opposite levels clash
        if is_high(self.neuroticism) and is_high(other.neuroticism):
            modifier += 0.4
        elif is_low(self.neuroticism) and is_low(other.neuroticism):
            modifier += 0.4
        elif (is_high(self.neuroticism) and is_low(other.neuroticism)) or (is_low(self.neuroticism) and is_high(other.neuroticism)):
            modifier -= 0.4

        # Morality - similar levels bond, opposite levels clash
        if is_high(self.morality) and is_high(other.morality):
            modifier += 0.4
        elif is_low(self.morality) and is_low(other.morality):
            modifier += 0.4
        elif (is_high(self.morality) and is_low(other.morality)) or (is_low(self.morality) and is_high(other.morality)):
            modifier -= 0.4

        return modifier

    def get_relationship(self, other_unit):
        """Get the relationship score with another unit."""
        return self.relationships.get(other_unit.unit_id, 0)

    def _find_nearest_forest(self, world):
        """Find the nearest forest tile within vision radius."""
        nearest = None
        nearest_dist = float('inf')

        for dy in range(-self.VISION_RADIUS, self.VISION_RADIUS + 1):
            for dx in range(-self.VISION_RADIUS, self.VISION_RADIUS + 1):
                check_x = self.x + dx
                check_y = self.y + dy

                # Check if within circular vision radius
                dist = math.sqrt(dx * dx + dy * dy)
                if dist > self.VISION_RADIUS:
                    continue

                terrain = world.get_terrain_at(check_x, check_y)
                if terrain and terrain['name'] == 'Forest':
                    if dist < nearest_dist:
                        nearest_dist = dist
                        nearest = (check_x, check_y)

        return nearest

    def _find_nearest_resource(self, world):
        """Find the nearest resource tile (forest, foothills, mountain) within vision radius."""
        nearest = None
        nearest_dist = float('inf')
        resource_terrains = ['Forest', 'Foothills', 'Mountain']

        for dy in range(-self.VISION_RADIUS, self.VISION_RADIUS + 1):
            for dx in range(-self.VISION_RADIUS, self.VISION_RADIUS + 1):
                check_x = self.x + dx
                check_y = self.y + dy

                # Check if within circular vision radius
                dist = math.sqrt(dx * dx + dy * dy)
                if dist > self.VISION_RADIUS:
                    continue

                terrain = world.get_terrain_at(check_x, check_y)
                if terrain and terrain['name'] in resource_terrains:
                    if dist < nearest_dist:
                        nearest_dist = dist
                        nearest = (check_x, check_y)

        return nearest

    def _find_nearest_stone(self, world):
        """Find the nearest stone tile (foothills or mountain) within vision radius."""
        nearest = None
        nearest_dist = float('inf')

        for dy in range(-self.VISION_RADIUS, self.VISION_RADIUS + 1):
            for dx in range(-self.VISION_RADIUS, self.VISION_RADIUS + 1):
                check_x = self.x + dx
                check_y = self.y + dy

                # Check if within circular vision radius
                dist = math.sqrt(dx * dx + dy * dy)
                if dist > self.VISION_RADIUS:
                    continue

                terrain = world.get_terrain_at(check_x, check_y)
                if terrain and terrain['name'] in ['Foothills', 'Mountain']:
                    if dist < nearest_dist:
                        nearest_dist = dist
                        nearest = (check_x, check_y)

        return nearest

    def _find_nearest_recruit(self, world):
        """Find the nearest unaffiliated unit within vision radius for recruitment."""
        if not hasattr(world, 'unit_manager'):
            return None

        nearest = None
        nearest_dist = float('inf')

        for unit in world.unit_manager.units:
            if unit == self or not unit.is_alive():
                continue
            if unit.faction_id is not None or unit.lord is not None:
                continue

            # Check distance
            dist = math.sqrt((self.x - unit.x)**2 + (self.y - unit.y)**2)
            if dist > self.VISION_RADIUS:
                continue

            if dist < nearest_dist:
                nearest_dist = dist
                nearest = unit

        return nearest

    def _wander(self, world):
        """Wander in a random direction to explore for food."""
        # Pick a random direction to wander
        angle = random.uniform(0, 2 * math.pi)
        distance = random.randint(5, 15)
        target_x = self.x + int(math.cos(angle) * distance)
        target_y = self.y + int(math.sin(angle) * distance)

        # Clamp to world bounds
        target_x = max(0, min(world.width - 1, target_x))
        target_y = max(0, min(world.height - 1, target_y))

        self.target_x = target_x
        self.target_y = target_y

    def _move_towards_target(self, world):
        """Move one step towards the target position."""
        if self.target_x is None or self.target_y is None:
            return

        dx = self.target_x - self.x
        dy = self.target_y - self.y

        move_x = 0
        move_y = 0

        if dx != 0:
            move_x = 1 if dx > 0 else -1
        if dy != 0:
            move_y = 1 if dy > 0 else -1

        new_x = self.x + move_x
        new_y = self.y + move_y

        if 0 <= new_x < world.width and 0 <= new_y < world.height:
            self.x = new_x
            self.y = new_y

    def _handle_lord_behavior(self, world):
        """Handle town founding progression for potential lords."""
        # Stage 1: Stockpile resources
        if self.founding_stage is None:
            if self.wood >= self.TOWN_WOOD_COST and self.stone >= self.TOWN_STONE_COST:
                self.founding_stage = 'recruiting'
                self.is_lord = True

        # Stage 2: Recruit followers
        elif self.founding_stage == 'recruiting':
            if len(self.followers) < self.REQUIRED_FOLLOWERS:
                self._recruit_followers(world)
            else:
                self.founding_stage = 'seeking_site'

        # Stage 3: Find good site
        elif self.founding_stage == 'seeking_site':
            site = self._evaluate_current_site(world)
            if site['is_good']:
                self.founding_stage = 'founding'
            else:
                # Move to better location
                better_site = self._find_better_site(world)
                if better_site:
                    self.target_x, self.target_y = better_site

        # Stage 4: Found town
        elif self.founding_stage == 'founding':
            self._found_town(world)

    def _check_town_influence(self, world):
        """Check if unit is within a town's influence radius and should join."""
        if not hasattr(world, 'town_manager'):
            return

        for town in world.town_manager.towns:
            # Check distance to town
            dist = math.sqrt((self.x - town.x)**2 + (self.y - town.y)**2)
            if dist > self.TOWN_INFLUENCE_RADIUS:
                continue

            # Unit is within influence radius - check if they want to join
            # Join if independence < 70 OR sociability > 50 OR neuroticism > 60
            if (self.independence < self.TOWN_JOIN_INDEPENDENCE_THRESHOLD or
                self.sociability > self.TOWN_JOIN_SOCIABILITY_THRESHOLD or
                self.neuroticism > self.TOWN_JOIN_NEUROTICISM_THRESHOLD):
                # Join the town!
                self.faction_id = town.faction_id
                self.home_town = town
                town.citizens.append(self)
                return  # Only join one town

    def _recruit_followers(self, world):
        """Try to recruit nearby unaffiliated units (must be within 5 tiles)."""
        if hasattr(world, 'unit_manager'):
            for unit in world.unit_manager.units:
                if unit == self or not unit.is_alive():
                    continue
                if unit.faction_id is not None or unit.lord is not None:
                    continue

                # Check distance - must be within 5 tiles to make proposition
                dist = math.sqrt((self.x - unit.x)**2 + (self.y - unit.y)**2)
                if dist > 5:
                    continue

                # Proposition
                if (unit.independence <= self.FOLLOWER_INDEPENDENCE_THRESHOLD or
                    unit.neuroticism >= self.FOLLOWER_NEUROTICISM_THRESHOLD):
                    # Accept!
                    unit.lord = self
                    self.followers.append(unit)
                    if len(self.followers) >= self.REQUIRED_FOLLOWERS:
                        break

    def _evaluate_current_site(self, world):
        """Evaluate if current location is good for a town."""
        # Check distance from other towns
        if hasattr(world, 'town_manager'):
            for town in world.town_manager.towns:
                dist = math.sqrt((self.x - town.x)**2 + (self.y - town.y)**2)
                if dist < self.TOWN_MIN_DISTANCE:
                    return {'is_good': False, 'reason': 'too_close_to_town'}

        # Check for nearby resources (within 20 tiles)
        has_forest = False
        has_stone = False
        search_radius = 20

        for dy in range(-search_radius, search_radius + 1):
            for dx in range(-search_radius, search_radius + 1):
                check_x = self.x + dx
                check_y = self.y + dy
                dist = math.sqrt(dx * dx + dy * dy)
                if dist > search_radius:
                    continue

                terrain = world.get_terrain_at(check_x, check_y)
                if terrain:
                    if terrain['name'] == 'Forest':
                        has_forest = True
                    if terrain['name'] in ['Foothills', 'Mountain']:
                        has_stone = True

                if has_forest and has_stone:
                    return {'is_good': True}

        return {'is_good': False, 'reason': 'no_resources'}

    def _find_better_site(self, world):
        """Search for a better site within vision range."""
        search_radius = self.VISION_RADIUS

        for dy in range(-search_radius, search_radius + 1):
            for dx in range(-search_radius, search_radius + 1):
                check_x = self.x + dx
                check_y = self.y + dy
                dist = math.sqrt(dx * dx + dy * dy)
                if dist > search_radius:
                    continue

                # Temporarily set position to check
                old_x, old_y = self.x, self.y
                self.x, self.y = check_x, check_y
                site_eval = self._evaluate_current_site(world)
                self.x, self.y = old_x, old_y

                if site_eval['is_good']:
                    return (check_x, check_y)

        return None

    def _found_town(self, world):
        """Create the town and convert followers to citizens."""
        if hasattr(world, 'town_manager'):
            # Consume resources
            self.wood -= self.TOWN_WOOD_COST
            self.stone -= self.TOWN_STONE_COST

            # Create town
            town = Town(self.x, self.y, self)
            world.town_manager.add_town(town)

            # Set faction and home_town for lord
            self.faction_id = town.faction_id
            self.home_town = town

            # Convert followers to citizens
            for follower in self.followers:
                follower.lord = None
                follower.faction_id = town.faction_id
                follower.home_town = town
                town.citizens.append(follower)

            self.followers = []
            self.founding_stage = None
            town.citizens.append(self)

    def eat(self):
        """Consume 1 food to restore 20% hunger."""
        if self.food >= 1.0:
            self.food -= 1.0
            self.hunger = min(100.0, self.hunger + self.FOOD_TO_HUNGER)
            return True
        return False

    def is_alive(self):
        return self.health > 0

    def get_hunger_status(self):
        if self.hunger >= 75:
            return "Well Fed"
        elif self.hunger >= 50:
            return "Satisfied"
        elif self.hunger >= 25:
            return "Hungry"
        else:
            return "Starving"

    def __repr__(self):
        return (f"Unit(id={self.unit_id}, {self.unit_type.value}, pos=({self.x}, {self.y}), "
                f"health={self.health:.1f}, hunger={self.hunger:.1f}%, food={self.food:.1f}, wood={self.wood:.1f}, stone={self.stone:.1f}, "
                f"STR:{self.strength}, AGI:{self.agility}, MAN:{self.mana}, "
                f"SOC:{self.sociability}, IND:{self.independence}, AMB:{self.ambition}, NEU:{self.neuroticism}, MOR:{self.morality})")


class UnitManager:
    """Manages all units in the simulation."""

    def __init__(self):
        self.units = []

    def spawn_units(self, count, world):
        """Spawn units randomly across the map."""
        for _ in range(count):
            x = random.randint(0, world.width - 1)
            y = random.randint(0, world.height - 1)
            unit = Unit(x, y)
            self.units.append(unit)

    def update(self, delta_time, world):
        """Update all units."""
        for unit in self.units:
            unit.update(delta_time, world)

    def get_units_at(self, x, y):
        return [unit for unit in self.units if unit.x == x and unit.y == y]

    def get_alive_units(self):
        return [unit for unit in self.units if unit.is_alive()]

    def get_statistics(self):
        """Print statistics about units."""
        alive = self.get_alive_units()
        type_counts = {ut: 0 for ut in UnitType}
        total_hunger = 0
        total_food = 0
        total_wood = 0
        total_stone = 0

        for unit in alive:
            type_counts[unit.unit_type] += 1
            total_hunger += unit.hunger
            total_food += unit.food
            total_wood += unit.wood
            total_stone += unit.stone

        print(f"\nUnit Statistics:")
        print(f"  Total alive: {len(alive)}/{len(self.units)}")
        for ut, count in type_counts.items():
            print(f"  {ut.value}: {count}")
        if alive:
            avg_hunger = total_hunger / len(alive)
            print(f"  Average hunger: {avg_hunger:.1f}%")
            print(f"  Total food held: {total_food:.1f}")
            print(f"  Total wood held: {total_wood:.1f}")
            print(f"  Total stone held: {total_stone:.1f}")

        return {
            'alive': len(alive),
            'total': len(self.units),
            'by_type': type_counts
        }
