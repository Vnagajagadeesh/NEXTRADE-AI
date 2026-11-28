"""NEXTRADE AI - Dashboard UI & Theme Configuration."""

# Primary Color Palette (Dark Navy & Professional Teal/Blue)
THEME = {
    "bg_dark": "#0A1128",        # Deep navy background
    "bg_card": "#101F42",        # Card / Container navy
    "bg_hover": "#1C2F5E",       # Hover element color
    "accent_primary": "#00F0FF", # Vivid Cyan/Teal
    "accent_secondary": "#0077B6",# Royal Blue
    "text_primary": "#E2E8F0",   # Crisp white-slate text
    "text_secondary": "#94A3B8", # Subtle gray text
    "success": "#10B981",        # Emerald Green (Profit/Buy)
    "danger": "#EF4444",         # Red (Loss/Sell)
    "warning": "#F59E0B",        # Amber
    "neutral": "#64748B",        # Slate
    "border": "#1E293B",         # Subtle border
}

CUSTOM_CSS = f"""
<style>
    /* Dark Navy Theme Override */
    .stApp {{
        background-color: {THEME['bg_dark']};
        color: {THEME['text_primary']};
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    }}
    
    /* Sidebar Styling */
    section[data-testid="stSidebar"] {{
        background-color: #070D1E !important;
        border-right: 1px solid #1E293B;
    }}
    
    /* Metrics / Card Container */
    .metric-card {{
        background: linear-gradient(135deg, #101F42 0%, #172A59 100%);
        border: 1px solid #1E3A8A;
        border-radius: 10px;
        padding: 16px 20px;
        box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.3);
    }}
    .metric-label {{
        font-size: 0.82rem;
        text-transform: uppercase;
        letter-spacing: 0.08em;
        color: {THEME['text_secondary']};
        margin-bottom: 4px;
        font-weight: 600;
    }}
    .metric-value {{
        font-size: 1.6rem;
        font-weight: 700;
        color: #FFFFFF;
    }}
    .metric-delta-pos {{
        color: {THEME['success']};
        font-size: 0.88rem;
        font-weight: 600;
    }}
    .metric-delta-neg {{
        color: {THEME['danger']};
        font-size: 0.88rem;
        font-weight: 600;
    }}
    
    /* Signal Badges */
    .badge-buy {{
        background-color: rgba(16, 185, 129, 0.15);
        color: #10B981;
        border: 1px solid #10B981;
        padding: 4px 10px;
        border-radius: 6px;
        font-weight: 700;
        font-size: 0.82rem;
        display: inline-block;
    }}
    .badge-sell {{
        background-color: rgba(239, 68, 68, 0.15);
        color: #EF4444;
        border: 1px solid #EF4444;
        padding: 4px 10px;
        border-radius: 6px;
        font-weight: 700;
        font-size: 0.82rem;
        display: inline-block;
    }}
    .badge-hold {{
        background-color: rgba(100, 116, 139, 0.2);
        color: #CBD5E1;
        border: 1px solid #64748B;
        padding: 4px 10px;
        border-radius: 6px;
        font-weight: 600;
        font-size: 0.82rem;
        display: inline-block;
    }}
    
    /* Paper Trading Notice Banner */
    .paper-banner {{
        background: linear-gradient(90deg, #064E3B 0%, #0F766E 100%);
        border: 1px solid #059669;
        color: #A7F3D0;
        border-radius: 8px;
        padding: 10px 16px;
        font-size: 0.88rem;
        margin-bottom: 20px;
        display: flex;
        align-items: center;
        gap: 10px;
    }}
</style>
"""

DISCLAIMER_TEXT = (
    "⚠️ NEXTRADE AI IS IN STRICT PAPER-TRADING SIMULATION MODE. "
    "All executions, cash balances, and positions are simulated virtual assets with no monetary value. "
    "No connection to real brokerage accounts exists."
)
