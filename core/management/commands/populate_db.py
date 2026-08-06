"""
python manage.py populate_db [--seed N]

Populates the database with a realistic activity history spread day-by-day
across 3 March 2026 → 7 August 2026, for a **textile & woodwork production
company** — as if two people had been working the system through the UI for
those five months.

Run order this command assumes
------------------------------
The venv and db file are deleted, `first_run.bat` is run (migrations + the
`seed` command + the per-module post-migrate seeds), and only THEN is this
command run. So it always executes against a freshly-migrated, freshly-seeded
database:
  * roles super_admin / admin / viewer and the superadmin user already exist
  * the seven sales_force statuses (Pending → Finished) already exist
  * the five production statuses (Received → On Hold) already exist
This command never resets or drops anything — there is no --reset flag. It only
uses statuses that first_run.bat seeded; it never invents its own.

What it creates
---------------
  * Two working accounts: "admin" (role: admin) and "user" (a new non-system
    "staff" role with every permission EXCEPT admin, granted through the same
    role/permission flow the admin UI uses). Both accounts are real actors —
    they both create customers, sales, leads, inventory and drive production.
  * 30 customers, 50 sales, 100 social leads, 12 inventory categories and
    500 inventory items, all themed around timber, upholstery and furniture.
  * The follow-on records the real views write: consumable stock transactions,
    location history, portable-tool checkouts/returns, sale payments, notes
    and invoices.
  * Production orders — sales that reach "On Production" flow into the
    production module exactly as the UI does it: ProdOrder + ProdTimeline on
    confirmation, status progression with timeline entries, and ProdOrderData
    filled against admin-configured form fields.
  * An AuditLog row for every one of those actions, reusing the same action
    names / target / detail strings the real views emit, plus a daily
    auth.login / auth.logout pair.
  * Notifications matching what the real views push — sale.assigned,
    lead.assigned, invoice.approved/rejected, order.confirmed,
    order.status_changed, note.added and low-stock warnings.

How the timeline works
----------------------
Records are written through a time-ordered event queue (heapq), so rows land
in the database in chronological order and each gets an explicit timestamp
inside working hours (08:00–18:00) on a working day. An event can schedule its
own follow-ups — a status change, a production confirmation, a restock — which
is what keeps cause and effect in the right order.

Django's auto_now_add / auto_now columns ignore any value passed to create(),
so timestamps are applied with a follow-up queryset .update(); see _stamp().
"""
import heapq
import itertools
import random
from datetime import datetime, timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone


# ── Timeline bounds ───────────────────────────────────────────────────────────
START = datetime(2026, 3, 3, 8, 0, 0)
END   = datetime(2026, 8, 7, 18, 0, 0)

WORK_START_HOUR = 8
WORK_END_HOUR   = 18

# Source IPs the fake sessions come from, so audit rows aren't all 127.0.0.1.
OFFICE_IPS = ["192.168.1.14", "192.168.1.27", "192.168.1.41", "10.0.0.8"]


def _aware(dt):
    """Attach the project timezone when USE_TZ is on (Django 5 defaults to True)."""
    if settings.USE_TZ and timezone.is_naive(dt):
        return timezone.make_aware(dt, timezone.get_current_timezone())
    return dt


def _working_days(start, end):
    """Every date in [start, end] except Sundays — the workshop is closed then."""
    days, cur, last = [], start.date(), end.date()
    while cur <= last:
        if cur.weekday() != 6:
            days.append(cur)
        cur += timedelta(days=1)
    return days


def _at(day, lo=WORK_START_HOUR, hi=WORK_END_HOUR - 1):
    """A random aware timestamp on `day`, inside working hours."""
    return _aware(datetime(
        day.year, day.month, day.day,
        random.randint(lo, hi), random.randint(0, 59), random.randint(0, 59),
    ))


def _stamp(obj, **fields):
    """
    Overwrite auto_now_add / auto_now columns after the fact.

    Passing created_at to objects.create() is silently ignored for those
    fields, so every record here is created first and then back-dated with a
    direct .update(). The in-memory instance is updated too, so callers can
    keep using `obj.created_at` afterwards.
    """
    type(obj).objects.filter(pk=obj.pk).update(**fields)
    for name, value in fields.items():
        setattr(obj, name, value)
    return obj


def _pick_days(days, count):
    """`count` days sampled (with repeats) from `days`, chronologically sorted."""
    return sorted(random.choice(days) for _ in range(count))


# ── Audit / notification writers ──────────────────────────────────────────────
# These wrap core.audit.log_action and core.notifications.notify_user so the
# generated rows are identical to what those helpers produce, then back-date the
# auto_now_add timestamp. They deliberately do NOT swallow exceptions the way the
# originals do — inside this command a failure is a bug worth seeing.

def audit(user, action, when, *, target="", detail="", ip=None):
    from core.models import AuditLog
    row = AuditLog.objects.create(
        user=user,
        username=user.username if user else "",
        action=action,
        target=target,
        detail=detail,
        ip_address=ip or random.choice(OFFICE_IPS),
    )
    return _stamp(row, timestamp=when)


