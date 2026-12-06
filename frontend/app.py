
import base64
import logging
import re
import sys
from datetime import date
from html import escape
from io import BytesIO
from pathlib import Path

import streamlit as st

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    PageBreak,
    HRFlowable,
)

logger = logging.getLogger(__name__)

# ============================================================
# PROJECT PATH
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# ============================================================
# PROJECT IMPORTS
# ============================================================

from src.rag.recipe_retriever import RecipeRetriever
from src.rag.recipe_index_manager import RecipeIndexManager
from src.planner.weekly_meal_planner import WeeklyMealPlanner
from src.vision.detection_inventory_service import DetectionInventoryService

# ============================================================
# PAGE CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="Lebanese Meal & Grocery Planner",
    page_icon="🍽️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ============================================================
# SESSION STATE
# ============================================================

def initialize_state():
    defaults = {
        "inventory": [],
        "input_method": None,
        "inventory_confirmed": False,
        "detection_result": None,
        "detection_saved": False,
        "detection_service": None,
        "last_detection_error": None,
        "detection_session_id": 0,
        "recipe_retriever": None,
        "weekly_meal_planner": None,
        "meal_plan_result": None,
        "grocery_result": None,
        "service_error": None,
        "index_load_info": None,
        "food_preferences_confirmed": False,
        "food_preferences_profile": {},
    }

    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


initialize_state()


def sync_inventory_from_manager():
    """Synchronize the UI inventory with InventoryManager."""

    service = st.session_state.detection_service

    if service is not None:
        st.session_state.inventory = (
            service.inventory_manager.get_inventory_details()
        )


def render_zoomable_image(image, caption):
    """Render an annotated PIL image with built-in zoom and pan controls."""

    image_buffer = BytesIO()
    image.convert("RGB").save(image_buffer, format="PNG")
    encoded_image = base64.b64encode(
        image_buffer.getvalue()
    ).decode("ascii")
    safe_caption = escape(str(caption))

    component_html = f"""    <!DOCTYPE html>
    <html>
      <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <style>
          * {{ box-sizing: border-box; }}
          body {{ margin: 0; font-family: Arial, sans-serif; color: #29352d; }}
          .zoom-shell {{ width: 100%; }}
          .toolbar {{
            display: flex; align-items: center; justify-content: center;
            gap: 8px; padding: 7px 8px; background: #eef1e8;
            border: 1px solid #dfe6d8; border-bottom: 0;
            border-radius: 12px 12px 0 0;
          }}
          .toolbar button {{
            min-width: 38px; padding: 6px 10px; border: 1px solid #cbd6c8;
            border-radius: 8px; background: #fffefa; color: #344b39;
            font-size: 15px; font-weight: 700; cursor: pointer;
          }}
          .toolbar button:hover {{ background: #e2eadf; }}
          #zoom-level {{ min-width: 52px; text-align: center; font-size: 12px; }}
          .viewer {{
            height: 430px; width: 100%; overflow: hidden; position: relative;
            display: flex; align-items: center; justify-content: center;
            background: #202620; border: 1px solid #dfe6d8;
            border-radius: 0 0 12px 12px; touch-action: none;
          }}
          #annotated-photo {{
            display: block; max-width: 100%; max-height: 100%;
            width: auto; height: auto; object-fit: contain;
            transform-origin: center center; user-select: none;
            -webkit-user-drag: none; pointer-events: none;
          }}
          .hint {{ margin: 5px 2px 0; color: #788078; font-size: 11px; text-align: center; }}
        </style>
      </head>
      <body>
        <div class="zoom-shell">
          <div class="toolbar">
            <button type="button" id="zoom-out" aria-label="Zoom out">−</button>
            <span id="zoom-level">100%</span>
            <button type="button" id="zoom-in" aria-label="Zoom in">+</button>
            <button type="button" id="zoom-reset">Reset</button>
          </div>
          <div class="viewer" id="image-viewer">
            <img id="annotated-photo" src="data:image/png;base64,{encoded_image}"
                 alt="{safe_caption}">
          </div>
          <p class="hint">Use + / − or your mouse wheel to zoom. Drag the image to inspect details.</p>
        </div>
        <script>
          (() => {{
            const viewer = document.getElementById("image-viewer");
            const photo = document.getElementById("annotated-photo");
            const level = document.getElementById("zoom-level");
            let scale = 1;
            let offsetX = 0;
            let offsetY = 0;
            let dragging = false;
            let lastX = 0;
            let lastY = 0;

            function updateView() {{
              photo.style.transform = `translate(${{offsetX}}px, ${{offsetY}}px) scale(${{scale}})`;
              level.textContent = `${{Math.round(scale * 100)}}%`;
              viewer.style.cursor = scale > 1 ? (dragging ? "grabbing" : "grab") : "default";
            }}

            function changeZoom(amount) {{
              const nextScale = Math.max(1, Math.min(5, scale + amount));
              if (nextScale === 1) {{
                offsetX = 0;
                offsetY = 0;
              }}
              scale = nextScale;
              updateView();
            }}

            document.getElementById("zoom-in").addEventListener("click", () => changeZoom(0.25));
            document.getElementById("zoom-out").addEventListener("click", () => changeZoom(-0.25));
            document.getElementById("zoom-reset").addEventListener("click", () => {{
              scale = 1; offsetX = 0; offsetY = 0; updateView();
            }});

            viewer.addEventListener("wheel", (event) => {{
              event.preventDefault();
              changeZoom(event.deltaY < 0 ? 0.2 : -0.2);
            }}, {{ passive: false }});

            viewer.addEventListener("pointerdown", (event) => {{
              if (scale <= 1) return;
              dragging = true;
              lastX = event.clientX;
              lastY = event.clientY;
              viewer.setPointerCapture(event.pointerId);
              updateView();
            }});

            viewer.addEventListener("pointermove", (event) => {{
              if (!dragging) return;
              offsetX += event.clientX - lastX;
              offsetY += event.clientY - lastY;
              lastX = event.clientX;
              lastY = event.clientY;
              updateView();
            }});

            function stopDragging() {{ dragging = false; updateView(); }}
            viewer.addEventListener("pointerup", stopDragging);
            viewer.addEventListener("pointercancel", stopDragging);
            photo.addEventListener("load", updateView);
            updateView();
          }})();
        </script>
      </body>
    </html>
    """

    st.components.v1.html(
        component_html,
        height=515,
        scrolling=False,
    )


def initialize_services():
    """Initialize inventory, recipe retrieval, and meal planning."""

    if st.session_state.detection_service is None:
        st.session_state.detection_service = DetectionInventoryService()

    if st.session_state.recipe_retriever is None:
        retriever = RecipeRetriever()
        index_manager = RecipeIndexManager()

        load_info = index_manager.load(retriever)

        invalid_documents = [
            doc
            for doc in retriever.documents
            if not isinstance(
                doc.get("metadata", {}).get("recipe"),
                dict,
            )
        ]

        if invalid_documents:
            raise ValueError(
                "The saved recipe index does not contain the original "
                "recipe dictionaries in metadata['recipe']. "
                "Rebuild and save the recipe index using the current "
                "RecipeDocumentBuilder."
            )

        st.session_state.recipe_retriever = retriever
        st.session_state.index_load_info = load_info

    if st.session_state.weekly_meal_planner is None:
        st.session_state.weekly_meal_planner = WeeklyMealPlanner(
            recipe_retriever=st.session_state.recipe_retriever,
            inventory_manager=(
                st.session_state.detection_service.inventory_manager
            ),
        )


try:
    initialize_services()

except Exception as exc:
    logger.exception(
        "Failed to initialize recipe-planning services."
    )

    st.session_state.service_error = (
        f"{type(exc).__name__}: {exc}"
    )


# ============================================================
# MANUAL INGREDIENT PARSING
# ============================================================

MANUAL_UNIT_OPTIONS = [
    "Select unit",
    "piece",
    "mg",
    "g",
    "kg",
    "ml",
    "L",
    "tsp",
    "tbsp",
    "cup",
    "bunch",
    "clove",
    "can",
    "pack",
]

_MANUAL_QUANTITY_PATTERN = re.compile(
    r"^\s*"
    r"(?P<quantity>\d+(?:\.\d+)?|\d+\s*/\s*\d+)"
    r"\s*"
    r"(?P<unit>"
    r"kilograms?|kilogrammes?|kilos?|kgs?|kg|"
    r"milligrams?|milligrammes?|mgs?|mg|"
    r"grams?|grammes?|g|"
    r"milliliters?|millilitres?|ml|"
    r"liters?|litres?|l|"
    r"teaspoons?|tsps?|tsp|"
    r"tablespoons?|tbsps?|tbsp|"
    r"cups?|"
    r"كيلوغرام(?:ات)?|كيلوجرام(?:ات)?|كيلو|كغ|"
    r"مليغرام(?:ات)?|ملغ|"
    r"غرام(?:ات)?|جرام(?:ات)?|غ|"
    r"ملليلتر(?:ات)?|مل|"
    r"لتر(?:ات)?|ل|"
    r"ملعقة\s+صغيرة|ملعقة\s+كبيرة|كوب(?:ات)?"
    r")"
    r"(?=\s|$)"
    r"\s*"
    r"(?:(?:of|de|du|des|d['’]|من)\s*)?"
    r"(?P<ingredient>.+?)\s*$",
    flags=re.IGNORECASE,
)

