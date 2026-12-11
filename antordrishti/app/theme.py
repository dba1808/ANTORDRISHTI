"""
Antordrishti Theme Configuration
Centralized color palette, typography tokens, and spacing constants.
Institutional Digital Forensic Workstation Design System.
"""


class Colors:
    """Application color palette — clinical, institutional digital forensic workstation."""

    # Backgrounds
    BACKGROUND = "#F3F6F8"       # Primary window canvas
    CANVAS = "#FFFFFF"           # White document/card surface
    PANEL = "#FFFFFF"            # White surface container
    PANEL_ALT = "#F8FAFC"        # Subtle inset / table header surface
    HOVER = "#F8FAFC"            # Subtle hover background
    SELECTED = "#E8F5F4"         # Soft teal selected background
    PRESSED = "#D1EDE8"          # Pressed background

    # Borders & Separators
    BORDER = "#DCE3E8"           # Outer card / structural divider
    BORDER_LIGHT = "#E8EEF3"     # Inner row / subtle divider
    BORDER_DARK = "#CBD5E1"      # Dashed dropzone / stronger edge
    BORDER_FOCUS = "#229D91"     # Focus border (Institutional Teal)
    SEPARATOR = "#DCE3E8"        # Separator line

    # Text Hierarchy
    TEXT_PRIMARY = "#17212D"     # Graphite / Deep Charcoal
    TEXT_SECONDARY = "#4A5568"   # Secondary body / metadata text
    TEXT_TERTIARY = "#71808E"    # Muted uppercase labels / hints
    TEXT_DISABLED = "#CBD5E1"    # Disabled text
    TEXT_INVERSE = "#FFFFFF"     # White text on dark/accent

    # Accent System — Institutional Forensic Workstation
    PRIMARY_ACCENT = "#229D91"   # Primary institutional teal
    SECONDARY_ACCENT = "#78C8C2" # Soft teal secondary accent
    TINT_BORDER = "#B8E2DE"      # Soft teal tint border
    DARK_HEADER = "#17212D"      # Graphite dark header
    WARNING_ACCENT = "#92400E"   # Amber warning text
    CRITICAL_ALERT = "#991B1B"   # Red critical alert text

    # Semantic Status Indicators
    SUCCESS = "#065F46"          # Verified / green text
    SUCCESS_LIGHT = "#ECFDF5"    # Verified green tint
    SUCCESS_BORDER = "#A7F3D0"   # Verified green border
    WARNING = "#92400E"          # Flagged / warning text
    WARNING_LIGHT = "#FFFBEB"    # Warning tint
    WARNING_BORDER = "#FDE68A"   # Warning border
    ERROR = "#991B1B"            # Danger / mismatch text
    ERROR_LIGHT = "#FEF2F2"      # Danger tint
    ERROR_BORDER = "#FECACA"     # Danger border
    INFO = "#229D91"             # Teal info
    INFO_LIGHT = "#E8F5F4"       # Light teal tint

    # Forensic Evidence States
    EVIDENCE_ORIGINAL = "#229D91"
    EVIDENCE_WORKING = "#92400E"
    EVIDENCE_FINDING = "#991B1B"
    EVIDENCE_VERIFIED = "#065F46"

    # Navigation & Indicator Tokens
    NAV_INDICATOR = "#229D91"
    NAV_SELECTED_BG = "#E8F5F4"

    # Backward compatibility aliases
    ACCENT = "#229D91"
    ACCENT_GOLD = "#92400E"
    ACCENT_HOVER = "#1B7E74"
    ACCENT_LIGHT = "#E8F5F4"
    ACCENT_SUBTLE = "#F8FAFC"
    ACCENT_DARK = "#17212D"
    ACCENT_TEAL = "#229D91"
    ACCENT_TEAL_LIGHT = "#E8F5F4"

    TOOLBAR_BG = "#FFFFFF"
    TOOLBAR_BORDER = "#DCE3E8"
    STATUSBAR_BG = "#F3F6F8"
    STATUSBAR_BORDER = "#DCE3E8"


class Fonts:
    """Font configuration with native Indic / OpenType support."""

    FAMILY = "Segoe UI"
    FAMILIES = ["Segoe UI", "Nirmala UI", "Mangal", "Arial", "sans-serif"]
    FALLBACK = '"Nirmala UI", Arial, sans-serif'
    FAMILY_MONO = "Consolas"
    FALLBACK_MONO = "Cascadia Code"

    # Sizes (px)
    SIZE_TITLE = 20
    SIZE_HEADING = 17
    SIZE_SUBHEADING = 15
    SIZE_BODY = 13
    SIZE_SMALL = 12
    SIZE_TINY = 11

    # Weights
    WEIGHT_NORMAL = "normal"
    WEIGHT_MEDIUM = "500"
    WEIGHT_SEMIBOLD = "600"
    WEIGHT_BOLD = "bold"


class Spacing:
    """Consistent spacing values (px)."""

    XXS = 2
    XS = 4
    SM = 8
    MD = 12
    LG = 16
    XL = 20
    XXL = 24
    XXXL = 32

    # Specific contexts
    PANEL_PADDING = 14
    SECTION_GAP = 16
    WIDGET_GAP = 8
    TOOLBAR_PADDING = 4
    STATUS_PADDING = 6


class Sizes:
    """Widget and icon sizing."""

    # Icons
    ICON_SM = 16
    ICON_MD = 18
    ICON_LG = 22
    ICON_XL = 28

    # Toolbar
    TOOLBAR_HEIGHT = 42
    TOOLBAR_ICON = 16

    # Navigation
    NAV_WIDTH = 224
    NAV_ITEM_HEIGHT = 34
    NAV_INDICATOR_WIDTH = 3

    # Inspector
    INSPECTOR_WIDTH = 320

    # Buttons
    BUTTON_HEIGHT = 34
    BUTTON_HEIGHT_SM = 28
    BUTTON_RADIUS = 5

    # Inputs
    INPUT_HEIGHT = 34
    COMBO_HEIGHT = 34

    # Scrollbar
    SCROLLBAR_WIDTH = 8

    # Status bar
    STATUSBAR_HEIGHT = 28


class Bg:
    WHITE = "#FFFFFF"
    PRIMARY = "#FFFFFF"
    SECONDARY = "#F8FAFC"
    INPUT = "#FFFFFF"
    CARD = "#FFFFFF"
    HOVER = "#F8FAFC"
    SELECTED = "#E8F5F4"


class Border:
    DEFAULT = "#DCE3E8"
    SUBTLE = "#E8EEF3"
    LIGHT = "#E8EEF3"
    DARK = "#CBD5E1"
    FOCUS = "#229D91"
    HOVER = "#229D91"
    BOLD = "#17212D"
    TEAL = "#229D91"
    GOLD = "#92400E"
    GOLD_SHADOW = "#E8EEF3"


class Text:
    PRIMARY = "#17212D"
    SECONDARY = "#4A5568"
    MUTED = "#71808E"
    TERTIARY = "#71808E"
    INVERSE = "#FFFFFF"
    ACCENT = "#229D91"


class Brand:
    TEAL = "#229D91"
    TEAL_LIGHT = "#E8F5F4"
    TEAL_HOVER = "#1B7E74"
    TEAL_DARK = "#17212D"
    GRAPHITE = "#17212D"
    AMBER = "#92400E"
    RED = "#991B1B"
    GOLD = "#229D91"
    GOLD_LIGHT = "#E8F5F4"
    GOLD_HOVER = "#1B7E74"
    GOLD_DARK = "#17212D"