def notify(user, message, when, *, module="core", verb="", link="", level="info"):
    """
    One notification, back-dated to `when`.

    is_read is derived from age: anything older than a week is marked read,
    which is what a real inbox looks like — a handful of unread items at the top
    and a long read history below.
    """
    from core.models import Notification
    if user is None:
        return None
    row = Notification.objects.create(
        user=user,
        module_slug=module,
        verb=verb,
        message=message[:255],
        link=link,
        level=level,
    )
    read_cutoff = _aware(END) - timedelta(days=7)
    return _stamp(row, created_at=when, is_read=when < read_cutoff)


# ── Domain data: a textile & woodwork production company ───────────────────────
# Everything below is deliberately hand-picked so the generated rows read like a
# real furniture/upholstery workshop's records rather than lorem-ipsum. Customer
# names mix walk-in individuals with trade accounts (hotels, contractors,
# interior studios) the way a Sri Lankan furniture maker's book actually looks.

CUSTOMER_COMPANIES = [
    "Serendib Interiors", "Ceylon Timber & Craft", "Ranmal Furniture House",
    "Lanka Hospitality Group", "Cinnamon Grand Procurement", "Araliya Resorts",
    "Kandy Woodworks", "Colombo Contract Furnishing", "Villa Décor Studio",
    "Heritage Hotels Ltd", "Nawaloka Interiors", "Silverline Upholstery",
    "Mahogany House", "Teak Tree Living", "Orient Furnishers",
]

CUSTOMER_INDIVIDUALS = [
    "Nimal Perera", "Kamala Fernando", "Sunil Rajapaksa", "Anoma Wickramasinghe",
    "Dilshan Jayawardena", "Priya Gunasekara", "Roshan Silva", "Tharindu Bandara",
    "Malini Dissanayake", "Chaminda Herath", "Ishara Kariyawasam", "Nuwan Ekanayake",
    "Sanduni Amarasinghe", "Kasun Weerasinghe", "Fathima Rizwan",
]

CUSTOMER_CITIES = [
    "Colombo", "Kandy", "Galle", "Negombo", "Kurunegala", "Matara",
    "Nugegoda", "Dehiwala", "Battaramulla", "Moratuwa",
]

# Sale line items — the things this workshop actually builds and sells. Prices
# are LKR (the sales_force CURRENCY), unit prices roughly market-plausible.
PRODUCTS = [
    ("6-Seater Teak Dining Set",        185000),
    ("Mahogany Wardrobe (3-door)",      142000),
    ("Upholstered 3+2 Sofa Set",        265000),
    ("King Bed Frame — Solid Teak",     128000),
    ("Office Executive Desk",            96000),
    ("Custom Kitchen Cabinetry (lm)",    54000),
    ("Rattan Lounge Chair (pair)",       72000),
    ("Reception Counter — Plywood/Veneer", 88000),
    ("Curtain & Drapery Set (room)",     38000),
    ("Cushion & Upholstery Refit",       26000),
    ("Bookshelf — Nedun 5-tier",         61000),
    ("Hotel Room Furniture Package",    420000),
    ("Coffee Table — Live-edge Slab",    47000),
    ("Dining Chairs (set of 6)",         78000),
    ("TV Console — Walnut Finish",       69000),
]

# Free-text notes staff leave on sales — short, human, occasionally terse.
SALE_NOTES = [
    "Customer wants a matte polish finish, not gloss.",
    "Confirmed teak from the March timber lot.",
    "Client requested delivery before the wedding on the 20th.",
    "Upholstery fabric to be selected from the linen swatch book.",
    "Advance received in cash, balance on delivery.",
    "Site measurement done — cabinet run is 3.2m.",
    "Awaiting foam density confirmation from workshop.",
    "Customer approved the veneer sample.",
    "Rescheduled fitting to next week per client.",
    "Add extra coat of sealant for the humid coastal site.",
]

# Notes staff leave on production orders.
PROD_NOTES = [
    "Timber cut and planed, moving to joinery.",
    "Frame assembled, sanding in progress.",
    "Upholstery team fitting foam and fabric today.",
    "First coat of polish applied, drying overnight.",
    "Minor gap on the left door — reworking the hinge.",
    "Passed workshop QC, ready for final polish.",
    "Waiting on hardware delivery (handles).",
    "Client-requested change: darker stain, redoing sample.",
]

# ── Social-leads themed data ───────────────────────────────────────────────────
LEAD_DESCRIPTIONS = [
    "Saw the teak dining sets on Instagram, wants a quote.",
    "Asked about custom wardrobe pricing via WhatsApp.",
    "Interested in reupholstering an old sofa set.",
    "Hotel refurb enquiry — 12 rooms, bulk furniture.",
    "Wants curtains and blinds for a new apartment.",
    "Enquiry about live-edge coffee tables from the FB ad.",
    "Looking for office desks for a small startup.",
    "Referral from a past client, kitchen cabinetry.",
    "Saw the workshop reel on TikTok, general enquiry.",
    "Wants a matching bed frame and side tables.",
]