_MANUAL_UNIT_ALIASES = {
    "kg": "kg", "kgs": "kg", "kilo": "kg", "kilos": "kg",
    "kilogram": "kg", "kilograms": "kg", "kilogramme": "kg",
    "kilogrammes": "kg", "كيلو": "kg", "كغ": "kg",
    "كيلوغرام": "kg", "كيلوغرامات": "kg", "كيلوجرام": "kg",
    "كيلوجرامات": "kg",
    "g": "g", "gram": "g", "grams": "g", "gramme": "g",
    "grammes": "g", "غ": "g", "غرام": "g", "غرامات": "g",
    "جرام": "g", "جرامات": "g",
    "mg": "mg", "mgs": "mg", "milligram": "mg",
    "milligrams": "mg", "milligramme": "mg",
    "milligrammes": "mg", "ملغ": "mg", "مليغرام": "mg",
    "مليغرامات": "mg",
    "ml": "ml", "milliliter": "ml", "milliliters": "ml",
    "millilitre": "ml", "millilitres": "ml", "مل": "ml",
    "ملليلتر": "ml", "ملليلترات": "ml",
    "l": "L", "liter": "L", "liters": "L", "litre": "L",
    "litres": "L", "ل": "L", "لتر": "L", "لترات": "L",
    "tsp": "tsp", "tsps": "tsp", "teaspoon": "tsp",
    "teaspoons": "tsp", "ملعقة صغيرة": "tsp",
    "tbsp": "tbsp", "tbsps": "tbsp", "tablespoon": "tbsp",
    "tablespoons": "tbsp", "ملعقة كبيرة": "tbsp",
    "cup": "cup", "cups": "cup", "كوب": "cup", "كوبات": "cup",
}


def parse_manual_ingredient_entry(value):
    """Parse entries such as '1 kg of beef meat' into name, amount and unit.

    Plain ingredient names remain valid; their quantity and unit are entered
    with the corresponding Streamlit controls.
    """
    raw_value = str(value).strip()
    if not raw_value:
        return {
            "raw": raw_value,
            "ingredient": "",
            "quantity": None,
            "unit": None,
        }

    match = _MANUAL_QUANTITY_PATTERN.match(raw_value)
    if not match:
        return {
            "raw": raw_value,
            "ingredient": raw_value,
            "quantity": None,
            "unit": None,
        }

    ingredient = match.group("ingredient").strip(" \t,;،")
    quantity_text = match.group("quantity").replace(" ", "")
    unit_text = re.sub(r"\s+", " ", match.group("unit").casefold()).strip()
    unit = _MANUAL_UNIT_ALIASES.get(unit_text)

    if not ingredient or unit is None:
        return {
            "raw": raw_value,
            "ingredient": raw_value,
            "quantity": None,
            "unit": None,
        }

    if "/" in quantity_text:
        numerator, denominator = quantity_text.split("/", 1)
        denominator_value = float(denominator)
        quantity = (
            float(numerator) / denominator_value
            if denominator_value
            else 0.0
        )
    else:
        quantity = float(quantity_text)

    # 'Beef meat' is a common redundant phrasing. Use the canonical
    # ingredient label already used by the project's ingredient database.
    simple_meat_names = {
        "beef", "lamb", "chicken", "turkey", "pork", "goat"
    }
    folded_ingredient = ingredient.casefold()
    if folded_ingredient.endswith(" meat"):
        possible_name = ingredient[:-5].strip()
        if possible_name.casefold() in simple_meat_names:
            ingredient = possible_name

    return {
        "raw": raw_value,
        "ingredient": ingredient,
        "quantity": quantity,
        "unit": unit,
    }


# ============================================================
# INVENTORY MANAGEMENT
# ============================================================

def reset_inventory():
    """Clear inventory and generated results."""

    service = st.session_state.detection_service

    if service is not None:
        service.inventory_manager.clear_inventory()

    st.session_state.inventory = []
    st.session_state.input_method = None
    st.session_state.inventory_confirmed = False
    st.session_state.detection_result = None
    st.session_state.detection_saved = False
    st.session_state.last_detection_error = None
    st.session_state.meal_plan_result = None
    st.session_state.grocery_result = None

    st.session_state.detection_session_id += 1


# ============================================================
# GROCERY LIST RENDERING
# ============================================================

def render_grocery_value(value):
    """Render grocery results returned as dictionaries or lists."""

    if isinstance(value, dict):

        for key, item in value.items():
            st.markdown(
                f"**{str(key).replace('_', ' ').title()}**"
            )
            render_grocery_value(item)

    elif isinstance(value, list):

        if not value:
            st.caption("None")

        for item in value:

            if isinstance(item, dict):

                name = (
                    item.get("canonical_name")
                    or item.get("ingredient")
                    or item.get("name")
                    or item.get("ingredient_name")
                )

                if name:

                    quantity = item.get(
                        "missing_quantity",
                        item.get("quantity"),
                    )

                    unit = item.get("unit", "")

                    suffix = (
                        f" — {quantity} {unit}".strip()
                        if quantity is not None
                        else ""
                    )

                    st.write(f"- {name}{suffix}")

                    other_fields = {
                        key: val
                        for key, val in item.items()
                        if key not in {
                            "canonical_name",
                            "ingredient",
                            "name",
                            "ingredient_name",
                            "missing_quantity",
                            "quantity",
                            "unit",
                        }
                    }

                    if other_fields:
                        with st.expander(f"Details: {name}"):
                            st.json(other_fields)

                else:
                    st.json(item)

            else:
                st.write(f"- {item}")

    else:
        st.write(value)


# ============================================================
# PDF GENERATION HELPERS
# ============================================================

def pdf_safe_text(value):
    """Convert values into safe printable PDF text."""

    if value is None:
        return ""

    if isinstance(value, (dict, list)):
        return escape(str(value))

    return escape(str(value)).replace("\n", "<br/>")


def add_pdf_value(story, value, styles):
    """Render nested ingredient, instruction, or grocery data."""

    if isinstance(value, dict):

        for key, item in value.items():

            title = str(key).replace("_", " ").title()

            story.append(
                Paragraph(
                    pdf_safe_text(title),
                    styles["Heading3"],
                )
            )

            add_pdf_value(story, item, styles)

    elif isinstance(value, list):

        if not value:
            story.append(
                Paragraph("None", styles["Normal"])
            )
            return

        for item in value:

            if isinstance(item, dict):

                name = (
                    item.get("canonical_name")
                    or item.get("ingredient")
                    or item.get("name")
                    or item.get("ingredient_name")
                )

                if name:

                    quantity = item.get(
                        "missing_quantity",
                        item.get("quantity"),
                    )

                    unit = item.get("unit", "")

                    suffix = (
                        f" — {quantity} {unit}".strip()
                        if quantity is not None
                        else ""
                    )

                    story.append(
                        Paragraph(
                            f"• {pdf_safe_text(name)}"
                            f"{pdf_safe_text(suffix)}",
                            styles["Normal"],
                        )
                    )

                else:

                    for key, val in item.items():
                        story.append(
                            Paragraph(
                                f"<b>{pdf_safe_text(key)}:</b> "
                                f"{pdf_safe_text(val)}",
                                styles["Normal"],
                            )
                        )

                story.append(Spacer(1, 4))

            else:

                story.append(
                    Paragraph(
                        f"• {pdf_safe_text(item)}",
                        styles["Normal"],
                    )
                )

    else:

        story.append(
            Paragraph(
                pdf_safe_text(value),
                styles["Normal"],
            )
        )


