"""
Antordrishti Theme Configuration
Centralized color palette, font configuration, and spacing constants.
Light / White Forensic Workstation Aesthetic with Restrained Gold Accents.
"""


class Colors:
    """Application color palette — professional light forensic theme."""

    # Backgrounds
    BACKGROUND = "#F5F7FA"
    CANVAS = "#FFFFFF"
    PANEL = "#FFFFFF"
    PANEL_ALT = "#F5F7FA"
    HOVER = "#F5F7FA"
    SELECTED = "#F4F0E7"
    PRESSED = "#F8F3E9"

    # Borders & Separators (Subtle & clean, eliminating harsh 2px black boxes)
    BORDER = "#D5DCE5"
    BORDER_LIGHT = "#E5E9EF"
    BORDER_DARK = "#CBD5E1"
    BORDER_FOCUS = "#A77B35"
    SEPARATOR = "#E5E9EF"

    # Text (Dark Charcoal hierarchy)
    TEXT_PRIMARY = "#202B3C"
    TEXT_SECONDARY = "#64748B"
    TEXT_TERTIARY = "#94A3B8"
    TEXT_DISABLED = "#CBD5E1"
    TEXT_INVERSE = "#FFFFFF"

    # Restrained Forensic Muted Bronze / Gold Accent System
    ACCENT = "#A77B35"
    ACCENT_GOLD = "#A77B35"
    ACCENT_HOVER = "#896126"
    ACCENT_LIGHT = "#F8F3E9"
    ACCENT_SUBTLE = "#F4F0E7"
    ACCENT_DARK = "#78350F"

    # Navigation
    NAV_INDICATOR = "#A77B35"
    NAV_SELECTED_BG = "#F4F0E7"

    # Status Indicators (Forensic Precision)
    SUCCESS = "#16A34A"
    SUCCESS_LIGHT = "#DCFCE7"
    WARNING = "#D97706"
    WARNING_LIGHT = "#FEF3C7"
    ERROR = "#DC2626"
    ERROR_LIGHT = "#FEE2E2"
    INFO = "#2563EB"
    INFO_LIGHT = "#EFF6FF"

    # Evidence States
    EVIDENCE_ORIGINAL = "#2563EB"
    EVIDENCE_WORKING = "#D97706"
    EVIDENCE_FINDING = "#DC2626"
    EVIDENCE_VERIFIED = "#16A34A"

    # Toolbar & Menus
    TOOLBAR_BG = "#FFFFFF"
    TOOLBAR_BORDER = "#E2E8F0"

    # Status Bar
    STATUSBAR_BG = "#F8FAFC"
    STATUSBAR_BORDER = "#E2E8F0"

    # Backward compatibility aliases
    ACCENT_TEAL = "#B08D3A"
    ACCENT_TEAL_LIGHT = "#FAF4E6"


class Fonts:
    """Font configuration."""

    FAMILY = "Segoe UI"
    FALLBACK = "Arial"
    FAMILY_MONO = "Consolas"
    FALLBACK_MONO = "Courier New"

    # Sizes (px) — increased by +1 to +2 for improved readability and alignment
    SIZE_TITLE = 20
    SIZE_HEADING = 18
    SIZE_SUBHEADING = 15
    SIZE_BODY = 14
    SIZE_SMALL = 13
    SIZE_TINY = 12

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
    TOOLBAR_HEIGHT = 46
    TOOLBAR_ICON = 18

    # Navigation
    NAV_WIDTH = 240
    NAV_ITEM_HEIGHT = 38
    NAV_INDICATOR_WIDTH = 3

    # Inspector
    INSPECTOR_WIDTH = 320

    # Buttons
    BUTTON_HEIGHT = 34
    BUTTON_HEIGHT_SM = 28
    BUTTON_RADIUS = 6

    # Inputs
    INPUT_HEIGHT = 34
    COMBO_HEIGHT = 34

    # Scrollbar
    SCROLLBAR_WIDTH = 9

    # Status bar
    STATUSBAR_HEIGHT = 32


class Bg:
    WHITE = "#FFFFFF"
    PRIMARY = "#FFFFFF"
    SECONDARY = "#F5F7FA"
    INPUT = "#FFFFFF"
    CARD = "#FFFFFF"
    HOVER = "#F5F7FA"
    SELECTED = "#F4F0E7"


class Border:
    DEFAULT = "#D5DCE5"
    SUBTLE = "#E5E9EF"
    LIGHT = "#E5E9EF"
    DARK = "#CBD5E1"
    FOCUS = "#A77B35"
    HOVER = "#A77B35"
    BOLD = "#202B3C"
    GOLD = "#A77B35"
    GOLD_SHADOW = "#E5E9EF"


class Text:
    PRIMARY = "#202B3C"
    SECONDARY = "#64748B"
    MUTED = "#94A3B8"
    TERTIARY = "#94A3B8"
    INVERSE = "#FFFFFF"


class Brand:
    GOLD = "#A77B35"
    GOLD_LIGHT = "#F8F3E9"
    GOLD_HOVER = "#896126"
    GOLD_DARK = "#78350F"
