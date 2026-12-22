import re
from src.planner.grocery_generator import GroceryGenerator


# Ingredient-name patterns are deliberately explicit. They screen the
# ingredient records supplied with each recipe; they are not a guarantee
# about hidden ingredients, substitutions, labels, or cross-contact.
ALLERGEN_TERMS = {
    "Peanuts": (
        "peanut", "peanuts", "groundnut", "groundnuts", "arachis",
        "peanut butter", "peanut oil", "peanut flour", "peanut sauce",
        "arachide", "arachides", "cacahuete", "cacahuetes",
        "فول سوداني", "فستق عبيد",
    ),
    "Tree nuts (almonds, walnuts, cashews, etc.)": (
        "almond", "almonds", "walnut", "walnuts", "cashew", "cashews",
        "pistachio", "pistachios", "hazelnut", "hazelnuts", "pecan",
        "pecans", "macadamia", "brazil nut", "brazil nuts", "pine nut",
        "pine nuts", "chestnut", "chestnuts", "mixed nuts", "tree nuts",
        "nuts", "nut butter", "nut spread", "praline", "marzipan",
        "amande", "amandes", "noix", "noix de cajou", "pistache",
        "pistaches", "noisette", "noisettes", "pignon", "pignons",
        "لوز", "جوز", "كاجو", "فستق حلبي", "بندق", "صنوبر",
    ),
    "Milk / dairy": (
        "milk", "dairy", "yogurt", "yoghurt", "labneh", "cheese",
        "cheddar", "mozzarella", "feta", "parmesan", "butter",
        "ghee", "cream", "whey", "casein", "caseinate", "buttermilk",
        "kefir", "curd", "ricotta", "cream cheese", "sour cream",
        "lait", "produit laitier", "produits laitiers", "yaourt",
        "fromage", "beurre", "creme", "lactoserum", "caséine",
        "حليب", "لبن", "لبنة", "جبنة", "زبدة", "قشطة", "مصل اللبن",
    ),
    "Eggs": (
        "egg", "eggs", "egg white", "egg whites", "egg yolk",
        "egg yolks", "albumin", "mayonnaise", "meringue",
        "oeuf", "oeufs", "œuf", "œufs", "بيض",
    ),
    "Wheat / gluten": (
        "wheat", "gluten", "barley", "rye", "bulgur", "burghul",
        "freekeh", "semolina", "couscous", "farro", "spelt",
        "triticale", "malt", "seitan", "breadcrumbs", "bread crumbs",
        "panko", "flour", "wheat flour", "all purpose flour", "plain flour",
        "pasta", "wheat noodles", "soy sauce", "blé", "ble", "orge",
        "seigle", "boulgour", "semoule", "farine", "قمح", "برغل",
        "فريكة", "سميد", "شعير", "جاودار", "طحين", "دقيق",
    ),
    "Soy": (
        "soy", "soya", "soybean", "soybeans", "tofu", "tempeh",
        "edamame", "miso", "soy sauce", "soya sauce", "soy lecithin",
        "soy protein", "soy flour", "soja", "sauce soja", "صويا",
    ),
    "Sesame": (
        "sesame", "sesame seed", "sesame seeds", "sesame oil",
        "tahini", "tahina", "tehina", "sésame", "سمسم", "طحينة",
    ),
    "Fish": (
        "fish", "anchovy", "anchovies", "sardine", "sardines", "salmon",
        "tuna", "cod", "trout", "mackerel", "haddock", "herring",
        "tilapia", "sea bass", "sea bream", "fish sauce", "fish stock",
        "worcestershire sauce", "poisson", "مأكولات بحرية", "سمك", "أسماك",
    ),
    "Crustacean shellfish (shrimp, crab, etc.)": (
        "shrimp", "prawn", "prawns", "crab", "lobster", "crayfish",
        "krill", "langoustine", "crevette", "crevettes", "crabe",
        "homard", "ecrevisse", "écrevisse", "روبيان", "جمبري", "قريدس", "سلطعون",
    ),
    "Molluscs (mussels, oysters, etc.)": (
        "mussel", "mussels", "oyster", "oysters", "squid", "octopus",
        "clam", "clams", "scallop", "scallops", "cuttlefish", "abalone",
        "snail", "snails", "whelk", "moule", "moules", "huitre", "huître",
        "calmar", "poulpe", "coquillage", "محار", "بلح البحر", "حبار", "أخطبوط",
    ),
    "Mustard": (
        "mustard", "mustard seed", "mustard seeds", "dijon", "moutarde", "خردل",
    ),
    "Celery": (
        "celery", "celeriac", "celery seed", "celery salt", "celeri", "céleri", "كرفس",
    ),
    "Lupin": (
        "lupin", "lupine", "lupin flour", "lupine flour", "ترمس",
    ),
}