def build_meal_plan_pdf(result, grocery_result=None):
    """Generate a downloadable PDF containing the weekly meal plan."""

    buffer = BytesIO()

    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=1.8 * cm,
        leftMargin=1.8 * cm,
        topMargin=1.8 * cm,
        bottomMargin=1.8 * cm,
        title="Lebanese Weekly Meal Plan",
        author="Lebanese Meal & Grocery Planner",
    )

    styles = getSampleStyleSheet()

    styles.add(
        ParagraphStyle(
            name="MainTitle",
            parent=styles["Title"],
            fontSize=21,
            leading=26,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#245B45"),
            spaceAfter=12,
        )
    )

    styles.add(
        ParagraphStyle(
            name="DayHeading",
            parent=styles["Heading2"],
            fontSize=15,
            textColor=colors.HexColor("#245B45"),
            spaceBefore=12,
            spaceAfter=8,
        )
    )

    styles.add(
        ParagraphStyle(
            name="RecipeHeading",
            parent=styles["Heading3"],
            fontSize=12,
            textColor=colors.HexColor("#333333"),
            spaceBefore=8,
            spaceAfter=4,
        )
    )

    story = []

    # TITLE

    story.append(
        Paragraph(
            "Lebanese Weekly Meal Plan",
            styles["MainTitle"],
        )
    )

    story.append(
        Paragraph(
            "Your personalized meal plan and grocery list",
            styles["Normal"],
        )
    )

    story.append(Spacer(1, 12))

    # SUMMARY

    summary = result.get("summary", {})

    story.append(
        Paragraph(
            "Meal Plan Summary",
            styles["Heading2"],
        )
    )

    summary_items = [
        ("Planned meals", summary.get("planned_meals", 0)),
        (
            "Expiring ingredients",
            summary.get("expiring_ingredients", 0),
        ),
        (
            "Missing grocery items",
            summary.get("shopping_items", 0),
        ),
    ]

    for label, value in summary_items:
        story.append(
            Paragraph(
                f"<b>{label}:</b> {pdf_safe_text(value)}",
                styles["Normal"],
            )
        )

    story.append(Spacer(1, 12))

    story.append(
        HRFlowable(
            width="100%",
            color=colors.grey,
        )
    )

    # WEEKLY MEAL PLAN

    story.append(
        Paragraph(
            "Your Weekly Meals",
            styles["Heading1"],
        )
    )

    for day_plan in result.get("weekly_plan", []):

        day_number = day_plan.get("day", "?")

        story.append(
            Paragraph(
                f"Day {pdf_safe_text(day_number)}",
                styles["DayHeading"],
            )
        )

        meals = day_plan.get("meals", [])

        if not meals:
            story.append(
                Paragraph(
                    "No recipe available for this day.",
                    styles["Normal"],
                )
            )
            continue

        for meal in meals:

            recipe_name = meal.get(
                "recipe_name",
                "Unnamed recipe",
            )

            story.append(
                Paragraph(
                    pdf_safe_text(recipe_name),
                    styles["RecipeHeading"],
                )
            )

            coverage = meal.get("ingredient_coverage", 0)

            if isinstance(coverage, (int, float)):
                story.append(
                    Paragraph(
                        f"Ingredient coverage: {coverage:.0%}",
                        styles["Normal"],
                    )
                )

            recipe = meal.get("recipe", {})

            if isinstance(recipe, dict):

                description = (
                    recipe.get("description")
                    or recipe.get("description_en")
                )

                if description:
                    story.append(Spacer(1, 4))

                    story.append(
                        Paragraph(
                            pdf_safe_text(description),
                            styles["Normal"],
                        )
                    )

                ingredients = recipe.get(
                    "ingredients",
                    recipe.get("ingredients_detailed", []),
                )

                if ingredients:
                    story.append(
                        Paragraph(
                            "Ingredients",
                            styles["Heading4"],
                        )
                    )

                    add_pdf_value(
                        story,
                        ingredients,
                        styles,
                    )

                instructions = (
                    recipe.get("instructions")
                    or recipe.get("preparation")
                    or recipe.get("steps")
                )

                if instructions:
                    story.append(
                        Paragraph(
                            "Preparation",
                            styles["Heading4"],
                        )
                    )

                    add_pdf_value(
                        story,
                        instructions,
                        styles,
                    )

            story.append(Spacer(1, 10))

        story.append(
            HRFlowable(
                width="100%",
                color=colors.lightgrey,
            )
        )

    # GROCERY LIST

    story.append(PageBreak())

    story.append(
        Paragraph(
            "Grocery Shopping List",
            styles["Heading1"],
        )
    )

    if grocery_result:

        grocery_summary = grocery_result.get("summary", {})

        story.append(
            Paragraph(
                f"Shopping items: "
                f"{pdf_safe_text(grocery_summary.get('shopping_items', 0))}",
                styles["Normal"],
            )
        )

        story.append(
            Paragraph(
                f"Items to review: "
                f"{pdf_safe_text(grocery_summary.get('items_to_review', 0))}",
                styles["Normal"],
            )
        )

        story.append(Spacer(1, 10))

        grocery_items = {
            key: value
            for key, value in grocery_result.items()
            if key != "summary"
        }

        if grocery_items:
            add_pdf_value(
                story,
                grocery_items,
                styles,
            )
        else:
            story.append(
                Paragraph(
                    "No missing ingredients.",
                    styles["Normal"],
                )
            )

    else:
        story.append(
            Paragraph(
                "No grocery list was generated.",
                styles["Normal"],
            )
        )

    document.build(story)

    buffer.seek(0)

    return buffer.getvalue()


# ============================================================
# MEAL PLAN GENERATION
# ============================================================

def generate_meal_plan(
    days=7,
    meals_per_day=1,
    expiry_window_days=3,
):
    """Run the weekly planner and retain both outputs."""

    if st.session_state.service_error:
        raise RuntimeError(st.session_state.service_error)

    if st.session_state.weekly_meal_planner is None:
        raise RuntimeError(
            "The weekly meal planner is not initialized."
        )

    preferences = st.session_state.food_preferences_profile or {}

    sync_inventory_from_manager()

    if not st.session_state.inventory:
        raise ValueError(
            "Your inventory is empty. Add ingredients first."
        )

    result = st.session_state.weekly_meal_planner.generate_plan(
        days=days,
        meals_per_day=meals_per_day,
        expiry_window_days=expiry_window_days,
        top_k=max(days * meals_per_day * 3, 50),
        food_preferences=preferences,
    )

    st.session_state.meal_plan_result = result
    st.session_state.grocery_result = result.get("grocery")

    return result


# ============================================================
# CUSTOM CSS AND APPLICATION HEADER
# ============================================================

st.markdown(
    """
    <style>
      :root {
        --sage: #718a70;
        --sage-dark: #3f6049;
        --olive: #59634a;
        --cream: #f7f6ef;
        --surface: #fffefa;
        --ink: #29352d;
        --muted: #788078;
        --line: #e5e8de;
      }
      .stApp { background: var(--cream); color: var(--ink); }
      [data-testid="stHeader"] { background: rgba(247,246,239,.88); }
      [data-testid="stSidebar"] {
        background: #eef1e8;
        border-right: 1px solid var(--line);
      }
      [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p {
        color: #526052;
      }
      .block-container { padding-top: 2rem; padding-bottom: 3rem; max-width: 1440px; }
      h1, h2, h3 { color: var(--ink); letter-spacing: -.025em; }
      h1 { font-weight: 750; }
      h2, h3 { font-weight: 680; }
      .app-eyebrow {
        color: var(--sage-dark); text-transform: uppercase; letter-spacing: .13em;
        font-size: .73rem; font-weight: 800; margin-bottom: .35rem;
      }
      .app-title { font-size: clamp(2rem, 3vw, 2.8rem); line-height: 1.12;
        font-weight: 800; color: #344b39; margin: 0; }
      .app-subtitle { color: var(--muted); font-size: 1rem; margin-top: .65rem; }
      .hero-panel {
        background: linear-gradient(125deg, #e9eee2 0%, #f8f5e9 100%);
        border: 1px solid #dfe6d8; border-radius: 22px; padding: 1.7rem 1.8rem;
        margin: .7rem 0 1.4rem 0;
      }
      .hero-kicker { color: #5a765d; font-size: .78rem; font-weight: 800;
        text-transform: uppercase; letter-spacing: .12em; }
      .hero-heading { color: #304936; font-size: clamp(1.65rem, 2.7vw, 2.35rem);
        font-weight: 800; line-height: 1.12; margin: .45rem 0 .6rem; }
      .hero-copy { color: #657366; font-size: 1rem; max-width: 720px; }
      .feature-card {
        background: var(--surface); border: 1px solid var(--line);
        border-radius: 18px; padding: 1.15rem 1.2rem; min-height: 150px;
        box-shadow: 0 3px 14px rgba(43,61,43,.035);
      }
      .feature-icon { font-size: 1.55rem; margin-bottom: .45rem; }
      .feature-title { color: #3e5943; font-size: 1.05rem; font-weight: 750; margin-bottom: .3rem; }
      .feature-copy { color: var(--muted); font-size: .9rem; line-height: 1.5; }
      .section-label { color: #657a62; text-transform: uppercase; font-size: .75rem;
        font-weight: 800; letter-spacing: .12em; margin-bottom: .35rem; }
      div.stButton > button, div.stDownloadButton > button {
        border-radius: 11px; min-height: 2.75rem; font-weight: 700;
        border: 1px solid #dce3d7; transition: all .15s ease;
      }
      div.stButton > button[kind="primary"], div.stDownloadButton > button[kind="primary"] {
        background: #526f55; border-color: #526f55; color: white;
      }
      div.stButton > button:hover, div.stDownloadButton > button:hover {
        border-color: #789276; color: #344b39;
      }
      [data-testid="stMetric"] {
        background: var(--surface); border: 1px solid var(--line);
        padding: 1rem 1.1rem; border-radius: 15px;
      }
      [data-testid="stMetricLabel"] { color: #758075; }
      [data-testid="stMetricValue"] { color: #405d45; font-weight: 750; }
      [data-testid="stTabs"] button { font-weight: 700; }
      [data-testid="stExpander"] { border: 1px solid var(--line); border-radius: 13px; }
      [data-testid="stFileUploader"] section { background: #fbfcf8; border-radius: 14px; }
      .inventory-item {
        background: var(--surface); border: 1px solid var(--line);
        border-radius: 14px; padding: .85rem 1rem; margin-bottom: .55rem;
      }
      .inventory-name { color: #3d5942; font-weight: 750; }
      .inventory-meta { color: #788078; font-size: .86rem; margin-top: .18rem; }
      .sidebar-brand { color: #3e5943; font-size: 1.15rem; font-weight: 850; }
      .sidebar-note { color: #788078; font-size: .82rem; line-height: 1.5; }
      hr { border-color: var(--line) !important; }
      @media (max-width: 700px) {
        .block-container { padding-top: 1.1rem; }
        .hero-panel { padding: 1.2rem; border-radius: 16px; }
      }
    </style>
    """,
    unsafe_allow_html=True,
)

