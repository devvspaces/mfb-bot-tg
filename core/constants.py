# core/constants.py

BOT_VERSION = "v1.0.0"

# Menus
MEMBER_MENU = """👤 *MFB Member Menu*
/learn_finances - Access our curriculum
/certify - Complete Financial Literacy test
/dashboard - View your dashboard
/upgrade - Increase your ETC Fee
/my_profile - View your active profile
/profile <message> - Add/update your profile
/search <keyword> <location> - Find professional services
/clear_profile - Delete your profile
/financial_health - Check your financial status
/start - Show this menu.
/renew - Renew your annual ETC Fee
/about - Learn about MFB Community
/report @username <reason> - Report
/delete_my_data - Starts deletion process
/cancel_deletion - Stops deletion process
"""

GROUP_ADMIN_MENU = """👑 *Group Admin Menu*
/broadcast <message> - To bot users
/broadcast_weekly - Setup schedule
/stop_broadcast_weekly - Cancel schedule
"""

BOT_ADMIN_MENU = """🛡️ *Bot Admin Menu*
/setup_group - Initial setup for a group
/add_me - Add yourself to the database
/export_members - Export members list
/export_progress - Education progress
/export_insights - Analytics data
/export_activity - All admin activites
/delete_user @username - Erase data
/system_stats - View Statistics
"""

# Referrals
REFERRAL_TIERS = {
    5: "Circle Builder 🟠",
    12: "Bridge Builder 🟡",
    24: "Clan Creator 🟢",
    72: "Tribe Master 🔵",
    144: "Backbone Legend 🟣"
}

REFERRAL_TIER_KEYS = [
    (5, 'referrals_circle_builder'),
    (12, 'referrals_bridge_builder'),
    (24, 'referrals_clan_creator'),
    (72, 'referrals_tribe_master'),
    (144, 'referrals_backbone_legend'),
]

REFERRAL_TIER_NAMES = {
    "certified": "Certified 🎓",
    "circle_builder": "Circle Builder 🟠",
    "bridge_builder": "Bridge Builder 🟡",
    "clan_creator": "Clan Creator 🟢",
    "tribe_master": "Tribe Master 🔵",
    "backbone_legend": "Backbone Legend 🟣"
}

# 📌 Master Subscription Settings
SUBSCRIPTION_DURATION_DAYS = 365  # 1 year

MAX_TOTAL_REFERRAL_PERCENT = 0.50