LEAD_NOTES = [
    "Called back, no answer — will retry tomorrow.",
    "Sent the catalogue over WhatsApp.",
    "Wants to visit the showroom this weekend.",
    "Budget is tight, quoted the plywood range.",
    "Very keen, asked for a site visit.",
    "Following up after the festival season.",
    "Shared fabric swatches, waiting on choice.",
    "Not ready yet, follow up next month.",
]

# ── Inventory themed data ───────────────────────────────────────────────────────
# 12 categories spanning the three item types this workshop tracks: fixed assets
# (machines/fixtures), portable tools (that leave and come back), and consumable
# stock (timber, fabric, hardware, finishes that get used up).
CATEGORY_SEED = [
    # (name, prefix, description, dominant item_type)
    ("Timber Stock",        "TMB", "Sawn and seasoned timber — teak, mahogany, nedun", "consumable"),
    ("Board & Panel",       "BRD", "Plywood, MDF, particle board and veneer sheets",   "consumable"),
    ("Upholstery Fabric",   "FAB", "Linen, cotton, velvet and leatherette rolls",      "consumable"),
    ("Foam & Filling",      "FOM", "Foam sheets, fibre fill and webbing",              "consumable"),
    ("Adhesives & Finish",  "FIN", "Glue, sealant, stain, polish and thinner",          "consumable"),
    ("Fasteners & Hardware","HDW", "Screws, hinges, handles, runners and brackets",     "consumable"),
    ("Hand Tools",          "HTL", "Chisels, planes, mallets and hand saws",            "portable"),
    ("Power Tools",         "PTL", "Drills, routers, sanders and circular saws",        "portable"),
    ("Measuring & Marking", "MSR", "Tapes, squares, gauges and levels",                 "portable"),
    ("Machinery",           "MCH", "Fixed workshop machines — table saw, planer, lathe","fixed"),
    ("Workshop Fixtures",   "FIX", "Workbenches, clamping tables and racks",            "fixed"),
    ("Showroom Furniture",  "SHR", "Display pieces and showroom fittings",              "fixed"),
]

# Item-name pools keyed by category prefix, so generated items sound real.
ITEM_NAMES = {
    "TMB": ["Teak Plank 2x6", "Mahogany Board 1x8", "Nedun Beam 3x3", "Teak Log Section", "Jak Wood Plank"],
    "BRD": ["Plywood Sheet 18mm", "MDF Board 12mm", "Veneer Sheet Teak", "Particle Board 16mm", "Marine Ply 12mm"],
    "FAB": ["Linen Roll — Beige", "Velvet Roll — Navy", "Cotton Canvas Roll", "Leatherette — Tan", "Upholstery Linen — Grey"],
    "FOM": ["High-Density Foam 4in", "Fibre Fill Bag", "Elastic Webbing Roll", "Foam Sheet 2in", "Seat Cushion Foam"],
    "FIN": ["Wood Glue 5L", "PU Sealant Can", "Teak Stain 4L", "Melamine Polish", "Thinner 4L"],
    "HDW": ["Wood Screws 2in (box)", "Concealed Hinges (pk)", "Cabinet Handles", "Drawer Runners (pair)", "L-Brackets (pk)"],
    "HTL": ["Bevel-Edge Chisel", "Jack Plane No.5", "Wooden Mallet", "Tenon Saw", "Card Scraper"],
    "PTL": ["Cordless Drill", "Palm Router", "Orbital Sander", "Circular Saw", "Jigsaw"],
    "MSR": ["Steel Tape 8m", "Combination Square", "Marking Gauge", "Spirit Level 600mm", "Digital Caliper"],
    "MCH": ["Table Saw", "Thickness Planer", "Wood Lathe", "Band Saw", "Spindle Moulder"],
    "FIX": ["Assembly Workbench", "Clamping Table", "Timber Storage Rack", "Finishing Booth Bench", "Tool Wall Panel"],
    "SHR": ["Showroom Display Sofa", "Showroom Dining Set", "Reception Desk (display)", "Sample Wardrobe", "Showroom Coffee Table"],
}

CONSUMABLE_UNITS = {
    "TMB": "board", "BRD": "sheet", "FAB": "m", "FOM": "sheet",
    "FIN": "can", "HDW": "box",
}

# Controlled location list — rooms/areas in the workshop and showroom.
LOCATIONS = [
    "Main Workshop", "Timber Store", "Machine Bay", "Joinery Section",
    "Upholstery Room", "Finishing Booth", "Showroom Floor", "Loading Dock",
    "Tool Room", "Office Store",
]

# Purposes a portable tool gets checked out for.
CHECKOUT_PURPOSES = [
    "On-site fitting at client premises",
    "Delivery and assembly job",
    "Site measurement visit",
    "Repair callout",
    "Off-site installation",
]


# @@CHUNK@@