st.markdown(
    '<div class="app-eyebrow">Your kitchen, thoughtfully planned</div>'
    '<div class="app-title">Lebanese Meal &amp; Grocery Planner</div>'
    '<div class="app-subtitle">Make the most of what you have. Discover Lebanese meals. Waste less.</div>',
    unsafe_allow_html=True,
)
st.divider()


# ============================================================
# SIDEBAR NAVIGATION
# ============================================================

st.sidebar.markdown(
    '<div class="sidebar-brand">🍃 Kitchen Planner</div>'
    '<div class="sidebar-note">A smarter way to plan Lebanese meals and manage your kitchen.</div>',
    unsafe_allow_html=True,
)
st.sidebar.divider()

page = st.sidebar.radio(
    "WORKSPACE",
    ["Home", "My Inventory", "Meal Planner", "Grocery List"],
    label_visibility="visible",
    key="main_navigation",
)


st.sidebar.divider()
st.sidebar.caption("YOUR PLANNING SPACE")
st.sidebar.markdown(
    '<div class="sidebar-note">🥬 Inventory<br>🍲 Lebanese meal planning<br>🛒 Missing grocery items</div>',
    unsafe_allow_html=True,
)
st.sidebar.divider()
st.sidebar.caption("Languages: English · العربية · Français")

if st.session_state.service_error:
    st.error(
        "The recipe-planning services could not be initialized:\n\n"
        + st.session_state.service_error
    )



# ============================================================
# HOME PAGE
# ============================================================

if page == "Home":

    if st.session_state.detection_service is not None:
        sync_inventory_from_manager()

    inventory = st.session_state.inventory
    today = date.today()

    # --------------------------------------------------------
    # CALCULATE DASHBOARD METRICS
    # --------------------------------------------------------

    inventory_count = len(inventory)

    expired_count = 0
    expiring_count = 0

    for ingredient in inventory:

        if not isinstance(ingredient, dict):
            continue

        expiry_value = ingredient.get("expiry_date")

        if not expiry_value:
            continue

        try:

            if isinstance(expiry_value, date):
                expiry_date = expiry_value
            else:
                expiry_date = date.fromisoformat(
                    str(expiry_value)[:10]
                )

            days_remaining = (expiry_date - today).days

            if days_remaining < 0:
                expired_count += 1

            elif days_remaining <= 3:
                expiring_count += 1

        except (TypeError, ValueError):
            continue

    meal_plan_exists = bool(
        st.session_state.meal_plan_result
    )

    grocery_result = st.session_state.grocery_result or {}

    grocery_summary = (
        grocery_result.get("summary", {})
        if isinstance(grocery_result, dict)
        else {}
    )

    shopping_count = grocery_summary.get(
        "shopping_items",
        0,
    )

    review_count = grocery_summary.get(
        "items_to_review",
        0,
    )

    # --------------------------------------------------------
    # WELCOME PANEL
    # --------------------------------------------------------

    st.markdown(
        '<div class="hero-panel">'
        '<div class="hero-kicker">Welcome to your kitchen assistant</div>'
        '<div class="hero-heading">Cook well. Plan simply.<br>Waste less.</div>'
        '<div class="hero-copy">'
        'Manage your ingredients, discover Lebanese recipes, '
        'and organize your weekly shopping in one place.'
        '</div>'
        '</div>',
        unsafe_allow_html=True,
    )

    # --------------------------------------------------------
    # MAIN METRICS
    # --------------------------------------------------------

    st.markdown(
        '<div class="section-label">Your kitchen at a glance</div>',
        unsafe_allow_html=True,
    )

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Ingredients",
        inventory_count,
    )

    col2.metric(
        "Expiring soon",
        expiring_count,
    )

    col3.metric(
        "Shopping items",
        shopping_count,
    )

    col4.metric(
        "Items to review",
        review_count,
    )

    if expired_count:
        st.error(
            f"{expired_count} ingredient(s) have passed "
            "their recorded expiry dates."
        )

    if expiring_count:
        st.warning(
            f"{expiring_count} ingredient(s) expire within "
            "the next 3 days. Prioritize using them."
        )

    st.divider()

    # --------------------------------------------------------
    # WORKSPACE CARDS
    # --------------------------------------------------------

    st.markdown(
        '<div class="section-label">Your workspace</div>',
        unsafe_allow_html=True,
    )

    st.subheader("Everything you need, in one place")

    col1, col2, col3 = st.columns(3)

    with col1:

        st.markdown(
            '<div class="feature-card">'
            '<div class="feature-icon">🥬</div>'
            '<div class="feature-title">My Inventory</div>'
            '<div class="feature-copy">'
            'Track your ingredients, quantities, and expiry dates.'
            '</div></div>',
            unsafe_allow_html=True,
        )

        if st.button(
            "Open Inventory",
            use_container_width=True,
        ):
            st.session_state.main_navigation = "My Inventory"
            st.rerun()

    with col2:

        st.markdown(
            '<div class="feature-card">'
            '<div class="feature-icon">🍲</div>'
            '<div class="feature-title">Meal Planner</div>'
            '<div class="feature-copy">'
            'Generate a weekly plan using Lebanese recipes and your inventory.'
            '</div></div>',
            unsafe_allow_html=True,
        )

        if st.button(
            "Open Meal Planner",
            use_container_width=True,
        ):
            st.session_state.main_navigation = "Meal Planner"
            st.rerun()

    with col3:

        st.markdown(
            '<div class="feature-card">'
            '<div class="feature-icon">🛒</div>'
            '<div class="feature-title">Grocery List</div>'
            '<div class="feature-copy">'
            'Review missing ingredients and quantities for your meals.'
            '</div></div>',
            unsafe_allow_html=True,
        )

        if st.button(
            "Open Grocery List",
            use_container_width=True,
        ):
            st.session_state.main_navigation = "Grocery List"
            st.rerun()

    st.divider()

    # --------------------------------------------------------
    # PLANNING STATUS
    # --------------------------------------------------------

    st.markdown(
        '<div class="section-label">Your planning progress</div>',
        unsafe_allow_html=True,
    )

    st.subheader("Kitchen status")

    status_col1, status_col2 = st.columns(2)

    with status_col1:

        if inventory_count:

            st.success(
                f"Inventory ready: {inventory_count} ingredient entries."
            )

        else:

            st.info(
                "Your inventory is empty. Add ingredients to get started."
            )

        if expired_count:

            st.error(
                f"{expired_count} expired ingredient(s) need attention."
            )

        elif expiring_count:

            st.warning(
                f"{expiring_count} ingredient(s) are approaching expiry."
            )

        else:

            st.caption(
                "No recorded expiry alerts at the moment."
            )

    with status_col2:

        if meal_plan_exists:

            st.success(
                "Your weekly meal plan has been generated."
            )

            planned_meals = (
                st.session_state.meal_plan_result
                .get("summary", {})
                .get("planned_meals", 0)
            )

            st.metric(
                "Planned meals",
                planned_meals,
            )

        else:

            st.info(
                "No meal plan has been generated yet."
            )

        if grocery_result:

            st.success(
                f"Your grocery list is ready: {shopping_count} shopping item(s)."
            )

        else:

            st.caption(
                "Your grocery list will appear after generating a meal plan."
            )

    st.divider()

    st.caption(
        "Lebanese Meal & Grocery Planner · "
        "Manage ingredients, plan meals, and reduce food waste."
    )


# ============================================================
# MY INVENTORY PAGE
# ============================================================