MEAT_AND_POULTRY_TERMS = (
    "beef", "lamb", "mutton", "sheep", "veal", "chicken", "turkey",
    "duck", "goose", "quail", "poultry", "goat meat", "venison",
    "rabbit", "bison", "buffalo meat", "meat", "pork", "bacon", "ham",
    "pancetta", "prosciutto", "guanciale", "sausage", "salami",
    "pepperoni", "chorizo", "lard", "gelatin", "gelatine", "collagen",
    "bone broth", "beef broth", "chicken broth", "meat broth",
    "beef stock", "chicken stock", "meat stock", "animal fat", "tallow",
    "rennet", "boeuf", "bœuf", "agneau", "mouton", "poulet", "dinde",
    "canard", "porc", "jambon", "saucisse", "viande", "viande hachee",
    "viande hachée", "lard", "gelatine", "gélatine", "لحم", "لحم بقر",
    "لحم غنم", "دجاج", "ديك رومي", "بط", "خنزير", "لحم خنزير",
    "نقانق", "سجق", "شحم", "جيلاتين",
)

FISH_AND_SEAFOOD_TERMS = tuple(dict.fromkeys(
    ALLERGEN_TERMS["Fish"]
    + ALLERGEN_TERMS["Crustacean shellfish (shrimp, crab, etc.)"]
    + ALLERGEN_TERMS["Molluscs (mussels, oysters, etc.)"]
))

PORK_TERMS = (
    "pork", "bacon", "ham", "lard", "pancetta", "prosciutto",
    "pork belly", "pork sausage", "pork fat", "guanciale", "porc",
    "jambon", "charcuterie", "lard", "خنزير", "لحم خنزير",
)

ALCOHOL_TERMS = (
    "alcohol", "wine", "red wine", "white wine", "beer", "ale",
    "brandy", "rum", "vodka", "whisky", "whiskey", "bourbon",
    "liqueur", "liquor", "sake", "mirin", "cooking wine", "vin",
    "biere", "bière", "rhum", "alcool", "boisson alcoolisee",
    "كحول", "نبيذ", "خمر", "بيرة", "عرق",
)

DAIRY_TERMS = ALLERGEN_TERMS["Milk / dairy"]
EGG_TERMS = ALLERGEN_TERMS["Eggs"]
GLUTEN_TERMS = ALLERGEN_TERMS["Wheat / gluten"] + ("oat", "oats")

