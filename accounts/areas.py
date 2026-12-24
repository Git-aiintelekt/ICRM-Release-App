"""The menus and Settings tabs an admin may open: a super admin chooses them per admin on Settings -> Users & access.

An admin nobody configured has DEFAULT; super admins have everything. Users and Jira viewers are about products and
clients instead (releases/access.py). The frontend's list, with the names shown, is frontend/src/lib/areas.js.
"""
PAGES = ("dashboard", "jira", "repositories", "commits", "audit", "import")  # audit: the page and the Settings tab
TABS = ("users", "products", "integrations", "menu", "logos", "server")
AREAS = PAGES + TABS
DEFAULT = tuple(a for a in AREAS if a not in ("users", "products", "integrations"))


def can_open(user, *areas) -> bool:
    """Whether this admin has one of the areas."""
    if user.is_super_admin:
        return True
    return user.is_admin and not set(areas).isdisjoint(user.admin_areas)