elif page == "My Inventory":

    st.markdown(
        '<div class="section-label">Your kitchen</div>',
        unsafe_allow_html=True,
    )

    st.header("🥬 My Inventory")

    st.write(
        "Keep track of your ingredients, quantities, and expiry dates."
    )

    if st.session_state.detection_service is not None:
        sync_inventory_from_manager()

    inventory = st.session_state.inventory

    if not inventory:

        st.info(
            "Your inventory is currently empty. "
            "Open Meal Planner to upload ingredient photos "
            "or enter ingredients manually."
        )

        if st.button(
            "Go to Meal Planner",
            type="primary",
            use_container_width=True,
        ):
            st.session_state.main_navigation = "Meal Planner"
            st.rerun()

    else:

        today = date.today()
        expired_count = 0
        expiring_count = 0
        no_expiry_count = 0

        # ----------------------------------------------------
        # CLASSIFY EXPIRY DATES
        # ----------------------------------------------------

        for ingredient in inventory:

            if not isinstance(ingredient, dict):
                no_expiry_count += 1
                continue

            expiry_value = ingredient.get("expiry_date")

            if not expiry_value:
                no_expiry_count += 1
                continue

            try:

                if isinstance(expiry_value, date):
                    expiry_date = expiry_value
                else:
                    expiry_date = date.fromisoformat(
                        str(expiry_value)[:10]
                    )

                days_remaining = (expiry_date - today).days

                if days_remaining < 0:
                    expired_count += 1

                elif days_remaining <= 3:
                    expiring_count += 1

            except (TypeError, ValueError):
                no_expiry_count += 1

        # ----------------------------------------------------
        # INVENTORY SUMMARY
        # ----------------------------------------------------

        st.subheader("Kitchen overview")

        col1, col2, col3, col4 = st.columns(4)

        col1.metric(
            "Total ingredients",
            len(inventory),
        )

        col2.metric(
            "Expiring soon",
            expiring_count,
        )

        col3.metric(
            "Expired",
            expired_count,
        )

        col4.metric(
            "No expiry date",
            no_expiry_count,
        )

        st.divider()

        # ----------------------------------------------------
        # EXPIRY ALERTS
        # ----------------------------------------------------

        if expired_count:

            st.error(
                f"{expired_count} ingredient(s) have passed "
                "their recorded expiry dates."
            )

        if expiring_count:

            st.warning(
                f"{expiring_count} ingredient(s) expire within "
                "the next 3 days. Consider prioritizing them "
                "when generating your meal plan."
            )

        if not expired_count and not expiring_count:

            st.success(
                "No ingredients are currently marked as expired "
                "or expiring within the next 3 days."
            )

        st.divider()

        # ----------------------------------------------------
        # INVENTORY RECORDS
        # ----------------------------------------------------

        st.subheader("Saved ingredients")

        st.caption(
            f"Input method: {st.session_state.input_method or 'Not specified'}"
        )

        for index, ingredient in enumerate(inventory, start=1):

            if isinstance(ingredient, dict):

                name = ingredient.get(
                    "name",
                    "Unknown ingredient",
                )

                quantity = ingredient.get(
                    "quantity",
                    "",
                )

                unit = ingredient.get(
                    "unit",
                    "",
                )

                expiry_value = ingredient.get("expiry_date")

                expiry_label = "No expiry date"
                expiry_status = "⚪"

                if expiry_value:

                    try:

                        if isinstance(expiry_value, date):
                            expiry_date = expiry_value
                        else:
                            expiry_date = date.fromisoformat(
                                str(expiry_value)[:10]
                            )

                        days_remaining = (
                            expiry_date - today
                        ).days

                        expiry_label = expiry_date.isoformat()

                        if days_remaining < 0:

                            expiry_status = "🔴"
                            expiry_label += " · Expired"

                        elif days_remaining == 0:

                            expiry_status = "🟠"
                            expiry_label += " · Expires today"

                        elif days_remaining <= 3:

                            expiry_status = "🟠"
                            expiry_label += (
                                f" · {days_remaining} day(s) remaining"
                            )

                        else:

                            expiry_status = "🟢"
                            expiry_label += (
                                f" · {days_remaining} days remaining"
                            )

                    except (TypeError, ValueError):

                        expiry_label = "Invalid expiry date"

                with st.container(border=True):

                    left, right = st.columns([3, 1])

                    with left:

                        st.markdown(
                            f"**{index}. {escape(str(name))}**"
                        )

                        st.caption(
                            f"Quantity: {escape(str(quantity))} "
                            f"{escape(str(unit))}"
                        )

                    with right:

                        st.write(
                            f"{expiry_status} {expiry_label}"
                        )

            else:

                with st.container(border=True):

                    st.markdown(
                        f"**{index}. {escape(str(ingredient))}**"
                    )

                    st.caption("Quantity and expiry date unavailable")

        # ----------------------------------------------------
        # CLEAR INVENTORY
        # ----------------------------------------------------

        st.divider()

        with st.expander("Inventory management"):

            st.warning(
                "Clearing your inventory also clears your generated "
                "meal plan and grocery list."
            )

            if st.button(
                "🗑️ Clear my inventory",
                type="secondary",
                use_container_width=True,
            ):

                reset_inventory()

                st.success(
                    "Inventory and generated results cleared."
                )

                st.rerun()


# ============================================================
# MEAL PLANNER PAGE
# ============================================================