CUSTOM_TERM_EXPANSIONS = {
    "dairy": DAIRY_TERMS,
    "milk": DAIRY_TERMS,
    "lactose": DAIRY_TERMS,
    "casein": DAIRY_TERMS,
    "whey": DAIRY_TERMS,
    "gluten": GLUTEN_TERMS,
    "wheat": GLUTEN_TERMS,
    "nuts": ALLERGEN_TERMS["Tree nuts (almonds, walnuts, cashews, etc.)"]
        + ("mixed nuts", "nuts"),
    "tree nuts": ALLERGEN_TERMS["Tree nuts (almonds, walnuts, cashews, etc.)"]
        + ("mixed nuts", "nuts"),
    "shellfish": (
        ALLERGEN_TERMS["Crustacean shellfish (shrimp, crab, etc.)"]
        + ALLERGEN_TERMS["Molluscs (mussels, oysters, etc.)"]
    ),
    "seafood": FISH_AND_SEAFOOD_TERMS,
    "egg": EGG_TERMS,
    "eggs": EGG_TERMS,
    "soy": ALLERGEN_TERMS["Soy"],
    "soya": ALLERGEN_TERMS["Soy"],
    "sesame": ALLERGEN_TERMS["Sesame"],
    "fish": ALLERGEN_TERMS["Fish"],
    "lait": DAIRY_TERMS,
    "arachide": ALLERGEN_TERMS["Peanuts"],
    "arachides": ALLERGEN_TERMS["Peanuts"],
    "cacahuete": ALLERGEN_TERMS["Peanuts"],
    "cacahuetes": ALLERGEN_TERMS["Peanuts"],
    "فول سوداني": ALLERGEN_TERMS["Peanuts"],
    "لوز": ALLERGEN_TERMS["Tree nuts (almonds, walnuts, cashews, etc.)"],
    "جوز": ALLERGEN_TERMS["Tree nuts (almonds, walnuts, cashews, etc.)"],
    "كاجو": ALLERGEN_TERMS["Tree nuts (almonds, walnuts, cashews, etc.)"],
    "بيض": EGG_TERMS,
    "قمح": GLUTEN_TERMS,
    "برغل": GLUTEN_TERMS,
    "سمسم": ALLERGEN_TERMS["Sesame"],
    "طحينة": ALLERGEN_TERMS["Sesame"],
    "صويا": ALLERGEN_TERMS["Soy"],
    "سمك": ALLERGEN_TERMS["Fish"],
    "مأكولات بحرية": FISH_AND_SEAFOOD_TERMS,
    "حليب": DAIRY_TERMS,
    "خردل": ALLERGEN_TERMS["Mustard"],
    "كرفس": ALLERGEN_TERMS["Celery"],
    "ترمس": ALLERGEN_TERMS["Lupin"],
    "blé": GLUTEN_TERMS,
    "boulgour": GLUTEN_TERMS,
    "semoule": GLUTEN_TERMS,
    "fromage": DAIRY_TERMS,
    "cacahuète": ALLERGEN_TERMS["Peanuts"],
    "noix": ALLERGEN_TERMS["Tree nuts (almonds, walnuts, cashews, etc.)"],
    "oeuf": EGG_TERMS,
    "œuf": EGG_TERMS,
    "sésame": ALLERGEN_TERMS["Sesame"],
    "soja": ALLERGEN_TERMS["Soy"],
    "poisson": ALLERGEN_TERMS["Fish"],
    "fruits de mer": FISH_AND_SEAFOOD_TERMS,
    "moutarde": ALLERGEN_TERMS["Mustard"],
    "céleri": ALLERGEN_TERMS["Celery"],
}