COUNTRY_CURRENCY_SYMBOLS = {
    "AF": ("Afghanistan", "؋"),
    "AL": ("Albania", "L"),
    "DZ": ("Algeria", "د.ج"),
    "AO": ("Angola", "Kz"),
    "AR": ("Argentina", "$"),
    "AM": ("Armenia", "֏"),
    "AU": ("Australia", "$"),
    "AT": ("Austria", "€"),
    "AZ": ("Azerbaijan", "₼"),
    "BH": ("Bahrain", ".د.ب"),
    "BD": ("Bangladesh", "৳"),
    "BY": ("Belarus", "Br"),
    "BE": ("Belgium", "€"),
    "BJ": ("Benin", "CFA"),
    "BT": ("Bhutan", "Nu."),
    "BO": ("Bolivia", "Bs."),
    "BA": ("Bosnia and Herzegovina", "KM"),
    "BW": ("Botswana", "P"),
    "BR": ("Brazil", "R$"),
    "BN": ("Brunei", "$"),
    "BG": ("Bulgaria", "лв"),
    "BF": ("Burkina Faso", "CFA"),
    "BI": ("Burundi", "FBu"),
    "KH": ("Cambodia", "៛"),
    "CM": ("Cameroon", "CFA"),
    "CA": ("Canada", "$"),
    "CV": ("Cape Verde", "$"),
    "CF": ("Central African Republic", "CFA"),
    "TD": ("Chad", "CFA"),
    "CL": ("Chile", "$"),
    "CN": ("China", "¥"),
    "CO": ("Colombia", "$"),
    "KM": ("Comoros", "CF"),
    "CD": ("Congo (DRC)", "FC"),
    "CG": ("Congo (Republic)", "CFA"),
    "CR": ("Costa Rica", "₡"),
    "HR": ("Croatia", "€"),
    "CU": ("Cuba", "$"),
    "CY": ("Cyprus", "€"),
    "CZ": ("Czech Republic", "Kč"),
    "DK": ("Denmark", "kr"),
    "DJ": ("Djibouti", "Fdj"),
    "DO": ("Dominican Republic", "RD$"),
    "EC": ("Ecuador", "$"),
    "EG": ("Egypt", "£"),
    "SV": ("El Salvador", "$"),
    "GQ": ("Equatorial Guinea", "CFA"),
    "ER": ("Eritrea", "Nkf"),
    "EE": ("Estonia", "€"),
    "ET": ("Ethiopia", "Br"),
    "FJ": ("Fiji", "$"),
    "FI": ("Finland", "€"),
    "FR": ("France", "€"),
    "GA": ("Gabon", "CFA"),
    "GM": ("Gambia", "D"),
    "GE": ("Georgia", "₾"),
    "DE": ("Germany", "€"),
    "GH": ("Ghana", "₵"),
    "GR": ("Greece", "€"),
    "GT": ("Guatemala", "Q"),
    "GN": ("Guinea", "FG"),
    "GW": ("Guinea-Bissau", "CFA"),
    "GY": ("Guyana", "$"),
    "HT": ("Haiti", "G"),
    "HN": ("Honduras", "L"),
    "HU": ("Hungary", "Ft"),
    "IS": ("Iceland", "kr"),
    "IN": ("India", "₹"),
    "ID": ("Indonesia", "Rp"),
    "IR": ("Iran", "﷼"),
    "IQ": ("Iraq", "ع.د"),
    "IE": ("Ireland", "€"),
    "IL": ("Israel", "₪"),
    "IT": ("Italy", "€"),
    "CI": ("Ivory Coast", "CFA"),
    "JM": ("Jamaica", "$"),
    "JP": ("Japan", "¥"),
    "JO": ("Jordan", "د.ا"),
    "KZ": ("Kazakhstan", "₸"),
    "KE": ("Kenya", "KSh"),
    "KI": ("Kiribati", "$"),
    "KP": ("North Korea", "₩"),
    "KR": ("South Korea", "₩"),
    "KW": ("Kuwait", "د.ك"),
    "KG": ("Kyrgyzstan", "с"),
    "LA": ("Laos", "₭"),
    "LV": ("Latvia", "€"),
    "LB": ("Lebanon", "ل.ل"),
    "LS": ("Lesotho", "L"),
    "LR": ("Liberia", "$"),
    "LY": ("Libya", "ل.د"),
    "LT": ("Lithuania", "€"),
    "LU": ("Luxembourg", "€"),
    "MG": ("Madagascar", "Ar"),
    "MW": ("Malawi", "MK"),
    "MY": ("Malaysia", "RM"),
    "MV": ("Maldives", "Rf"),
    "ML": ("Mali", "CFA"),
    "MT": ("Malta", "€"),
    "MR": ("Mauritania", "UM"),
    "MU": ("Mauritius", "₨"),
    "MX": ("Mexico", "$"),
    "MD": ("Moldova", "L"),
    "MN": ("Mongolia", "₮"),
    "ME": ("Montenegro", "€"),
    "MA": ("Morocco", "د.م."),
    "MZ": ("Mozambique", "MT"),
    "MM": ("Myanmar", "K"),
    "NA": ("Namibia", "$"),
    "NP": ("Nepal", "₨"),
    "NL": ("Netherlands", "€"),
    "NZ": ("New Zealand", "$"),
    "NI": ("Nicaragua", "C$"),
    "NE": ("Niger", "CFA"),
    "NG": ("Nigeria", "₦"),
    "NO": ("Norway", "kr"),
    "OM": ("Oman", "ر.ع."),
    "PK": ("Pakistan", "₨"),
    "PA": ("Panama", "B/."),
    "PG": ("Papua New Guinea", "K"),
    "PY": ("Paraguay", "₲"),
    "PE": ("Peru", "S/"),
    "PH": ("Philippines", "₱"),
    "PL": ("Poland", "zł"),
    "PT": ("Portugal", "€"),
    "QA": ("Qatar", "ر.ق"),
    "RO": ("Romania", "lei"),
    "RU": ("Russia", "₽"),
    "RW": ("Rwanda", "FRw"),
    "SA": ("Saudi Arabia", "﷼"),
    "SN": ("Senegal", "CFA"),
    "RS": ("Serbia", "дин"),
    "SC": ("Seychelles", "₨"),
    "SL": ("Sierra Leone", "Le"),
    "SG": ("Singapore", "$"),
    "SK": ("Slovakia", "€"),
    "SI": ("Slovenia", "€"),
    "SO": ("Somalia", "Sh"),
    "ZA": ("South Africa", "R"),
    "ES": ("Spain", "€"),
    "LK": ("Sri Lanka", "Rs"),
    "SD": ("Sudan", "ج.س."),
    "SR": ("Suriname", "$"),
    "SZ": ("Eswatini", "E"),
    "SE": ("Sweden", "kr"),
    "CH": ("Switzerland", "CHF"),
    "SY": ("Syria", "£S"),
    "TW": ("Taiwan", "$"),
    "TJ": ("Tajikistan", "ЅМ"),
    "TZ": ("Tanzania", "TSh"),
    "TH": ("Thailand", "฿"),
    "TG": ("Togo", "CFA"),
    "TT": ("Trinidad and Tobago", "$"),
    "TN": ("Tunisia", "د.ت"),
    "TR": ("Turkey", "₺"),
    "TM": ("Turkmenistan", "m"),
    "UG": ("Uganda", "USh"),
    "UA": ("Ukraine", "₴"),
    "AE": ("United Arab Emirates", "د.إ"),
    "GB": ("United Kingdom", "£"),
    "US": ("United States", "$"),
    "UY": ("Uruguay", "$"),
    "UZ": ("Uzbekistan", "сўм"),
    "VE": ("Venezuela", "Bs."),
    "VN": ("Vietnam", "₫"),
    "YE": ("Yemen", "﷼"),
    "ZM": ("Zambia", "ZK"),
    "ZW": ("Zimbabwe", "$"),
}