elif page == "Meal Planner":

    st.header("🍲 Generate Your Weekly Meal Plan")

    st.write(
        "First review your food allergies and dietary preferences. "
        "Then choose whether to type your ingredients or upload photos."
    )

    # --------------------------------------------------------
    # STEP 1: FOOD ALLERGIES AND DIETARY PREFERENCES
    # --------------------------------------------------------

    if st.session_state.food_preferences_confirmed:
        saved_preferences = st.session_state.food_preferences_profile
        saved_allergies = saved_preferences.get("allergens", [])
        saved_dietary_preferences = saved_preferences.get(
            "dietary_preferences", []
        )

        st.success("Your food preferences have been recorded.")

        if saved_allergies or saved_preferences.get("other_allergies"):
            st.write(
                "**Allergies / intolerances:** "
                + ", ".join(saved_allergies + ([saved_preferences["other_allergies"]] if saved_preferences.get("other_allergies") else []))
            )
        else:
            st.write(
                "**Allergies / intolerances:** "
                + saved_preferences.get("allergy_status", "Not specified")
            )

        if saved_dietary_preferences:
            st.write(
                "**Dietary preferences:** "
                + ", ".join(saved_dietary_preferences)
            )

        if saved_preferences.get("other_foods_to_avoid"):
            st.write(
                "**Other foods to avoid:** "
                + saved_preferences["other_foods_to_avoid"]
            )

        has_saved_restrictions = any(
            [
                saved_preferences.get("allergy_status")
                != "No known allergies or intolerances",
                bool(saved_allergies),
                bool(saved_preferences.get("other_allergies")),
                bool(saved_dietary_preferences),
                bool(saved_preferences.get("other_foods_to_avoid")),
            ]
        )
        if has_saved_restrictions:
            st.info(
                "The planner will screen the ingredient lists stored with "
                "each retrieved recipe and exclude detected conflicts. "
                "Recipes with missing ingredient details are also excluded "
                "when restrictions are active. This screening cannot detect "
                "undeclared ingredients, substitutions, or cross-contact."
            )

        if saved_preferences.get("allergy_status") == "I'm not sure":
            st.warning(
                "You selected that you are unsure about possible allergies. "
                "Check ingredients carefully and seek qualified medical "
                "advice for allergy concerns."
            )

        if st.button(
            "Edit food preferences",
            key="edit_food_preferences",
        ):
            st.session_state.food_preferences_confirmed = False
            st.rerun()

    else:
        with st.container(border=True):
            st.subheader("Step 1 · Food safety and preferences")
            st.write(
                "Do you have any food allergies, intolerances, or ingredients "
                "you need to avoid?"
            )

            allergy_status = st.radio(
                "Choose the statement that best describes you:",
                [
                    "No known allergies or intolerances",
                    "Yes, I have allergies or intolerances",
                    "I'm not sure",
                ],
                key="food_allergy_status_input",
            )

            selected_allergens = []
            other_allergies = ""

            if allergy_status == "Yes, I have allergies or intolerances":
                selected_allergens = st.multiselect(
                    "Select all that apply:",
                    [
                        "Peanuts",
                        "Tree nuts (almonds, walnuts, cashews, etc.)",
                        "Milk / dairy",
                        "Eggs",
                        "Wheat / gluten",
                        "Soy",
                        "Sesame",
                        "Fish",
                        "Crustacean shellfish (shrimp, crab, etc.)",
                        "Molluscs (mussels, oysters, etc.)",
                        "Mustard",
                        "Celery",
                        "Lupin",
                        "Other / not listed",
                    ],
                    key="food_allergens_input",
                )
                other_allergies = st.text_input(
                    "Other allergy or intolerance (optional)",
                    placeholder="For example: chickpeas, garlic, lactose...",
                    key="other_food_allergies_input",
                ).strip()

            dietary_preferences = st.multiselect(
                "Any dietary preferences or other restrictions?",
                [
                    "Vegetarian",
                    "Vegan",
                    "Pescatarian",
                    "Gluten-free",
                    "Dairy-free",
                    "Lactose-free",
                    "Avoid pork",
                    "Avoid alcohol",
                    "Halal-friendly (verify meat sourcing)",
                ],
                key="dietary_preferences_input",
                help=(
                    "Selecting a preference records it. Halal-friendly does "
                    "not certify ingredients, meat sourcing, or preparation."
                ),
            )

            other_foods_to_avoid = st.text_area(
                "Anything else the meal planner should avoid? (optional)",
                placeholder="Enter ingredients or foods separated by commas...",
                key="other_foods_to_avoid_input",
                height=80,
            ).strip()

            st.caption(
                "This information is used as a planning preference. It is not "
                "a medical assessment or a guarantee against allergens or "
                "cross-contact. Always verify product labels and preparation."
            )

            if st.button(
                "Confirm preferences and continue",
                type="primary",
                use_container_width=True,
                key="confirm_food_preferences",
            ):
                if (
                    allergy_status == "Yes, I have allergies or intolerances"
                    and not selected_allergens
                    and not other_allergies
                ):
                    st.warning(
                        "Please select at least one allergy or intolerance, "
                        "or describe it in the text field."
                    )
                else:
                    new_profile = {
                        "allergy_status": allergy_status,
                        "allergens": selected_allergens,
                        "other_allergies": other_allergies,
                        "dietary_preferences": dietary_preferences,
                        "other_foods_to_avoid": other_foods_to_avoid,
                    }

                    if new_profile != st.session_state.food_preferences_profile:
                        st.session_state.meal_plan_result = None
                        st.session_state.grocery_result = None

                    st.session_state.food_preferences_profile = new_profile
                    st.session_state.food_preferences_confirmed = True
                    st.rerun()

    if not st.session_state.food_preferences_confirmed:
        st.info(
            "Complete Step 1 before adding ingredients. Your next step will "
            "be choosing photo upload or manual entry."
        )
        st.stop()

    # --------------------------------------------------------
    # STEP 2: CHOOSE HOW TO PROVIDE INGREDIENTS
    # --------------------------------------------------------

    input_method_choice = st.radio(
        "Step 2 · How would you like to add your ingredients?",
        ["📸 Upload Photos", "✍️ Type Ingredients"],
        horizontal=True,
        key="ingredient_input_choice",
    )

    # --------------------------------------------------------
    # PHOTO INPUT
    # --------------------------------------------------------

    if input_method_choice == "📸 Upload Photos":

        st.subheader("Upload refrigerator or pantry photos")

        st.write(
            "Select multiple JPG, JPEG, PNG, or WEBP images. "
            "Review detected ingredients before adding them to your inventory."
        )

        uploaded_files = st.file_uploader(
            "Choose one or more images",
            type=["jpg", "jpeg", "png", "webp"],
            accept_multiple_files=True,
            key="fridge_upload_multiple",
        )

        if uploaded_files:

            st.caption(
                f"{len(uploaded_files)} file(s) selected."
            )

            preview_columns = st.columns(
                min(3, len(uploaded_files))
            )

            for index, uploaded_file in enumerate(uploaded_files):

                with preview_columns[index % len(preview_columns)]:

                    st.image(
                        uploaded_file,
                        caption=uploaded_file.name,
                        use_container_width=True,
                    )

            if st.button(
                "🔍 Analyze uploaded images",
                type="primary",
                use_container_width=True,
                key="analyze_uploaded_images",
                disabled=(
                    st.session_state.detection_service is None
                ),
            ):

                try:

                    with st.spinner(
                        "Analyzing images. This may take a little time..."
                    ):

                        st.session_state.detection_result = (
                            st.session_state.detection_service.detect_and_map(
                                uploaded_files,
                                confidence=0.7,
                            )
                        )

                    st.session_state.detection_saved = False
                    st.session_state.last_detection_error = None
                    st.session_state.input_method = "photo"
                    st.session_state.inventory_confirmed = False

                    # Give every analysis a new set of checkbox keys.
                    st.session_state.detection_session_id += 1

                    st.success(
                        "Image analysis completed. Review the results below."
                    )

                except Exception as error:

                    logger.exception(
                        "Image analysis failed."
                    )

                    st.session_state.last_detection_error = str(error)

                    st.error(
                        f"Could not analyze the uploaded images: {error}"
                    )

        if st.session_state.last_detection_error:
            st.error(st.session_state.last_detection_error)

        detection_result = st.session_state.detection_result

        if detection_result:

            st.divider()

            st.subheader("Detection summary")

            metric1, metric2, metric3 = st.columns(3)

            metric1.metric(
                "Images selected",
                detection_result.get("total_images", 0),
            )

            metric2.metric(
                "Images analyzed",
                detection_result.get("successful_images", 0),
            )

            metric3.metric(
                "Recognized ingredients",
                len(detection_result.get("recognized", [])),
            )
            
            # ------------------------------------------------
            # ANNOTATED IMAGES WITH CONFIDENCE SCORES
            # ------------------------------------------------

            st.divider()
            st.subheader("📸 Detection results with bounding boxes")

            per_image = detection_result.get("per_image", [])

            if per_image:

                image_columns = st.columns(
                    min(2, len(per_image))
                )

                for index, image_result in enumerate(per_image):

                    with image_columns[index % len(image_columns)]:

                        filename = image_result.get(
                            "filename",
                            f"Image {index + 1}",
                        )

                        annotated_image = image_result.get(
                            "annotated_image"
                        )

                        st.markdown(f"**{escape(str(filename))}**")

                        if annotated_image is not None:

                            render_zoomable_image(
                                annotated_image,
                                caption="Detected objects and confidence scores",
                            )

                        else:

                            st.warning(
                                "Annotated image is unavailable."
                            )

                        detections = image_result.get(
                            "detections",
                            [],
                        )

                        if detections:

                            with st.expander(
                                f"Detection details ({len(detections)})"
                            ):

                                for detection in detections:

                                    label = detection.get(
                                        "label",
                                        "Unknown",
                                    )

                                    score = float(
                                        detection.get(
                                            "confidence",
                                            0,
                                        )
                                    )

                                    st.write(
                                        f"**{label}** — "
                                        f"{score * 100:.1f}%"
                                    )

                                    st.progress(
                                        max(0.0, min(1.0, score))
                                    )

                        else:

                            st.caption(
                                "No objects detected in this image."
                            )

            else:

                st.info(
                    "No per-image detection results are available."
                )


            skipped_files = detection_result.get(
                "skipped_files",
                [],
            )

            if skipped_files:

                with st.expander(
                    f"Files skipped ({len(skipped_files)})"
                ):

                    for skipped in skipped_files:

                        st.write(
                            f"**{skipped.get('filename', 'Unknown')}**: "
                            f"{skipped.get('reason', 'Not processed')}"
                        )

            recognized = detection_result.get(
                "recognized",
                [],
            )

            if recognized and not st.session_state.detection_saved:

                st.subheader("Confirm detected ingredients")

                st.write(
                    "Select the ingredients that are actually present. "
                    "Adjust quantities and add expiry dates if known."
                )

                confirmed_ingredients = []

                detection_session_id = (
                    st.session_state.detection_session_id
                )

                for index, item in enumerate(recognized):

                    canonical_name = item.get(
                        "canonical_name",
                        "Unknown",
                    )

                    detected_label = item.get(
                        "detected_label",
                        canonical_name,
                    )

                    confidence = item.get(
                        "max_confidence",
                        item.get("confidence", 0.0),
                    )

                    # Validate confidence before using it.
                    try:
                        confidence_value = float(confidence)

                        if not 0 <= confidence_value <= 1:
                            confidence_value = 0.0

                    except (TypeError, ValueError):
                        confidence_value = 0.0

                    confidence_percent = (
                        f"{confidence_value * 100:.1f}%"
                    )

                    # Predictions below 40% require manual review.
                    low_confidence = confidence_value < 0.40

                    checkbox_key = (
                        f"confirm_detected_"
                        f"{detection_session_id}_{index}"
                    )

                    with st.container(border=True):

                        if low_confidence:

                            st.warning(
                                "Low-confidence prediction. "
                                "Please verify this ingredient carefully "
                                "before adding it."
                            )

                        selected = st.checkbox(
                            f"{canonical_name} · "
                            f"confidence {confidence_percent}",
                            value=not low_confidence,
                            key=checkbox_key,
                        )

                        st.caption(
                            f"Model label: {detected_label} | "
                            f"Detections: {item.get('detection_count', 1)} | "
                            f"Images: {item.get('image_count', 1)}"
                        )

                        if selected:

                            qty_col, unit_col, expiry_col = st.columns(
                                [1, 1, 1.5]
                            )

                            with qty_col:

                                quantity = st.number_input(
                                    "Quantity",
                                    min_value=0.01,
                                    value=1.0,
                                    step=1.0,
                                    key=(
                                        f"detected_quantity_"
                                        f"{detection_session_id}_{index}"
                                    ),
                                )

                            with unit_col:

                                unit = st.selectbox(
                                    "Unit",
                                    [
                                        "piece",
                                        "g",
                                        "kg",
                                        "ml",
                                        "L",
                                        "bunch",
                                        "clove",
                                        "can",
                                        "pack",
                                    ],
                                    key=(
                                        f"detected_unit_"
                                        f"{detection_session_id}_{index}"
                                    ),
                                )

                            with expiry_col:

                                has_expiry = st.checkbox(
                                    "Add expiry date",
                                    key=(
                                        f"has_expiry_"
                                        f"{detection_session_id}_{index}"
                                    ),
                                )

                                expiry_date = None

                                if has_expiry:

                                    expiry_date = st.date_input(
                                        "Expiry date",
                                        value=date.today(),
                                        key=(
                                            f"detected_expiry_"
                                            f"{detection_session_id}_{index}"
                                        ),
                                    ).isoformat()

                            confirmed_ingredients.append(
                                {
                                    "recognized": True,
                                    "canonical_name": canonical_name,
                                    "confirmed": True,
                                    "quantity": quantity,
                                    "unit": unit,
                                    "expiry_date": expiry_date,
                                }
                            )

                if st.button(
                    "✅ Save confirmed ingredients to inventory",
                    type="primary",
                    use_container_width=True,
                    key="save_detected_ingredients",
                    disabled=(
                        st.session_state.detection_service is None
                    ),
                ):

                    if not confirmed_ingredients:

                        st.warning(
                            "Select at least one detected ingredient "
                            "before saving."
                        )

                    else:

                        try:

                            save_result = (
                                st.session_state.detection_service
                                .add_confirmed_ingredients(
                                    confirmed_ingredients
                                )
                            )

                            sync_inventory_from_manager()

                            st.session_state.input_method = "photo"

                            st.session_state.inventory_confirmed = bool(
                                save_result.get("added")
                            )

                            st.session_state.detection_saved = bool(
                                save_result.get("added")
                            )

                            st.session_state.meal_plan_result = None
                            st.session_state.grocery_result = None

                            if save_result.get("added"):

                                st.success(
                                    "Added to inventory: "
                                    + ", ".join(save_result["added"])
                                )

                            if save_result.get("rejected"):

                                with st.expander("Items not added"):

                                    for rejected in save_result["rejected"]:

                                        st.write(
                                            rejected.get(
                                                "reason",
                                                "Could not add item",
                                            )
                                        )

                            if not save_result.get("added"):

                                st.warning(
                                    "No new ingredients were added. "
                                    "Check the rejected items above."
                                )

                            else:
                                st.rerun()

                        except Exception as error:

                            logger.exception(
                                "Could not save detected ingredients."
                            )

                            st.error(
                                "Could not save the confirmed ingredients: "
                                f"{error}"
                            )

            elif st.session_state.detection_saved:

                st.success(
                    "Confirmed detections have been saved to My Inventory."
                )

            else:

                st.info(
                    "No recognized ingredients were returned. "
                    "You can enter them manually in the text tab."
                )

            unrecognized = detection_result.get(
                "unrecognized",
                [],
            )

            if unrecognized:

                with st.expander(
                    f"Unrecognized model labels ({len(unrecognized)})"
                ):

                    st.write(
                        "These labels could not be matched to the ingredient "
                        "database. Add food ingredients manually in the text tab."
                    )

                    for item in unrecognized:

                        label = item.get(
                            "detected_label",
                            item.get("label", "Unknown"),
                        )

                        st.write(f"• {label}")

            with st.expander("Per-image detection details"):

                for image_result in detection_result.get(
                    "per_image",
                    [],
                ):
                    st.write(image_result)


    # --------------------------------------------------------
    # MANUAL TEXT INPUT
    # --------------------------------------------------------

    else:

        st.subheader("Enter your kitchen ingredients")

        st.write(
            "Enter ingredients in English, Arabic, or French, "
            "separated by commas or new lines."
        )

        ingredient_text = st.text_area(
            "What ingredients do you have?",
            placeholder=(
                "Example:\n"
                "1 kg of beef meat, 1 kg of tomatoes, 500 g of salt\n"
                "1.5 kg rice, 250 g lentils\n"
                "1 كيلو من الطماطم، 500 غرام من الملح\n"
                "1 kg de tomates, 500 g de lentilles"
            ),
            height=160,
            key="ingredient_text",
        )

        manual_ingredients = [
            parse_manual_ingredient_entry(item)
            for item in re.split(r"[,;\n،]+", ingredient_text)
            if item.strip()
        ]

        manual_entries = []

        if manual_ingredients:
            st.caption(
                "You can type amounts directly, for example: "
                "1 kg of beef meat, 1 kg of tomatoes, 500 g of salt. "
                "The app detects the quantity and unit automatically. "
                "You can also type ingredient names alone and fill in their "
                "amounts below. Use a period for decimal amounts, e.g. 0.5 kg."
            )

            for index, parsed in enumerate(manual_ingredients):
                ingredient = parsed["ingredient"]
                parsed_quantity = parsed["quantity"]
                parsed_unit = parsed["unit"]
                safe_ingredient_key = re.sub(
                    r"[^a-z0-9]+",
                    "_",
                    ingredient.casefold(),
                ).strip("_")[:40] or "ingredient"
                parsed_signature = (
                    f"{parsed_quantity}_{parsed_unit or 'none'}"
                )

                with st.container(border=True):
                    st.markdown(f"**{escape(ingredient or parsed['raw'])}**")
                    if parsed_quantity is not None and parsed_unit is not None:
                        st.caption(
                            f"Detected amount: {parsed_quantity:g} {parsed_unit}. "
                            "You can adjust it below."
                        )

                    quantity_col, unit_col = st.columns([1, 1])

                    with quantity_col:
                        quantity = st.number_input(
                            "Quantity",
                            min_value=0.0,
                            value=(
                                float(parsed_quantity)
                                if parsed_quantity is not None
                                else 0.0
                            ),
                            step=0.5,
                            format="%.3f",
                            key=(
                                f"manual_quantity_{index}_"
                                f"{safe_ingredient_key}_{parsed_signature}"
                            ),
                        )

                    with unit_col:
                        selected_unit_index = (
                            MANUAL_UNIT_OPTIONS.index(parsed_unit)
                            if parsed_unit in MANUAL_UNIT_OPTIONS
                            else 0
                        )
                        unit = st.selectbox(
                            "Unit",
                            MANUAL_UNIT_OPTIONS,
                            index=selected_unit_index,
                            key=(
                                f"manual_unit_{index}_"
                                f"{safe_ingredient_key}_{parsed_signature}"
                            ),
                        )

                manual_entries.append(
                    {
                        "raw": parsed["raw"],
                        "ingredient": ingredient,
                        "quantity": quantity,
                        "unit": unit,
                    }
                )

        if st.button(
            "Save my ingredients",
            type="primary",
            use_container_width=True,
            key="save_text_ingredients",
            disabled=(
                st.session_state.detection_service is None
            ),
        ):

            if not manual_entries:
                st.warning("Please enter at least one ingredient.")

            else:
                invalid_entries = [
                    entry["raw"]
                    for entry in manual_entries
                    if not entry["ingredient"]
                    or entry["quantity"] <= 0
                    or entry["unit"] == "Select unit"
                ]

                if invalid_entries:
                    st.warning(
                        "Enter a valid ingredient, a quantity greater than zero, "
                        "and a unit for every entry: "
                        + ", ".join(invalid_entries)
                    )

                else:
                    added = []
                    rejected = []

                    for entry in manual_entries:
                        success = (
                            st.session_state.detection_service
                            .inventory_manager
                            .add_ingredient(
                                ingredient=entry["ingredient"],
                                quantity=entry["quantity"],
                                unit=entry["unit"],
                            )
                        )

                        display_entry = (
                            f"{entry['quantity']:g} {entry['unit']} "
                            f"{entry['ingredient']}"
                        )
                        if success:
                            added.append(display_entry)
                        else:
                            rejected.append(entry["raw"])

                    sync_inventory_from_manager()

                    st.session_state.input_method = "text"
                    st.session_state.inventory_confirmed = bool(
                        st.session_state.inventory
                    )
                    st.session_state.meal_plan_result = None
                    st.session_state.grocery_result = None

                    if added:
                        st.success(
                            f"Added {len(added)} ingredient(s) to inventory."
                        )
                        st.write("### Added ingredients")
                        for ingredient in added:
                            st.write(f"🥬 {ingredient}")

                    if rejected:
                        st.warning(
                            "These entries could not be added. They may already "
                            "exist in your inventory or their ingredient names "
                            "may not be recognized: "
                            + ", ".join(rejected)
                        )

                    if not added and not rejected:
                        st.warning("No ingredients were added.")


    # --------------------------------------------------------
    # GENERATE WEEKLY MEAL PLAN
    # --------------------------------------------------------

    st.divider()

    st.subheader("Generate your meal plan")

    sync_inventory_from_manager()

    if st.session_state.inventory:

        st.success(
            f"Your inventory is ready: "
            f"{len(st.session_state.inventory)} ingredient entries."
        )

        meals_per_day = st.selectbox(
            "Meals per day",
            options=[1, 2, 3],
            index=0,
            key="meals_per_day",
        )

        expiry_window = st.slider(
            "Prioritize ingredients expiring within (days)",
            min_value=0,
            max_value=14,
            value=3,
            key="expiry_window",
        )

        if st.button(
            "🍽️ Generate 7-Day Lebanese Meal Plan",
            type="primary",
            use_container_width=True,
            disabled=(
                bool(st.session_state.service_error)
                or st.session_state.weekly_meal_planner is None
            ),
        ):

            try:

                with st.spinner(
                    "Retrieving Lebanese recipes and preparing your meal plan..."
                ):

                    result = generate_meal_plan(
                        days=7,
                        meals_per_day=meals_per_day,
                        expiry_window_days=expiry_window,
                    )

                st.success(
                    "Your weekly meal plan and grocery list are ready."
                )

            except Exception as error:

                logger.exception(
                    "Meal plan generation failed."
                )

                st.error(
                    f"Could not generate the meal plan: {error}"
                )

    else:

        st.info(
            "Use the selected input method above to add and confirm "
            "your ingredients before generating a meal plan."
        )

    
    # --------------------------------------------------------
    # DISPLAY EXISTING MEAL PLAN
    # --------------------------------------------------------

    result = st.session_state.meal_plan_result

    if result:

        st.divider()

        st.subheader("Your 7-Day Lebanese Meal Plan")

        st.caption(
            "Explore your planned meals, ingredients, and preparation details."
        )

        weekly_plan = result.get("weekly_plan", [])

        for day_plan in weekly_plan:

            day_number = day_plan.get("day", "?")
            meals = day_plan.get("meals", [])

            with st.expander(
                f"📅 Day {day_number} · {len(meals)} planned meal(s)",
                expanded=True,
            ):

                if not meals:

                    st.info(
                        "No recipe was available for this day."
                    )

                for meal in meals:

                    recipe_name = meal.get(
                        "recipe_name",
                        "Unnamed recipe",
                    )

                    meal_number = meal.get(
                        "meal_number",
                        "",
                    )

                    st.markdown(
                        f"### 🍲 {recipe_name}"
                    )

                    if meal_number:
                        st.caption(f"Meal {meal_number}")

                    coverage = meal.get(
                        "ingredient_coverage",
                        0,
                    )

                    if isinstance(coverage, (int, float)):

                        coverage = max(0.0, min(1.0, coverage))

                        st.progress(
                            coverage,
                            text=f"Ingredient coverage: {coverage:.0%}",
                        )

                    recipe = meal.get("recipe", {})

                    if not isinstance(recipe, dict):
                        recipe = {}

                    description = (
                        recipe.get("description")
                        or recipe.get("description_en")
                    )

                    if description:
                        st.write(description)

                    ingredients = recipe.get(
                        "ingredients",
                        recipe.get("ingredients_detailed", []),
                    )

                    if ingredients:

                        with st.expander("🥬 Ingredients"):

                            if isinstance(ingredients, list):

                                for ingredient in ingredients:

                                    if isinstance(ingredient, dict):

                                        name = (
                                            ingredient.get("canonical_name")
                                            or ingredient.get("ingredient")
                                            or ingredient.get("name")
                                            or ingredient.get("ingredient_name")
                                            or "Ingredient"
                                        )

                                        quantity = ingredient.get(
                                            "quantity",
                                            ingredient.get("amount"),
                                        )

                                        unit = ingredient.get("unit", "")

                                        if quantity is not None:
                                            st.write(
                                                f"- {name}: {quantity} {unit}"
                                            )
                                        else:
                                            st.write(f"- {name}")

                                    else:
                                        st.write(f"- {ingredient}")

                            else:
                                st.write(ingredients)

                    instructions = (
                        recipe.get("instructions")
                        or recipe.get("preparation")
                        or recipe.get("steps")
                    )

                    if instructions:

                        with st.expander("👩‍🍳 Preparation"):

                            if isinstance(instructions, list):

                                for index, instruction in enumerate(
                                    instructions,
                                    start=1,
                                ):
                                    if isinstance(instruction, dict):
                                        instruction = (
                                            instruction.get("instruction")
                                            or instruction.get("step")
                                            or instruction
                                        )

                                    st.write(
                                        f"**Step {index}.** {instruction}"
                                    )

                            else:
                                st.write(instructions)

                    st.divider()

        # MEAL PLAN SUMMARY

        summary = result.get("summary", {})

        st.subheader("Meal Plan Summary")

        col1, col2, col3 = st.columns(3)

        col1.metric(
            "Planned meals",
            summary.get("planned_meals", 0),
        )

        col2.metric(
            "Expiring ingredients",
            summary.get("expiring_ingredients", 0),
        )

        col3.metric(
            "Missing grocery items",
            summary.get("shopping_items", 0),
        )

        for warning in result.get("warnings", []):
            st.warning(warning)

        excluded_recipes = result.get("excluded_recipes", [])
        if excluded_recipes:
            with st.expander(
                f"Recipes excluded by your preferences ({len(excluded_recipes)})"
            ):
                for excluded in excluded_recipes:
                    st.markdown(
                        f"**{escape(str(excluded.get('recipe_name', 'Unknown recipe')))}**"
                    )
                    for reason in excluded.get("reasons", []):
                        restriction = reason.get("restriction", "Restriction")
                        ingredients = reason.get("ingredients", [])
                        if ingredients:
                            st.write(
                                f"{restriction}: " + ", ".join(ingredients)
                            )
                        else:
                            st.write(restriction)

        st.info(
            "Your grocery list has been generated automatically from the "
            "selected recipes only. "
            "Open Grocery List to view it."
        )

        # ----------------------------------------------------
        # DOWNLOAD MEAL PLAN AS PDF
        # ----------------------------------------------------

        st.divider()

        st.subheader("📄 Download Your Meal Plan")

        try:

            pdf_data = build_meal_plan_pdf(
                result=result,
                grocery_result=st.session_state.grocery_result,
            )

            st.download_button(
                label="⬇️ Download Meal Plan as PDF",
                data=pdf_data,
                file_name="lebanese_weekly_meal_plan.pdf",
                mime="application/pdf",
                type="primary",
                use_container_width=True,
                key="download_meal_plan_pdf",
            )

        except Exception as error:

            logger.exception(
                "PDF generation failed."
            )

            st.error(
                f"Could not generate the PDF: {error}"
            )