class WeeklyMealPlanner:
    """
    Generate weekly Lebanese meal plans using inventory, recipe retrieval,
    ingredient-level food preference filtering, and grocery generation.

    Preference filtering uses the ingredient names recorded in each recipe.
    It cannot identify undeclared ingredients, cross-contact, or changes made
    by manufacturers or cooks. Users with allergies must still verify labels
    and preparation conditions.
    """

    def __init__(
        self,
        recipe_retriever,
        inventory_manager,
        grocery_generator=None,
    ):
        self.recipe_retriever = recipe_retriever
        self.inventory_manager = inventory_manager
        self.grocery_generator = grocery_generator or GroceryGenerator()

    @staticmethod
    def _validate_positive_integer(value, name):
        """Validate a positive integer parameter."""
        if (
            not isinstance(value, int)
            or isinstance(value, bool)
            or value < 1
        ):
            raise ValueError(f"{name} must be a positive integer.")

    def _get_inventory_context(self, expiry_window_days):
        """Collect inventory IDs and ingredients nearing expiry."""
        inventory_ids = self.inventory_manager.get_inventory_ids()
        expiring_ingredients = self.inventory_manager.get_expiring_ingredients(
            within_days=expiry_window_days
        )

        expiring_ids = list(dict.fromkeys(
            item["id"]
            for item in expiring_ingredients
            if item.get("id") is not None
        ))

        inventory_details = self.inventory_manager.get_inventory_details()

        return {
            "inventory_ids": inventory_ids,
            "expiring_ids": expiring_ids,
            "expiring_ingredients": expiring_ingredients,
            "inventory_details": inventory_details,
        }

    @staticmethod
    def _prepare_candidates(search_results):
        """Extract unique, explicitly identified Lebanese recipes."""
        candidates = []
        seen_recipe_ids = set()

        for result in search_results:
            metadata = result.get("metadata", {})
            cuisine = metadata.get("cuisine", "")

            if not isinstance(cuisine, str) or cuisine.strip().casefold() != "lebanese":
                continue

            recipe = metadata.get("recipe")
            if not isinstance(recipe, dict):
                continue

            recipe_id = recipe.get("id") or metadata.get("id")
            if not recipe_id or recipe_id in seen_recipe_ids:
                continue

            seen_recipe_ids.add(recipe_id)
            candidates.append({
                "recipe_id": recipe_id,
                "recipe_name": (
                    recipe.get("name_en")
                    or recipe.get("name")
                    or metadata.get("name_en")
                    or "Unknown recipe"
                ),
                "recipe": recipe,
                "score": result.get("score", 0.0),
                "semantic_score": result.get("semantic_score", 0.0),
                "ingredient_coverage": result.get("ingredient_coverage", 0.0),
                "expiry_coverage": result.get("expiry_coverage", 0.0),
                "matched_expiring_groups": result.get("matched_expiring_groups", 0),
                "missing_required_groups": result.get("missing_required_groups", []),
            })

        return candidates

    @staticmethod
    def _normalize_text(value):
        """Normalize ingredient labels for conservative phrase matching."""
        import unicodedata

        value = unicodedata.normalize(
            "NFKC",
            str(value or "").casefold().replace("&", " and "),
        )
        value = value.replace("_", " ")
        value = re.sub(r"[^\w]+", " ", value, flags=re.UNICODE)
        return " ".join(value.split())

    @classmethod
    def _contains_term(cls, ingredient_text, term):
        """Match a whole normalized phrase, allowing simple plural forms."""
        text = cls._normalize_text(ingredient_text)
        target = cls._normalize_text(term)
        if not text or not target:
            return False

        text_tokens = text.split()
        target_tokens = target.split()
        width = len(target_tokens)

        for start in range(len(text_tokens) - width + 1):
            candidate = text_tokens[start:start + width]
            if candidate == target_tokens:
                return True
            if width == 1:
                word = candidate[0]
                singular = target_tokens[0]
                if word == singular + "s" or word == singular + "es":
                    return True
                if singular.endswith("y") and word == singular[:-1] + "ies":
                    return True
        return False

    @classmethod
    def _extract_ingredient_names(cls, recipe):
        """Read actual, displayable ingredient names from supported recipe schemas."""
        names = []

        def add(value):
            if isinstance(value, str):
                cleaned = value.strip()
                if cleaned and cls._normalize_text(cleaned):
                    names.append(cleaned)
            elif isinstance(value, dict):
                for key in (
                    "name", "canonical_name", "ingredient", "ingredient_name",
                    "original", "detected_label",
                ):
                    item = value.get(key)
                    if isinstance(item, str):
                        add(item)
                for key, nested in value.items():
                    if key in {
                        "name", "canonical_name", "ingredient", "ingredient_name",
                        "original", "detected_label",
                    }:
                        continue
                    if isinstance(nested, (list, dict)):
                        add(nested)
            elif isinstance(value, (list, tuple)):
                for item in value:
                    add(item)

        # Read all available name representations. In the enriched recipe
        # schema, ingredients_detailed is the primary list and
        # ingredients_normalized supplies original + canonical aliases.
        for field in (
            "ingredients_detailed",
            "ingredients",
            "ingredients_original",
            "ingredients_normalized",
        ):
            value = recipe.get(field)
            if isinstance(value, (list, tuple, dict)):
                add(value)

        # Preserve order while removing duplicated aliases.
        unique = []
        seen = set()
        for name in names:
            normalized = cls._normalize_text(name)
            if normalized and normalized not in seen:
                seen.add(normalized)
                unique.append(name)
        return unique

    @staticmethod
    def _split_custom_terms(value):
        """Split free-text avoid items into separately matchable phrases."""
        if not isinstance(value, str) or not value.strip():
            return []
        terms = re.split(r"[,;\n،]+|\band\b|\bor\b", value, flags=re.IGNORECASE)
        return list(dict.fromkeys(term.strip() for term in terms if term.strip()))

    @classmethod
    def _custom_term_patterns(cls, term):
        """Expand common allergen group names entered in free text."""
        normalized = cls._normalize_text(term)
        for group_name, patterns in CUSTOM_TERM_EXPANSIONS.items():
            if normalized == group_name or normalized.startswith(group_name + " "):
                return patterns
        return (term,)

    @classmethod
    def _get_recipe_restriction_matches(cls, recipe, preferences):
        """Return matched restrictions and ingredient names that triggered them."""
        names = cls._extract_ingredient_names(recipe)
        normalized_names = [cls._normalize_text(name) for name in names]
        matches = []

        selected_allergens = preferences.get("allergens", [])
        if not isinstance(selected_allergens, (list, tuple, set)):
            selected_allergens = []

        allergen_rules = []
        for allergen in selected_allergens:
            if allergen == "Other / not listed":
                continue
            terms = ALLERGEN_TERMS.get(allergen)
            if terms:
                allergen_rules.append((f"Allergy: {allergen}", terms))

        other_allergies = cls._split_custom_terms(
            preferences.get("other_allergies", "")
        )
        for term in other_allergies:
            allergen_rules.append((
                f"Allergy / intolerance: {term}",
                cls._custom_term_patterns(term),
            ))

        dietary = preferences.get("dietary_preferences", [])
        if not isinstance(dietary, (list, tuple, set)):
            dietary = []

        dietary_rules = []
        if "Vegetarian" in dietary:
            dietary_rules.extend([
                ("Vegetarian", MEAT_AND_POULTRY_TERMS),
                ("Vegetarian", FISH_AND_SEAFOOD_TERMS),
            ])
        if "Vegan" in dietary:
            dietary_rules.extend([
                ("Vegan", MEAT_AND_POULTRY_TERMS),
                ("Vegan", FISH_AND_SEAFOOD_TERMS),
                ("Vegan", DAIRY_TERMS),
                ("Vegan", EGG_TERMS),
                ("Vegan", ("honey", "gelatin", "gelatine", "beeswax", "collagen")),
            ])
        if "Pescatarian" in dietary:
            dietary_rules.append(("Pescatarian", MEAT_AND_POULTRY_TERMS))
        if "Gluten-free" in dietary:
            dietary_rules.append(("Gluten-free", GLUTEN_TERMS))
        if "Dairy-free" in dietary or "Lactose-free" in dietary:
            label = "Dairy-free" if "Dairy-free" in dietary else "Lactose-free"
            dietary_rules.append((label, DAIRY_TERMS))
        if "Avoid pork" in dietary or "Halal-friendly (verify meat sourcing)" in dietary:
            label = "Avoid pork" if "Avoid pork" in dietary else "Halal-friendly"
            dietary_rules.append((label, PORK_TERMS))
        if "Halal-friendly (verify meat sourcing)" in dietary:
            dietary_rules.append((
                "Halal-friendly (source not identified)",
                ("gelatin", "gelatine", "lard", "tallow", "collagen", "animal fat"),
            ))
        if "Avoid alcohol" in dietary or "Halal-friendly (verify meat sourcing)" in dietary:
            label = "Avoid alcohol" if "Avoid alcohol" in dietary else "Halal-friendly"
            dietary_rules.append((label, ALCOHOL_TERMS))

        custom_avoid_terms = cls._split_custom_terms(
            preferences.get("other_foods_to_avoid", "")
        )
        for term in custom_avoid_terms:
            dietary_rules.append((f"Avoid: {term}", cls._custom_term_patterns(term)))

        all_rules = [("allergen", label, terms) for label, terms in allergen_rules]
        all_rules.extend(("dietary", label, terms) for label, terms in dietary_rules)

        for rule_type, label, terms in all_rules:
            found = []
            for name, normalized_name in zip(names, normalized_names):
                if any(cls._contains_term(normalized_name, term) for term in terms):
                    found.append(name)
            if found:
                matches.append({
                    "type": rule_type,
                    "restriction": label,
                    "ingredients": list(dict.fromkeys(found)),
                })

        return names, matches

    @classmethod
    def _filter_candidates(cls, candidates, preferences):
        """Remove recipes that conflict with restrictions or cannot be screened."""
        if not isinstance(preferences, dict):
            raise TypeError("food_preferences must be a dictionary.")

        has_restrictions = any((
            bool(preferences.get("allergens")),
            bool(preferences.get("other_allergies")),
            bool(preferences.get("dietary_preferences")),
            bool(preferences.get("other_foods_to_avoid")),
        ))
        if not has_restrictions:
            return candidates, [], [], []

        eligible = []
        excluded = []
        warnings = []
        all_ingredient_names = []

        for candidate in candidates:
            recipe = candidate.get("recipe", {})
            names, matches = cls._get_recipe_restriction_matches(
                recipe if isinstance(recipe, dict) else {},
                preferences,
            )
            all_ingredient_names.extend(names)

            if not names:
                excluded.append({
                    "recipe_id": candidate.get("recipe_id"),
                    "recipe_name": candidate.get("recipe_name", "Unknown recipe"),
                    "reasons": [{
                        "type": "screening_unavailable",
                        "restriction": "Ingredient list unavailable",
                        "ingredients": [],
                    }],
                })
                continue

            if matches:
                excluded.append({
                    "recipe_id": candidate.get("recipe_id"),
                    "recipe_name": candidate.get("recipe_name", "Unknown recipe"),
                    "reasons": matches,
                })
            else:
                eligible.append(candidate)

        custom_terms = (
            cls._split_custom_terms(preferences.get("other_allergies", ""))
            + cls._split_custom_terms(preferences.get("other_foods_to_avoid", ""))
        )
        unmatched_terms = [
            term for term in custom_terms
            if not any(
                cls._contains_term(name, pattern)
                for name in all_ingredient_names
                for pattern in cls._custom_term_patterns(term)
            )
        ]
        if unmatched_terms:
            warnings.append(
                "These custom avoid terms did not exactly match any ingredient "
                "name in the retrieved recipes: " + ", ".join(unmatched_terms)
                + ". Check spelling and ingredient aliases manually."
            )

        if excluded:
            warnings.append(
                f"{len(excluded)} retrieved recipe(s) were excluded because "
                "they matched a selected restriction or did not contain enough "
                "ingredient detail to screen."
            )

        return eligible, excluded, warnings, all_ingredient_names

    @staticmethod
    def _assign_meals(selected_candidates, days, meals_per_day):
        """Assign selected recipes to daily meal slots."""
        weekly_plan = []
        candidate_index = 0

        for day_number in range(1, days + 1):
            daily_meals = []
            for meal_number in range(1, meals_per_day + 1):
                if candidate_index >= len(selected_candidates):
                    break
                candidate = selected_candidates[candidate_index]
                daily_meals.append({"meal_number": meal_number, **candidate})
                candidate_index += 1
            weekly_plan.append({"day": day_number, "meals": daily_meals})

        return weekly_plan

    
    def _validate_plan_request(
        self,
        days,
        meals_per_day,
        expiry_window_days,
        query,
        top_k,
        food_preferences,
    ):
        """Validate inputs shared by retrieval and finalization."""
        self._validate_positive_integer(days, "days")
        self._validate_positive_integer(meals_per_day, "meals_per_day")

        if (
            not isinstance(expiry_window_days, int)
            or isinstance(expiry_window_days, bool)
            or expiry_window_days < 0
        ):
            raise ValueError(
                "expiry_window_days must be a non-negative integer."
            )

        if not isinstance(query, str) or not query.strip():
            raise ValueError("query must be a non-empty string.")

        preferences = food_preferences or {}

        if not isinstance(preferences, dict):
            raise TypeError("food_preferences must be a dictionary.")

        if preferences.get("allergy_status") == "I'm not sure":
            raise ValueError(
                "You indicated that you may have an allergy but are unsure "
                "which one. Please clarify the allergy before using this "
                "meal plan for allergy-sensitive eating."
            )

        selected_allergens = preferences.get("allergens", [])
        if not isinstance(selected_allergens, (list, tuple, set)):
            selected_allergens = []

        if (
            "Other / not listed" in selected_allergens
            and not str(preferences.get("other_allergies", "")).strip()
        ):
            raise ValueError(
                "You selected 'Other / not listed'. Please describe the "
                "allergy or intolerance so the planner can screen for it."
            )

        if top_k is None:
            top_k = max(20, days * meals_per_day)
        else:
            self._validate_positive_integer(top_k, "top_k")

        return preferences, top_k

    def retrieve_candidates(
        self,
        days=7,
        meals_per_day=1,
        expiry_window_days=3,
        query="Lebanese recipes using available ingredients",
        top_k=50,
        food_preferences=None,
    ):
        """
        Retrieve and screen Lebanese recipes without generating a meal plan
        or grocery list.

        Returns all eligible candidates in retrieval ranking order.
        """
        preferences, top_k = self._validate_plan_request(
            days=days,
            meals_per_day=meals_per_day,
            expiry_window_days=expiry_window_days,
            query=query,
            top_k=top_k,
            food_preferences=food_preferences,
        )

        inventory_context = self._get_inventory_context(
            expiry_window_days
        )

        search_results = self.recipe_retriever.search(
            query=query.strip(),
            top_k=top_k,
            ingredient_ids=inventory_context["inventory_ids"],
            expiring_ids=inventory_context["expiring_ids"],
        )

        candidates = self._prepare_candidates(search_results)

        (
            eligible_candidates,
            excluded_candidates,
            filter_warnings,
            _,
        ) = self._filter_candidates(candidates, preferences)

        # Keep the original retrieval order.
        # Do not randomly select recipes at this stage.
        return {
            "candidates": candidates,
            "eligible_candidates": eligible_candidates,
            "excluded_recipes": excluded_candidates,
            "filter_warnings": filter_warnings,
            "inventory_context": inventory_context,
            "food_preferences": preferences,
            "settings": {
                "days": days,
                "meals_per_day": meals_per_day,
                "expiry_window_days": expiry_window_days,
                "query": query,
                "top_k": top_k,
            },
        }

    def finalize_plan(
        self,
        retrieval_result,
        selected_recipe_ids,
    ):
        """
        Generate the weekly plan and grocery list from user-selected recipes.

        Only candidates returned by retrieve_candidates() can be selected.
        """
        if not isinstance(retrieval_result, dict):
            raise TypeError("retrieval_result must be a dictionary.")

        eligible_candidates = retrieval_result.get(
            "eligible_candidates", []
        )

        if not isinstance(selected_recipe_ids, (list, tuple)):
            raise TypeError("selected_recipe_ids must be a list or tuple.")

        if len(selected_recipe_ids) != len(set(selected_recipe_ids)):
            raise ValueError("A recipe cannot be selected more than once.")

        eligible_by_id = {
            candidate["recipe_id"]: candidate
            for candidate in eligible_candidates
        }

        invalid_ids = [
            recipe_id
            for recipe_id in selected_recipe_ids
            if recipe_id not in eligible_by_id
        ]

        if invalid_ids:
            raise ValueError(
                "One or more selected recipes are unavailable or were "
                "excluded by the food preference filters: "
                + ", ".join(str(item) for item in invalid_ids)
            )

        # Preserve the order chosen by the user.
        selected_candidates = [
            eligible_by_id[recipe_id]
            for recipe_id in selected_recipe_ids
        ]

        settings = retrieval_result["settings"]
        preferences = retrieval_result["food_preferences"]
        inventory_context = retrieval_result["inventory_context"]

        days = settings["days"]
        meals_per_day = settings["meals_per_day"]
        total_meals = days * meals_per_day

        if len(selected_candidates) > total_meals:
            raise ValueError(
                f"You selected {len(selected_candidates)} recipes, but "
                f"the plan has only {total_meals} meal slots."
            )

        weekly_plan = self._assign_meals(
            selected_candidates,
            days,
            meals_per_day,
        )

        selected_recipes = [
            candidate["recipe"]
            for candidate in selected_candidates
        ]

        warnings = list(
            retrieval_result.get("filter_warnings", [])
        )

        selected_dietary_preferences = preferences.get(
            "dietary_preferences", []
        )

        if not isinstance(
            selected_dietary_preferences,
            (list, tuple, set),
        ):
            selected_dietary_preferences = []

        if (
            "Halal-friendly (verify meat sourcing)"
            in selected_dietary_preferences
        ):
            selected_ingredient_names = [
                name
                for candidate in selected_candidates
                for name in self._extract_ingredient_names(
                    candidate["recipe"]
                )
            ]

            if any(
                self._contains_term(name, term)
                for name in selected_ingredient_names
                for term in MEAT_AND_POULTRY_TERMS
            ):
                warnings.append(
                    "Halal-friendly screening removes listed pork and "
                    "alcohol ingredients, but meat sourcing, slaughter "
                    "certification, shared equipment, and preparation "
                    "are not verified. Check these details with the supplier."
                )

        # Grocery generation happens only after the user finalizes selection.
        grocery_result = self.grocery_generator.generate(
            recipes=selected_recipes,
            inventory_details=inventory_context["inventory_details"],
        )

        selected_count = len(selected_candidates)

        summary = {
            "requested_days": days,
            "requested_meals": total_meals,
            "planned_meals": selected_count,
            "unfilled_meals": total_meals - selected_count,
            "unique_recipes": selected_count,
            "retrieved_recipes": len(
                retrieval_result.get("candidates", [])
            ),
            "eligible_recipes": len(eligible_candidates),
            "excluded_recipes": len(
                retrieval_result.get("excluded_recipes", [])
            ),
            "expiring_ingredients": len(
                inventory_context["expiring_ingredients"]
            ),
            "shopping_items": grocery_result["summary"]["shopping_items"],
            "items_to_review": grocery_result["summary"]["items_to_review"],
        }

        if selected_count < total_meals:
            warnings.append(
                f"You selected {selected_count} recipes for "
                f"{total_meals} available meal slots. "
                f"{total_meals - selected_count} meal slot(s) remain unfilled."
            )

        if not selected_candidates:
            warnings.append(
                "No recipes were selected for this meal plan."
            )

        has_screening_preferences = any((
            bool(preferences.get("allergens")),
            bool(preferences.get("other_allergies")),
            bool(preferences.get("dietary_preferences")),
            bool(preferences.get("other_foods_to_avoid")),
        ))

        if has_screening_preferences:
            warnings.append(
                "Preference screening checks only the ingredient names "
                "stored in the recipe database. It cannot identify "
                "undeclared ingredients, substitutions, or changes made "
                "during preparation. Review each recipe and product label "
                "before cooking."
            )

        if (
            preferences.get("allergens")
            or preferences.get("other_allergies")
        ):
            warnings.append(
                "This ingredient-list screen is not an allergy-safety "
                "guarantee. It cannot detect cross-contact or manufacturing "
                "contamination. For a food allergy, verify ingredients and "
                "preparation conditions with the responsible person or supplier."
            )

        return {
            "weekly_plan": weekly_plan,
            "selected_recipes": selected_recipes,
            "recipe_details": selected_candidates,
            "excluded_recipes": retrieval_result.get(
                "excluded_recipes", []
            ),
            "applied_food_preferences": preferences,
            "grocery": grocery_result,
            "expiring_ingredients": inventory_context[
                "expiring_ingredients"
            ],
            "summary": summary,
            "warnings": warnings,
        }

    def generate_plan(
        self,
        days=7,
        meals_per_day=1,
        expiry_window_days=3,
        query="Lebanese recipes using available ingredients",
        top_k=None,
        food_preferences=None,
    ):
        """
        Backward-compatible plan generation.

        Selects the highest-ranked eligible recipes automatically.
        The Streamlit interface will use retrieve_candidates() and
        finalize_plan() to allow manual recipe selection.
        """
        retrieval_result = self.retrieve_candidates(
            days=days,
            meals_per_day=meals_per_day,
            expiry_window_days=expiry_window_days,
            query=query,
            top_k=top_k,
            food_preferences=food_preferences,
        )

        total_meals = days * meals_per_day

        selected_recipe_ids = [
            candidate["recipe_id"]
            for candidate in retrieval_result["eligible_candidates"][
                :total_meals
            ]
        ]

        return self.finalize_plan(
            retrieval_result=retrieval_result,
            selected_recipe_ids=selected_recipe_ids,
        )