# ============================================================
# GROCERY LIST PAGE
# ============================================================

elif page == "Grocery List":

    st.markdown(
        '<div class="section-label">Shopping assistant</div>',
        unsafe_allow_html=True,
    )

    st.header("🛒 My Grocery List")

    st.write(
        "Everything you need to complete your Lebanese weekly meal plan."
    )

    grocery_result = st.session_state.grocery_result

    if not grocery_result:

        st.info(
            "Your grocery list is not ready yet. "
            "Generate your 7-day Lebanese meal plan first."
        )

        if st.button(
            "Go to Meal Planner",
            type="primary",
            use_container_width=True,
        ):
            st.session_state.main_navigation = "Meal Planner"
            st.rerun()

    else:

        summary = grocery_result.get("summary", {})

        shopping_count = summary.get("shopping_items", 0)
        review_count = summary.get("items_to_review", 0)

        grocery_items = {
            key: value
            for key, value in grocery_result.items()
            if key != "summary"
        }

        st.markdown(
            '<div class="hero-panel">'
            '<div class="hero-kicker">Your shopping overview</div>'
            '<div class="hero-heading">Shop only for what you need.</div>'
            '<div class="hero-copy">'
            'Your shopping list is based on the ingredients required '
            'by your generated meal plan and the quantities available '
            'in your inventory.'
            '</div></div>',
            unsafe_allow_html=True,
        )

        # ----------------------------------------------------
        # SHOPPING SUMMARY
        # ----------------------------------------------------

        col1, col2 = st.columns(2)

        col1.metric(
            "Shopping items",
            shopping_count,
            help="Missing ingredients identified by the grocery generator.",
        )

        col2.metric(
            "Items to review",
            review_count,
            help="Ingredient matches or quantities that need checking.",
        )

        st.divider()

        # ----------------------------------------------------
        # REVIEW WARNING
        # ----------------------------------------------------

        if review_count:

            st.warning(
                f"{review_count} item(s) need your attention. "
                "Review their details before shopping."
            )

        # ----------------------------------------------------
        # GROCERY ITEMS
        # ----------------------------------------------------

        st.subheader("Your shopping list")

        if grocery_items:

            render_grocery_value(grocery_items)

        elif shopping_count == 0:

            st.success(
                "Excellent! Your inventory covers all the ingredients "
                "required by your planned meals."
            )

        else:

            st.info(
                "The grocery generator reported missing items, "
                "but no individual items were returned."
            )

        # ----------------------------------------------------
        # ORIGINAL CALCULATION DETAILS
        # ----------------------------------------------------

        st.divider()

        with st.expander("View grocery calculation details"):

            st.caption(
                "Original results returned by the grocery generator."
            )

            st.json(grocery_result)

        # ----------------------------------------------------
        # PLANNING STATUS
        # ----------------------------------------------------

        st.divider()

        st.subheader("Meal planning status")

        if st.session_state.meal_plan_result:

            st.success(
                "Your weekly Lebanese meal plan is available."
            )

            st.caption(
                "If you change your inventory or generate a new meal plan, "
                "the grocery list will be updated automatically."
            )

        else:

            st.info(
                "Generate a new meal plan to calculate your missing "
                "ingredients again."
            )
