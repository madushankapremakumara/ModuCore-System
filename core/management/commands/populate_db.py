"""
python manage.py populate_db [--seed N]

Populates the database with a realistic activity history spread day-by-day
across 5 June 2026 → 9 August 2026, for a **textile & woodwork production
company** — as if five people had been working the system through the UI for
those two months.

Run order this command assumes
------------------------------
The venv and db file are NOT deleted. `first_run.bat` must already have been run
(migrations + the `seed` command + the per-module post-migrate seeds), and only
THEN is this command run. So it always executes against a freshly-migrated,
freshly-seeded database:
  * roles super_admin / admin / viewer and the superadmin user already exist
  * the seven sales_force statuses (Pending → Finished) already exist
  * the five production statuses (Received → On Hold) already exist
  * inter_com message types and General channel already exist
This command never resets or drops anything — there is no --reset flag. It only
uses statuses that first_run.bat seeded; it never invents its own.

What it creates
---------------
  * Five working accounts:
      - admin01, admin02 (role: admin, password: Admin@1234)
      - user01, user02, user03 (role: viewer, password: User@1234)
    Both admins and viewers are real actors — they all create customers, sales,
    leads, inventory and drive production. Each has a login/logout history and a
    populated `last_login`.
  * Company bank accounts (SfBankAccount) that payments are actually paid into,
    one of which is deactivated part-way through the period.
  * 40 customers spread across the period, 0-4 sales each.
  * Every sale walks a real state machine rather than teleporting to the end:
        Pending → Quotation → Confirmed → [On Design] → On Production
                → Fully Paid → Finished
    with the matching production order walking
        Received → In Progress → [On Hold → In Progress] → Quality Check
                 → Completed
    Sales drop out at every stage — stale enquiries stay on Pending, lost quotes
    stay on Quotation, work in the shop sits on On Production. Nothing is
    fast-forwarded past 9 Aug 2026.
  * Money, which is the point of the rewrite:
      - a proforma **deposit invoice** is raised on confirmation and approved
        (or rejected and re-raised) by an admin,
      - a deposit payment is recorded against it,
      - optional progress payments during production,
      - a **final invoice** once production completes, then the balance payment.
    A sale flips to **"Fully Paid" only when the payment rows actually clear the
    balance** — exactly the rule modules/sales_force/views/payments.py applies —
    and it only reaches **"Finished" after that**, on delivery. Production being
    done is no longer enough on its own.
  * "Payment slips": there is no PaymentSlip model in this codebase. The two
    printable money artefacts that DO exist are SfInvoice (rendered by
    invoice_print.html) and the per-payment `reference` receipt number, so both
    are populated — proforma + final invoices with the pending/approved/rejected
    lifecycle, and RCPT-nnnn-n references on every payment row.
  * ~110 social leads that progress through contacted → interested / follow_up
    and end at converted or lost, with per-lead notes.
  * ~160 inventory items across 12 categories and 10 real InvLocation rows —
    stocked up early in the period, then genuinely consumed by production
    (usage transactions), moved between locations, and checked out / returned
    as tools. Stock movements are buffered and replayed oldest-first, so each
    line's running quantity_after is correct at every point in its history, a
    line that crosses its reorder point raises the low stock alert there and
    then, and the purchase order lands a few days later.
  * Inter-com: four channels, threaded replies, announcements, direct
    conversations and read receipts.
  * Audit rows using the same action names and detail strings the real views
    write, and notifications in both the core and sales_force inboxes.

How the timeline works
----------------------
Every row is created then explicitly back-dated. Timestamps are always pushed
through _at()/_advance(), which clamp to working hours on a working day:
  - Monday-Friday: 08:00–17:00
  - Saturday: 10:00–15:00
  - Sunday: closed (no records)
_advance() also guarantees a follow-up is strictly later than the thing it
follows, and returns None once the timeline would run past END — that None is
what makes a record simply stop part-way through its lifecycle instead of being
invented into the future.

Django's auto_now_add / auto_now columns ignore any value passed to create(),
so timestamps are applied with a follow-up queryset .update(); see _stamp().
"""
import random
from datetime import datetime, timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Sum
from django.utils import timezone


# ── Timeline bounds ───────────────────────────────────────────────────────────
START = datetime(2026, 6, 5, 8, 0, 0)
END   = datetime(2026, 8, 9, 17, 0, 0)

# Source IPs the fake sessions come from, so audit rows aren't all 127.0.0.1.
OFFICE_IPS = ["192.168.1.14", "192.168.1.27", "192.168.1.41", "10.0.0.8"]


# ── Time helpers ──────────────────────────────────────────────────────────────

def _aware(dt):
    """Attach the project timezone when USE_TZ is on (Django 5 defaults to True)."""
    if settings.USE_TZ and timezone.is_naive(dt):
        return timezone.make_aware(dt, timezone.get_current_timezone())
    return dt


def _working_days(start, end):
    """
    Return all valid working dates from start to end.
    Monday to Friday and Saturday are working days. Sunday is excluded.
    """
    days = []
    current = start.date()
    last = end.date()

    while current <= last:
        if current.weekday() != 6:  # Exclude Sunday
            days.append(current)
        current += timedelta(days=1)

    return days


def _open_close(day):
    """Opening and closing datetimes for a working date. Saturday is a half day."""
    lo, hi = (10, 15) if day.weekday() == 5 else (8, 17)
    return (
        _aware(datetime(day.year, day.month, day.day, lo, 0, 0)),
        _aware(datetime(day.year, day.month, day.day, hi, 0, 0)),
    )


def _at(day, after=None):
    """
    A random timestamp inside working hours on `day`.

    When `after` is supplied the result is guaranteed to be strictly later than
    it, so a follow-up action can never be stamped before the thing it follows.
    Returns None when there is no room left in that day — the caller is expected
    to roll on to the next working morning.
    """
    open_dt, close_dt = _open_close(day)
    earliest = open_dt
    if after is not None and after >= earliest:
        earliest = after + timedelta(minutes=random.randint(4, 50))
    span = int((close_dt - earliest).total_seconds())
    if span < 1:
        return None
    return earliest + timedelta(seconds=random.randint(0, span - 1))


def _next_working_day(after_date):
    """Return the next working day after the given date, skipping Sundays."""
    current = after_date.date() if hasattr(after_date, "date") else after_date
    current = current + timedelta(days=1)
    while current.weekday() == 6:  # Skip Sunday
        current += timedelta(days=1)
    return current


def _advance(when, lo_days, hi_days):
    """
    A working-hours timestamp `lo_days`-`hi_days` days after `when`.

    lo_days=0 means "later the same working day", rolling to the next morning if
    the day is already over. Returns None once the result would fall past END —
    callers treat that as "this record's story ends here", which is what leaves
    orders sitting realistically mid-flight at the end of the period.
    """
    if when is None:
        return None
    day = when.date() + timedelta(days=random.randint(lo_days, hi_days))
    while day.weekday() == 6:
        day += timedelta(days=1)
    ts = _at(day, after=when)
    if ts is None:
        day = _next_working_day(day)
        ts = _at(day)
    if ts is None or ts > _aware(END):
        return None
    return ts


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
    if when is None:
        return None
    row = AuditLog.objects.create(
        user=user,
        username=user.username if user else "",
        action=action,
        target=target[:200],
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
    if user is None or when is None:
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


def sf_notify(user, message, when, *, link="", verb="", level="info"):
    """
    Mirror modules/sales_force/helpers.notify(): the sales_force module writes
    BOTH its own SfNotification row (which drives the unread badge in the sales
    UI) and a core Notification. The old populator only ever wrote the core one,
    so that badge sat permanently at zero.
    """
    from modules.sales_force.models import SfNotification
    if user is None or when is None:
        return None
    row = SfNotification.objects.create(user=user, message=message[:255], link=link)
    read_cutoff = _aware(END) - timedelta(days=7)
    _stamp(row, created_at=when, is_read=when < read_cutoff)
    return notify(user, message, when, module="sales_force", verb=verb, link=link, level=level)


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
    "Elegance Living (Pvt) Ltd", "Beira Interiors", "Palm Grove Villas",
    "Sapphire Residencies", "Wood & Weave Co.", "Galle Fort Hospitality",
    "Anura Timber Traders", "Lotus Contract Interiors", "Sethma Furniture Mart",
]

CUSTOMER_INDIVIDUALS = [
    "Nimal Perera", "Kamala Fernando", "Sunil Rajapaksa", "Anoma Wickramasinghe",
    "Dilshan Jayawardena", "Priya Gunasekara", "Roshan Silva", "Tharindu Bandara",
    "Malini Dissanayake", "Chaminda Herath", "Ishara Kariyawasam", "Nuwan Ekanayake",
    "Sanduni Amarasinghe", "Kasun Weerasinghe", "Fathima Rizwan",
    "Ruwan Athukorala", "Shanika Perera", "Janaka Wijesooriya",
    "Amali Senanayake", "Buddhika Ratnayake", "Hasitha Peiris",
    "Nadeeka Liyanage", "Mohamed Farook", "Chathura Abeywardena",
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

# Notes staff leave on production orders, keyed to the stage they belong to so a
# timeline reads as a sequence rather than a shuffle of unrelated remarks.
PROD_NOTES = {
    "Received": [
        "Order received from sales. Cutting list being prepared.",
        "Order received. Awaiting timber issue from the store.",
        "Received — drawings checked against the sale sheet.",
    ],
    "In Progress": [
        "Timber cut and planed, moving to joinery.",
        "Frame assembled, sanding in progress.",
        "Upholstery team fitting foam and fabric today.",
        "First coat of polish applied, drying overnight.",
        "Carcass complete, fitting hardware next.",
    ],
    "On Hold": [
        "Waiting on hardware delivery (handles) — on hold.",
        "Client-requested change: darker stain, redoing sample. On hold.",
        "Held pending balance confirmation from the client.",
    ],
    "Quality Check": [
        "Moved to QC — checking joints, alignment and finish.",
        "QC in progress, minor gap on the left door being reworked.",
        "Passed workshop QC, ready for final polish.",
    ],
    "Completed": [
        "Production completed. Packed and ready for dispatch.",
        "Completed and signed off by the workshop supervisor.",
        "Finished, wrapped and staged at the loading dock.",
    ],
}

# Values used to fill the configurable production form (ProdOrderData).
PROD_FORM_FIELDS = [
    # (field_name, field_label, field_type, options, is_required, sort_order)
    ("timber_type",       "Timber / Material",    "select",
     "Teak,Mahogany,Nedun,Jak,Rubberwood,Plywood,MDF", True, 1),
    ("finish_type",       "Finish",               "select",
     "Melamine Matte,Melamine Gloss,PU Matte,NC Lacquer,Oil Finish", True, 2),
    ("dimensions_mm",     "Dimensions (mm)",      "text",     "", True,  3),
    ("fabric_code",       "Upholstery Fabric",    "text",     "", False, 4),
    ("assigned_carpenter", "Assigned Carpenter",  "select",
     "W. Jayasena,M. Silva,K. Ranatunga,S. Pathirana,T. Fernando", True, 5),
    ("target_dispatch",   "Target Dispatch Date", "date",     "", False, 6),
    ("workshop_notes",    "Workshop Notes",       "textarea", "", False, 7),
]

FABRIC_CODES = ["LIN-BGE-04", "VEL-NVY-11", "CTN-NAT-02", "LTH-TAN-07",
                "JAQ-IVY-03", "LIN-GRY-09", "", ""]

WORKSHOP_NOTES = [
    "Client wants the grain running lengthwise on the top.",
    "Use the seasoned stock from the March lot only.",
    "Soft-close runners on all drawers.",
    "Extra sealant coat — coastal delivery address.",
    "Match the polish to the sample the client signed off.",
    "",
]

# ── Banking ────────────────────────────────────────────────────────────────────
# The company accounts customers actually pay into. Bank transfers reference one
# of these; cash and cheque payments do not.
BANKS = [
    ("Bank of Ceylon",       "Serendib Woodcraft (Pvt) Ltd", "0072456891",   "Colombo Fort"),
    ("Commercial Bank",      "Serendib Woodcraft (Pvt) Ltd", "1000345678",   "Nugegoda"),
    ("Sampath Bank",         "Serendib Woodcraft (Pvt) Ltd", "105377884421", "Battaramulla"),
    ("Hatton National Bank", "Serendib Woodcraft (Pvt) Ltd", "045012345678", "Kandy"),
    ("People's Bank",        "Serendib Woodcraft (Pvt) Ltd", "204100284471", "Moratuwa"),
]

PAYMENT_NOTES = [
    "Advance on order confirmation.",
    "Deposit received against proforma invoice.",
    "Part payment as agreed with the client.",
    "Balance settled on delivery.",
    "Cheque realised, credited today.",
    "Transfer confirmed by the bank.",
    "", "",
]

INVOICE_REJECT_REASONS = [
    "Deposit percentage does not match what was agreed with the client.",
    "Customer address on the sale record is incomplete — fix and re-raise.",
    "Additional charges are missing from this invoice.",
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

LEAD_NOTES = {
    "contacted": [
        "Called and spoke to them — sending the catalogue over WhatsApp.",
        "Reached them on the second try, taking down requirements.",
        "Answered — asked us to call back after work hours.",
    ],
    "interested": [
        "Very keen, asked for a site visit.",
        "Wants to visit the showroom this weekend.",
        "Shared fabric swatches, waiting on their choice.",
    ],
    "follow_up": [
        "Budget is tight, quoted the plywood range instead.",
        "Not ready yet, follow up next month.",
        "Following up after the festival season.",
    ],
    "converted": [
        "Converted — quotation accepted, customer record created.",
        "Converted, deposit discussed and sale raised.",
    ],
    "lost": [
        "Went with another workshop on price.",
        "Number unreachable after three attempts — closing.",
        "Postponed the project indefinitely.",
    ],
}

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
    ("Fasteners & Hardware", "HDW", "Screws, hinges, handles, runners and brackets",    "consumable"),
    ("Hand Tools",          "HTL", "Chisels, planes, mallets and hand saws",            "portable"),
    ("Power Tools",         "PTL", "Drills, routers, sanders and circular saws",        "portable"),
    ("Measuring & Marking", "MSR", "Tapes, squares, gauges and levels",                 "portable"),
    ("Machinery",           "MCH", "Fixed workshop machines — table saw, planer, lathe", "fixed"),
    ("Workshop Fixtures",   "FIX", "Workbenches, clamping tables and racks",            "fixed"),
    ("Showroom Furniture",  "SHR", "Display pieces and showroom fittings",              "fixed"),
]

TYPE_BY_PREFIX = {prefix: item_type for _, prefix, _, item_type in CATEGORY_SEED}

# Item-name pools keyed by category prefix. Each entry is one distinct catalogue
# line: consumables and fixtures get one row each, portable tools get several
# physical units sharing a name but with their own item_id, which is how a real
# tool room looks (three identical cordless drills, each individually tracked).
ITEM_NAMES = {
    "TMB": [
        "Teak Plank 2x6 (8ft)", "Teak Plank 2x4 (10ft)", "Teak Batten 1x2 (12ft)",
        "Mahogany Board 1x8 (8ft)", "Mahogany Board 1x10 (10ft)",
        "Nedun Beam 3x3 (8ft)", "Nedun Plank 1x6 (10ft)",
        "Jak Wood Plank 1x8 (8ft)", "Kumbuk Board 1x6 (8ft)",
        "Halmilla Plank 1x8 (10ft)", "Rubberwood Board 1x6 (8ft)",
        "Teak Log Section (seasoned)",
    ],
    "BRD": [
        "Plywood Sheet 18mm (4x8)", "Plywood Sheet 12mm (4x8)", "Marine Ply 12mm (4x8)",
        "MDF Board 18mm (4x8)", "MDF Board 12mm (4x8)", "Particle Board 16mm (4x8)",
        "Veneer Sheet — Teak (4x8)", "Veneer Sheet — Walnut (4x8)",
        "Laminate Sheet — Matte White", "Block Board 19mm (4x8)",
    ],
    "FAB": [
        "Linen Roll — Beige", "Linen Roll — Grey", "Velvet Roll — Navy",
        "Velvet Roll — Emerald", "Cotton Canvas Roll — Natural",
        "Leatherette — Tan", "Leatherette — Black", "Jacquard Roll — Ivory",
        "Sheer Curtain Fabric — White", "Blackout Curtain Fabric — Charcoal",
    ],
    "FOM": [
        "High-Density Foam 4in", "High-Density Foam 2in", "Medium-Density Foam 3in",
        "Fibre Fill Bag 10kg", "Elastic Webbing Roll 50mm", "Jute Webbing Roll 50mm",
        "Seat Cushion Foam 5in", "Dacron Wrap Roll",
    ],
    "FIN": [
        "Wood Glue 5L", "Wood Glue 1L", "PU Sealant Can 4L", "Teak Stain 4L",
        "Walnut Stain 4L", "Melamine Polish 4L", "NC Sanding Sealer 4L",
        "Thinner 4L", "Wood Filler 1kg", "Spray Lacquer Can",
    ],
    "HDW": [
        "Wood Screws 1in (box)", "Wood Screws 2in (box)", "Wood Screws 3in (box)",
        "Concealed Hinges 35mm (pk)", "Butt Hinges 3in (pk)",
        "Cabinet Handles — Brushed Steel (pk)", "Cabinet Knobs — Antique Brass (pk)",
        "Drawer Runners 450mm (pair)", "Drawer Runners 500mm (pair)",
        "L-Brackets (pk)", "Sofa Legs — Timber (set)", "Bed Corner Fittings (set)",
    ],
    "HTL": [
        "Bevel-Edge Chisel 12mm", "Bevel-Edge Chisel 25mm", "Mortise Chisel 10mm",
        "Jack Plane No.5", "Smoothing Plane No.4", "Block Plane", "Wooden Mallet",
        "Tenon Saw", "Dovetail Saw", "Card Scraper", "Cabinet Rasp",
        "Router Plane",
    ],
    "PTL": [
        "Cordless Drill 18V", "Impact Driver 18V", "Palm Router", "Plunge Router",
        "Orbital Sander", "Belt Sander", "Circular Saw 185mm", "Jigsaw",
        "Biscuit Joiner", "Angle Grinder 100mm", "Heat Gun", "Cordless Nailer",
    ],
    "MSR": [
        "Steel Tape 5m", "Steel Tape 8m", "Combination Square 300mm",
        "Try Square 250mm", "Marking Gauge", "Mortise Gauge",
        "Spirit Level 600mm", "Spirit Level 1200mm", "Digital Caliper",
        "Moisture Meter",
    ],
    "MCH": [
        "Table Saw", "Thickness Planer", "Surface Planer", "Wood Lathe",
        "Band Saw", "Spindle Moulder", "Panel Saw", "Dust Extraction Unit",
    ],
    "FIX": [
        "Assembly Workbench", "Clamping Table", "Timber Storage Rack",
        "Finishing Booth Bench", "Tool Wall Panel", "Sanding Station",
        "Fabric Cutting Table", "Sewing Station Bench",
    ],
    "SHR": [
        "Showroom Display Sofa", "Showroom Dining Set", "Reception Desk (display)",
        "Sample Wardrobe", "Showroom Coffee Table", "Display Bookshelf",
        "Fabric Swatch Stand", "Showroom Bed Display",
    ],
}

CONSUMABLE_UNITS = {
    "TMB": "board", "BRD": "sheet", "FAB": "m", "FOM": "sheet",
    "FIN": "can", "HDW": "box",
}

# How often a category gets drawn on. Glue, screws and board go out on nearly
# every job; a seasoned teak log or a roll of specialist velvet does not. Stock
# is issued job-by-job from a handful of fast movers, not spread evenly across
# the whole catalogue, and this weighting is what lets the fast lines actually
# reach their reorder point inside the period.
CONSUMABLE_TURNOVER = {
    "HDW": 30, "FIN": 26, "BRD": 20, "TMB": 12, "FOM": 7, "FAB": 5,
}

# Fraction of a line's *opening* stock that one job consumes. Sizing the draw
# against opening stock rather than what happens to be left on the shelf is the
# point: a job needs the timber it needs. Taking a percentage of the remaining
# quantity decays geometrically and never crosses the reorder point.
USAGE_FRACTION = (0.09, 0.22)

# Rough purchase-price bands per item type, in LKR.
PRICE_BANDS = {
    "consumable": (250, 12000),
    "portable":   (3500, 65000),
    "fixed":      (45000, 850000),
}

# Controlled location list — rooms/areas in the workshop and showroom. These are
# created as real InvLocation rows (the old script kept them as a bare Python
# list, so the location dropdown in the UI was empty).
LOCATIONS = [
    ("Main Workshop",   "Primary assembly and joinery floor"),
    ("Timber Store",    "Seasoned timber racks and board storage"),
    ("Machine Bay",     "Fixed machinery — saws, planers, lathe"),
    ("Joinery Section", "Bench work, jointing and carcass assembly"),
    ("Upholstery Room", "Foam cutting, sewing and fabric fitting"),
    ("Finishing Booth", "Staining, sealing and polishing"),
    ("Showroom Floor",  "Customer-facing display area"),
    ("Loading Dock",    "Dispatch staging and deliveries"),
    ("Tool Room",       "Hand and power tool store, checkout counter"),
    ("Office Store",    "Stationery and office consumables"),
]

LOCATION_NAMES = [name for name, _ in LOCATIONS]

# Purposes a portable tool gets checked out for.
CHECKOUT_PURPOSES = [
    "On-site fitting at client premises",
    "Delivery and assembly job",
    "Site measurement visit",
    "Repair callout",
    "Off-site installation",
]

CHECKOUT_DESTINATIONS = [
    "Client site — Colombo 07", "Client site — Nugegoda", "Hotel refurb — Negombo",
    "Villa project — Galle", "Apartment fit-out — Battaramulla",
    "Showroom install — Kandy", "Client site — Moratuwa",
]

RESTOCK_SUPPLIERS = [
    "Anura Timber Traders", "Lanka Board Supplies", "Ceylon Fabric Mills",
    "Metro Hardware", "Colombo Finishes & Coatings",
]

# ── Inter-com themed data ──────────────────────────────────────────────────────
CHANNELS = [
    # (name, slug, description)
    ("General",               "general",          "Company-wide announcements and general discussion"),
    ("Production Floor",      "production-floor", "Workshop coordination — cutting, joinery, upholstery, finishing"),
    ("Sales & Quotations",    "sales-team",       "Quotes, customer follow-ups and payment updates"),
    ("Showroom & Deliveries", "showroom",         "Showroom, dispatch and delivery scheduling"),
]

CHANNEL_MESSAGES = {
    "general": [
        "Morning all — workshop opens at 8 sharp tomorrow, timber delivery at 9.",
        "Reminder: log tool checkouts before taking anything off-site.",
        "Power cut scheduled for Saturday 10-12, plan the machine work around it.",
        "Anyone seen the 8m steel tape? It's not back in the tool room.",
        "Tea break moved to 10:30 while the polish is drying.",
        "New fabric swatch books are in the showroom, please don't take them out.",
    ],
    "production-floor": [
        "Timber cutting completed, moving to assembly.",
        "Sanding in progress for the dining table, should be done by 3.",
        "Upholstery fabric selection pending client approval — holding that one.",
        "Polish finish confirmation needed before I proceed on the wardrobe.",
        "Rework needed on cabinet door alignment, hinge is sitting proud.",
        "Hardware fitting scheduled for tomorrow morning.",
        "Quality check passed for the bedroom furniture set.",
        "Foam stock is low, please raise a restock.",
        "Machine maintenance required for the table saw, blade is dull.",
        "Frame's assembled, starting the first polish coat tonight.",
    ],
    "sales-team": [
        "Client confirmed the fabric. Please update the sale.",
        "Customer asked for delivery before the weekend, can production commit?",
        "New customer enquiry — high priority, hotel refurb.",
        "Client payment received — please update the invoice status.",
        "Deposit invoice raised, waiting on admin approval.",
        "Quotation sent, following up on Monday.",
        "Balance cleared on the Kandy order, marking it fully paid.",
        "Lead follow-up required for the hotel refurbishment enquiry.",
        "Please check the teak stock before I quote the dining set.",
    ],
    "showroom": [
        "Delivery scheduled for Thursday afternoon.",
        "Site measurement completed for the living room set.",
        "Showroom sofa needs a clean before the weekend.",
        "Van is booked for the Galle delivery on Friday.",
        "Customer coming in at 11 to see the veneer samples.",
        "Dispatch staged at the loading dock, ready for pickup.",
    ],
}

CHANNEL_REPLIES = [
    "Noted, will do.",
    "On it.",
    "Can we push that to tomorrow? Short-handed today.",
    "Confirmed with the client, go ahead.",
    "Checked the store — we're down to the last two.",
    "Thanks, updating the record now.",
    "I'll handle it after lunch.",
    "Agreed. Let's not hold the order for it.",
]

ANNOUNCEMENTS = [
    "📢 Stock count this Friday — please close off any pending transactions by Thursday evening.",
    "📢 New deposit policy: 40% on confirmation for all custom orders from next week.",
    "📢 The workshop will close early (2pm) on Saturday for the machinery service.",
    "📢 Please record every payment against its sale on the same day it's received.",
    "📢 Tool room audit next Monday — all checked-out items must be returned or logged.",
    "📢 Welcome to the new Sales & Quotations channel, move quote chatter there.",
]

DIRECT_MESSAGES = [
    "Can you check the teak stock for the dining set?",
    "This wardrobe needs to go to production today.",
    "Customer's asking about the delivery date, what do I tell them?",
    "Sale pushed to production — please confirm receipt.",
    "Did the cheque clear on the Negombo order?",
    "Need the orbital sander tomorrow, is it free?",
    "Client wants a darker stain, can we still change it?",
    "Sent you the quote to review before it goes out.",
    "Balance came in this morning, invoice is settled.",
    "Material shortage on the current order, raising a restock now.",
]


# ── User setup ─────────────────────────────────────────────────────────────────
USERS = [
    {"username": "admin01", "password": "Admin@1234", "role": "admin"},
    {"username": "admin02", "password": "Admin@1234", "role": "admin"},
    {"username": "user01", "password": "User@1234", "role": "viewer"},
    {"username": "user02", "password": "User@1234", "role": "viewer"},
    {"username": "user03", "password": "User@1234", "role": "viewer"},
]


class Command(BaseCommand):
    help = "Populate database with realistic historical business data."

    def add_arguments(self, parser):
        parser.add_argument(
            "--seed",
            type=int,
            default=None,
            help="Optional random seed for reproducibility",
        )

    def handle(self, *args, **options):
        seed = options.get("seed")
        if seed is not None:
            random.seed(seed)
            self.stdout.write(f"Using random seed: {seed}")

        from core.models import Role, User as CoreUser
        from modules.sales_force.models import (
            CURRENCY, SfStatus, SfCustomer, SfSale, SfSaleNote, SfAdditionalCharge,
            SfBankAccount, SfPayment, SfInvoice, SfLeaderboardMember,
        )
        from modules.production.models import (
            ProdOrder, ProdStatus, ProdTimeline, ProdFormField, ProdOrderData,
        )
        from modules.social_leads.models import (
            SocialLeadsLead, SocialLeadsNote, SocialLeadsTeam,
        )
        from modules.inventory.models import (
            InvCategory, InvLocation, InvItem, InvTransaction, InvCheckout,
            LocationHistory,
        )
        from modules.inter_com.models import (
            IcMessage, IcChannel, IcChannelMember, IcConversation,
            IcReadReceipt, IcUserPreference,
        )

        stats = {}

        # ── Get seeded roles ───────────────────────────────────────────────────
        admin_role = Role.objects.get(name="admin")
        viewer_role = Role.objects.get(name="viewer")

        # ── Create or update users ─────────────────────────────────────────────
        created_users = []
        for user_data in USERS:
            username = user_data["username"]
            password = user_data["password"]
            role_name = user_data["role"]
            role = admin_role if role_name == "admin" else viewer_role

            user, created = CoreUser.objects.get_or_create(
                username=username,
                defaults={
                    "email": f"{username}@company.local",
                    "role": role,
                    "is_active": True,
                    "must_change_pw": False,
                }
            )
            if created:
                user.set_password(password)
                user.save()
                self.stdout.write(f"Created user: {username} ({role_name})")
            else:
                user.role = role
                user.set_password(password)
                user.save()
            created_users.append(user)

        admin_users = [u for u in created_users if u.role_id == admin_role.id]
        viewer_users = [u for u in created_users if u.role_id == viewer_role.id]
        all_users = created_users

        self.stdout.write(f"Total users: {len(created_users)}")

        # ── Get working days ───────────────────────────────────────────────────
        working_days = _working_days(START, END)
        self.stdout.write(f"Working days in period: {len(working_days)}")

        def pick_user():
            """A random actor. Viewers do most of the day-to-day data entry."""
            return random.choice(viewer_users) if random.random() < 0.7 and viewer_users \
                else random.choice(all_users)

        # ── Sessions: a login/logout pair per person per day they worked ───────
        # Without these the audit log has no "someone was actually here" rows and
        # every User.last_login sits at NULL, which no real deployment looks like.
        session_count = 0
        for user in all_users:
            user_ip = random.choice(OFFICE_IPS)
            last_login = None
            for day in working_days:
                if random.random() > 0.82:          # a day off / didn't log in
                    continue
                open_dt, close_dt = _open_close(day)
                login_at = open_dt + timedelta(minutes=random.randint(0, 75))
                logout_at = close_dt - timedelta(minutes=random.randint(2, 90))
                if logout_at <= login_at:
                    continue
                audit(user, "auth.login", login_at, target=f"user:{user.id}",
                      detail="Login successful", ip=user_ip)
                audit(user, "auth.logout", logout_at, target=f"user:{user.id}", ip=user_ip)
                last_login = login_at
                session_count += 1
            if last_login:
                CoreUser.objects.filter(pk=user.pk).update(last_login=last_login)
        stats["sessions"] = session_count
        self.stdout.write(f"Recorded {session_count} login sessions")

        # ── Per-user preferences and team/leaderboard membership ───────────────
        for user in all_users:
            pref, made = IcUserPreference.objects.get_or_create(
                user=user,
                defaults={
                    "email_notifications": random.random() < 0.7,
                    "desktop_notifications": random.random() < 0.8,
                    "sound_enabled": random.random() < 0.6,
                    "theme": random.choice(["light", "light", "dark"]),
                },
            )
            if made:
                _stamp(pref, updated_at=_at(working_days[0]))

        setup_when = _at(working_days[0])
        for user in viewer_users:
            member, made = SfLeaderboardMember.objects.get_or_create(
                user=user, defaults={"added_by": admin_users[0]}
            )
            if made:
                _stamp(member, added_at=setup_when)
            team, made = SocialLeadsTeam.objects.get_or_create(user=user)
            if made:
                _stamp(team, added_at=setup_when)
                audit(admin_users[0], "social_leads.team_member.added", setup_when,
                      target=f"Team Member User #{user.id}",
                      detail=f"User #{user.id} added to sales team")

        # ── Get seeded statuses ────────────────────────────────────────────────
        def sf_status(name):
            return SfStatus.objects.filter(name=name).first()

        def prod_status(name):
            return ProdStatus.objects.filter(name=name).first()

        sf_pending      = sf_status("Pending")
        sf_quotation    = sf_status("Quotation")
        sf_confirmed    = sf_status("Confirmed")
        sf_on_design    = sf_status("On Design")
        sf_on_production = sf_status("On Production")
        sf_fully_paid   = sf_status("Fully Paid")
        sf_finished     = sf_status("Finished")

        prod_received    = prod_status("Received")
        prod_in_progress = prod_status("In Progress")
        prod_quality     = prod_status("Quality Check")
        prod_completed   = prod_status("Completed")
        prod_on_hold     = prod_status("On Hold")

        missing = [
            label for label, obj in [
                ("sales_force:Pending", sf_pending),
                ("sales_force:Quotation", sf_quotation),
                ("sales_force:Confirmed", sf_confirmed),
                ("sales_force:On Production", sf_on_production),
                ("sales_force:Fully Paid", sf_fully_paid),
                ("sales_force:Finished", sf_finished),
                ("production:Received", prod_received),
                ("production:In Progress", prod_in_progress),
                ("production:Completed", prod_completed),
            ] if obj is None
        ]
        if missing:
            raise CommandError(
                "Required seeded statuses are missing: " + ", ".join(missing) +
                ". Run first_run.bat (migrations + seed) before populate_db."
            )

        # ── Bank accounts ──────────────────────────────────────────────────────
        # Payments of type "bank_transfer" are meaningless without these; the old
        # script created none, so the sale page's bank dropdown showed
        # "No bank accounts configured — add in Admin".
        banks = []
        bank_setup_days = working_days[:3]
        for i, (bank_name, account_name, account_no, branch) in enumerate(BANKS):
            when = _at(random.choice(bank_setup_days))
            adder = admin_users[i % len(admin_users)]
            bank, made = SfBankAccount.objects.get_or_create(
                bank_name=bank_name,
                account_no=account_no,
                defaults={
                    "account_name": account_name,
                    "branch": branch,
                    "is_active": True,
                    "added_by": adder,
                },
            )
            if made:
                _stamp(bank, created_at=when)
                audit(adder, "sales_force.bank_added", when,
                      target=f"bank:{bank_name}",
                      detail=f"Added bank account '{bank_name}'")
            banks.append([bank, None])  # [account, deactivated_at]

        # One account is closed part-way through the period, so payments before
        # that date reference it and payments after it don't.
        if len(banks) > 1:
            closed_bank = banks[-1]
            close_when = _at(working_days[len(working_days) // 2])
            closer = random.choice(admin_users)
            closed_bank[0].is_active = False
            closed_bank[0].save(update_fields=["is_active"])
            closed_bank[1] = close_when
            audit(closer, "sales_force.bank_toggled", close_when,
                  target=f"bank:{closed_bank[0].bank_name}",
                  detail=f"Deactivated bank account '{closed_bank[0].bank_name}' (was active)")
        self.stdout.write(f"Created {len(banks)} bank accounts")
        stats["banks"] = len(banks)

        def bank_for(when):
            """An account that was still open on `when`."""
            live = [b for b, off in banks if off is None or off > when]
            return random.choice(live) if live else None

        # ── Production form fields ─────────────────────────────────────────────
        form_fields = []
        for field_name, label, ftype, opts, required, order in PROD_FORM_FIELDS:
            when = _at(working_days[min(1, len(working_days) - 1)])
            adder = admin_users[0]
            field, made = ProdFormField.objects.get_or_create(
                field_name=field_name,
                defaults={
                    "field_label": label,
                    "field_type": ftype,
                    "options": opts,
                    "is_required": required,
                    "sort_order": order,
                    "is_active": True,
                },
            )
            if made:
                _stamp(field, created_at=when)
                audit(adder, "production.form_field_added", when,
                      target=f"form_field:{field_name}",
                      detail=f"Added form field '{label}' ({ftype})")
            form_fields.append(field)
        self.stdout.write(f"Ensured {len(form_fields)} production form fields exist")

        # ── Inventory locations & categories ───────────────────────────────────
        for loc_name, loc_desc in LOCATIONS:
            loc, made = InvLocation.objects.get_or_create(
                name=loc_name,
                defaults={"description": loc_desc, "created_by": admin_users[0]},
            )
            if made:
                _stamp(loc, created_at=_at(working_days[0]))

        categories = {}
        for cat_name, prefix, desc, _item_type in CATEGORY_SEED:
            when = _at(working_days[0])
            creator = random.choice(admin_users)
            cat, made = InvCategory.objects.get_or_create(
                name=cat_name,
                defaults={"prefix": prefix, "description": desc, "created_by": creator},
            )
            if made:
                _stamp(cat, created_at=when)
                audit(creator, "inventory.category.create", when,
                      target=f"category:{cat.id}",
                      detail=f"Created category '{cat_name}' with prefix '{prefix}'")
            categories[prefix] = cat
        self.stdout.write(
            f"Ensured {len(LOCATIONS)} locations and {len(categories)} inventory categories exist"
        )

        # ── Inventory items ────────────────────────────────────────────────────
        # A workshop stocks up first and trades from that stock, so most items
        # are created in the opening fortnight; the rest trickle in later. That
        # also guarantees production has something to consume.
        stockup_days = working_days[:max(12, len(working_days) // 4)]
        inventory_items = []   # (item, created_when)
        consumables = []
        opening_qty = {}       # item.pk -> quantity the line was opened with
        turnover = {}          # item.pk -> how often this line gets drawn on

        for prefix, cat in categories.items():
            item_type = TYPE_BY_PREFIX[prefix]
            for base_name in ITEM_NAMES[prefix]:
                units = random.randint(1, 3) if item_type == "portable" else 1
                for _ in range(units):
                    day = random.choice(stockup_days) if random.random() < 0.8 \
                        else random.choice(working_days)
                    when = _at(day)
                    creator = pick_user()

                    if item_type == "consumable":
                        quantity = random.randint(40, 400)
                        unit = CONSUMABLE_UNITS.get(prefix, "pcs")
                        # Reorder point tracks turnover: a line that goes out on
                        # every job is reordered while there is still a fortnight
                        # of stock on the shelf, because the supplier needs lead
                        # time. Slow movers are run much closer to empty.
                        rate = CONSUMABLE_TURNOVER.get(prefix, 8)
                        band = (0.26, 0.40) if rate >= 20 else (0.10, 0.20)
                        min_quantity = max(5, int(quantity * random.uniform(*band)))
                    else:
                        quantity = 1
                        unit = "pcs"
                        min_quantity = 0

                    lo, hi = PRICE_BANDS[item_type]
                    location = random.choice(LOCATION_NAMES)
                    item = InvItem.objects.create(
                        item_id=InvItem.generate_item_id(prefix, item_type),
                        name=base_name,
                        category=cat,
                        item_type=item_type,
                        description=f"{base_name} — {cat.name.lower()} stock for workshop use",
                        quantity=quantity,
                        min_quantity=min_quantity,
                        unit=unit,
                        location=location,
                        condition=random.choices(
                            ["good", "fair", "poor", "damaged"], weights=[72, 20, 5, 3]
                        )[0],
                        status="available",
                        purchase_date=day - timedelta(days=random.randint(1, 60)),
                        purchase_price=round(random.uniform(lo, hi), 2),
                        notes=random.choice(
                            ["", "Purchased from local supplier", "Imported", "Bulk order", ""]
                        ),
                        created_by=creator,
                    )
                    _stamp(item, created_at=when, updated_at=when)
                    inventory_items.append((item, when))

                    hist = LocationHistory.objects.create(
                        item=item, old_location="", new_location=location,
                        notes="Initial placement", changed_by=creator, is_current=True,
                    )
                    _stamp(hist, created_at=when, updated_at=when)

                    if item_type == "consumable":
                        consumables.append((item, when))
                        opening_qty[item.pk] = quantity
                        turnover[item.pk] = CONSUMABLE_TURNOVER.get(prefix, 8)
                        trans = InvTransaction.objects.create(
                            item=item,
                            quantity_change=quantity,
                            transaction_type="initial",
                            quantity_after=quantity,
                            reference=f"INIT-{item.item_id}",
                            notes="Initial stock entry",
                            location=location,
                            performed_by=creator,
                        )
                        _stamp(trans, created_at=when)

                    audit(creator, "inventory.item.create", when,
                          target=f"item:{item.item_id}",
                          detail=f"Created item '{item.name}' ({item.item_id}) "
                                 f"in category '{cat.name}'")

        # A couple of machines go in for service rather than everything being
        # permanently "available".
        for item, when in inventory_items:
            if item.item_type == "fixed" and random.random() < 0.06:
                svc_when = _advance(when, 5, 30)
                if svc_when is None:
                    continue
                item.status = "maintenance"
                item.save(update_fields=["status"])
                _stamp(item, updated_at=svc_when)
                actor = random.choice(admin_users)
                audit(actor, "inventory.item.edit", svc_when,
                      target=f"item:{item.item_id}",
                      detail=f"Updated item '{item.name}' ({item.item_id})")
                for admin in admin_users:
                    notify(admin, f"🔧 {item.name} ({item.item_id}) sent for maintenance",
                           svc_when, module="inventory", verb="inventory.item.edit",
                           level="warning", link=f"/m/inventory/items/{item.id}/")

        self.stdout.write(
            f"Created {len(inventory_items)} inventory items "
            f"({len(consumables)} consumable stock lines)"
        )
        stats["items"] = len(inventory_items)

        # Stock movements are *collected* here and written out chronologically
        # later, in the settle phase. Sales are walked one whole lifecycle at a
        # time, so writing usage rows inline would emit them in sale order
        # rather than date order — each line's running quantity_after would then
        # disagree with its own transaction history when the UI sorts it by
        # date, and a restock could never be slotted in at the moment the line
        # actually crossed its reorder point.
        stock_draws = []   # (when, item, used, reference, notes, actor)

        def consume_for_production(prod_order, sale, when, actor):
            """Queue the material draw for a production order."""
            pool = [(it, w) for it, w in consumables if w < when]
            if not pool:
                return
            # Weighted draw without replacement: fast-moving lines come up on
            # most jobs, slow movers rarely. A furniture order touches several
            # material lines — timber, board, glue, hardware, sometimes fabric.
            picks, remaining = [], pool[:]
            for _ in range(min(len(remaining), random.randint(3, 6))):
                weights = [turnover.get(it.pk, 8) for it, _w in remaining]
                chosen = random.choices(remaining, weights=weights, k=1)[0]
                remaining.remove(chosen)
                picks.append(chosen)

            for item, _created in picks:
                opening = opening_qty.get(item.pk, 100)
                used = max(1, int(opening * random.uniform(*USAGE_FRACTION)))
                stock_draws.append((
                    when, item, used,
                    sale.sale_ref or f"SALE-{sale.pk:04d}",
                    f"Issued to production order #{prod_order.id}",
                    actor,
                ))

        # ── Customers ──────────────────────────────────────────────────────────
        customer_count = 40
        customer_days = _pick_days(working_days, customer_count)
        company_pool = CUSTOMER_COMPANIES[:]
        individual_pool = CUSTOMER_INDIVIDUALS[:]
        random.shuffle(company_pool)
        random.shuffle(individual_pool)
        customers = []

        for i, day in enumerate(customer_days):
            when = _at(day)
            creator = pick_user()

            # Alternate between company and individual, never reusing a name.
            if i % 2 == 0 and company_pool:
                name = company_pool.pop()
                company = name
                slug = "".join(ch for ch in name.lower() if ch.isalnum())[:18]
                email = f"info@{slug}.lk"
            elif individual_pool:
                name = individual_pool.pop()
                company = ""
                email = f"{name.lower().replace(' ', '.')}@gmail.com"
            else:
                continue

            city = random.choice(CUSTOMER_CITIES)
            customer = SfCustomer.objects.create(
                name=name,
                phone=f"+94{random.randint(700000000, 799999999)}",
                email=email[:254],
                company=company,
                address=f"No. {random.randint(1, 999)}, {random.choice(['Galle Road', 'Temple Road', 'Main Street', 'Station Road', 'Hospital Road'])}, {city}",
                notes=random.choice([
                    "Regular customer", "New enquiry via website",
                    "Referral from past client", "Walk-in at the showroom", "",
                ]),
                created_by=creator,
            )
            _stamp(customer, created_at=when)
            customers.append((customer, when, creator))

            audit(creator, "customer.create", when, target=f"customer:{name}",
                  detail=f"Created customer '{name}'")

        self.stdout.write(f"Created {len(customers)} customers")
        stats["customers"] = len(customers)

        # ── Social leads ───────────────────────────────────────────────────────
        # Leads now walk a funnel and finish at converted or lost, so the reports
        # module's conversion-rate card stops reading a permanent 0%.
        lead_count = random.randint(100, 120)
        lead_days = _pick_days(working_days, lead_count)
        leads = []
        converted_leads = 0
        lead_notes_written = 0

        for day in lead_days:
            when = _at(day)
            creator = pick_user()
            assigned = pick_user()
            mobile = f"+94{random.randint(700000000, 799999999)}"

            lead = SocialLeadsLead.objects.create(
                mobile=mobile,
                source=random.choices(
                    ["meta_ads", "instagram", "tiktok", "google", "whatsapp", "referral", "other"],
                    weights=[26, 22, 12, 14, 14, 10, 2],
                )[0],
                description=random.choice(LEAD_DESCRIPTIONS),
                notes="",
                status="new",
                follow_up_date=(when.date() + timedelta(days=random.randint(1, 7))),
                created_by=creator,
                assigned_to=assigned,
            )
            _stamp(lead, created_at=when, updated_at=when)
            leads.append(lead)

            audit(creator, "social_leads.lead.created", when,
                  target=f"Lead #{lead.id}",
                  detail=f"Lead #{lead.id} created with mobile {mobile}")
            if assigned and assigned != creator:
                notify(assigned, f"🎯 New lead assigned: {mobile}", when,
                       module="social_leads", verb="lead.assigned",
                       link=f"/m/social_leads/leads/{lead.id}/")

            # Walk the funnel. Each hop writes a note and moves updated_at /
            # updated_by, which the old script never touched.
            cursor = when
            path = ["contacted"]
            r = random.random()
            if r < 0.62:
                path.append(random.choice(["interested", "follow_up"]))
                if random.random() < 0.45:
                    path.append("converted" if random.random() < 0.55 else "lost")
            elif r < 0.80:
                path.append("lost")

            if random.random() < 0.12:      # never got picked up at all
                path = []

            for step in path:
                cursor = _advance(cursor, 0, 4)
                if cursor is None:
                    break
                actor = assigned or creator
                lead.status = step
                lead.notes = random.choice(LEAD_NOTES[step])
                lead.updated_by = actor
                lead.follow_up_date = cursor.date() + timedelta(days=random.randint(2, 10))
                lead.save(update_fields=["status", "notes", "updated_by", "follow_up_date"])
                _stamp(lead, updated_at=cursor)

                note = SocialLeadsNote.objects.create(
                    lead=lead, user=actor, text=random.choice(LEAD_NOTES[step])
                )
                _stamp(note, created_at=cursor)
                lead_notes_written += 1

                audit(actor, "social_leads.lead.updated", cursor,
                      target=f"Lead #{lead.id}",
                      detail=f"Lead #{lead.id} updated (status: {step}, "
                             f"assigned_to: {assigned.id if assigned else None})")
                audit(actor, "social_leads.note.created", cursor,
                      target=f"Note #{note.id}",
                      detail=f"Note added to Lead #{lead.id}")
                if step == "converted":
                    converted_leads += 1
                    for admin in admin_users:
                        notify(admin, f"🎉 Lead {mobile} converted", cursor,
                               module="social_leads", verb="lead.converted",
                               level="success", link=f"/m/social_leads/leads/{lead.id}/")

        self.stdout.write(
            f"Created {len(leads)} social leads "
            f"({converted_leads} converted, {lead_notes_written} notes)"
        )
        stats["leads"] = len(leads)
        stats["lead_notes"] = lead_notes_written

        # ── Sales, money and production ────────────────────────────────────────
        # This is the heart of the rewrite. Each sale walks its own state machine
        # and drops out wherever the clock or the dice say it should.

        def paid_for(sale):
            return SfPayment.objects.filter(sale=sale).aggregate(
                t=Sum("amount"))["t"] or 0.0

        def set_sale_status(sale, status, when, actor):
            old_id = sale.status_id
            sale.status = status
            sale.save(update_fields=["status"])
            _stamp(sale, updated_at=when)
            audit(actor, "sale.status_update", when, target=f"sale:{sale.id}",
                  detail=f"Updated status of sale {sale.sale_ref} from "
                         f"{old_id} to {sale.status_id}")

        def invoice_no_for(sale, when):
            """Mirror helpers.get_or_create_invoice_no(): one number per sale."""
            existing = SfInvoice.objects.filter(sale=sale).exclude(
                invoice_no=""
            ).exclude(invoice_no=None).values_list("invoice_no", flat=True).first()
            return existing or f"INV-{when.year}-{sale.pk:04d}"

        def raise_invoice(sale, invoice_type, when, requester, deposit_pct=50.0):
            """
            Create the invoice and take it through the admin approve/reject
            lifecycle. This is what the codebase has instead of a "payment slip":
            SfInvoice is the printable document (invoice_print.html), and the
            proforma variant IS the deposit slip. Returns (invoice, approved_at)
            with approved_at None when it never got approved in time.
            """
            total = sale.total_amount or 0
            deposit_pct = max(1.0, min(100.0, float(deposit_pct)))
            deposit_amount = round(total * deposit_pct / 100, 2) \
                if invoice_type == "proforma" else total
            inv = SfInvoice.objects.create(
                sale=sale,
                invoice_no=invoice_no_for(sale, when),
                invoice_type=invoice_type,
                deposit_pct=deposit_pct,
                deposit_amount=deposit_amount,
                requested_by=requester,
                status="pending",
            )
            _stamp(inv, requested_at=when)
            label = "Deposit" if invoice_type == "proforma" else "Final"
            for admin in admin_users:
                sf_notify(admin,
                          f"[{label}] Invoice {inv.invoice_no} requested by "
                          f"{requester.username} for sale {sale.sale_ref}.",
                          when, link="/m/sales_force/invoices/", verb="invoice.requested")

            decision_at = _advance(when, 0, 2)
            if decision_at is None:
                return inv, None            # still sitting in the admin's queue

            approver = random.choice(admin_users)
            if random.random() < 0.09:
                reason = random.choice(INVOICE_REJECT_REASONS)
                inv.status = "rejected"
                inv.approved_by = approver
                inv.approved_at = decision_at
                inv.rejection_reason = reason
                inv.save(update_fields=["status", "approved_by", "approved_at",
                                        "rejection_reason"])
                audit(approver, "sales_force.invoice_rejected", decision_at,
                      target=f"invoice:{inv.invoice_no}",
                      detail=f"Rejected invoice {inv.invoice_no}. Reason: {reason}")
                sf_notify(requester,
                          f"❌ Invoice {inv.invoice_no} was rejected. Reason: {reason}",
                          decision_at, link="/m/sales_force/invoices/",
                          verb="invoice.rejected", level="warning")
                # The salesperson corrects it and raises a fresh one.
                retry_at = _advance(decision_at, 0, 2)
                if retry_at is None:
                    return inv, None
                return raise_invoice(sale, invoice_type, retry_at, requester, deposit_pct)

            inv.status = "approved"
            inv.approved_by = approver
            inv.approved_at = decision_at
            inv.save(update_fields=["status", "approved_by", "approved_at"])
            audit(approver, "sales_force.invoice_approved", decision_at,
                  target=f"invoice:{inv.invoice_no}",
                  detail=f"Approved invoice {inv.invoice_no} for sale {inv.sale_id}")
            sf_notify(requester,
                      f"✅ Invoice {inv.invoice_no} approved — you can now download it.",
                      decision_at, link=f"/m/sales_force/invoices/{inv.id}/view/",
                      verb="invoice.approved", level="success")
            return inv, decision_at

        def record_payment(sale, amount, when, actor, seq):
            """
            One payment row, plus the auto-"Fully Paid" rule from
            modules/sales_force/views/payments.py: the status flips the moment
            the recorded payments clear the balance, and not before.
            """
            amount = round(amount, 2)
            if amount <= 0:
                return None
            method = random.choices(
                ["bank_transfer", "cash", "cheque"], weights=[50, 35, 15]
            )[0]
            account = bank_for(when) if method == "bank_transfer" else None
            if method == "bank_transfer" and account is None:
                method = "cash"                     # mirrors the view's validation
            cheque_no = f"{random.randint(100000, 999999)}" if method == "cheque" else ""

            payment = SfPayment.objects.create(
                sale=sale,
                amount=amount,
                payment_date=when.date(),
                payment_method=method,
                bank_account=account,
                cheque_no=cheque_no,
                reference=f"RCPT-{sale.pk:04d}-{seq}",
                notes=random.choice(PAYMENT_NOTES),
                recorded_by=actor,
            )
            _stamp(payment, created_at=when)
            audit(actor, "sales_force.payment.created", when,
                  target=f"Payment #{payment.id}",
                  detail=f"Payment of {CURRENCY} {amount:,.2f} ({method}) "
                         f"recorded for Sale #{sale.id}")
            return payment

        def settle_if_clear(sale, when, actor):
            """The rule the old script skipped entirely. Returns True if it flipped."""
            balance = round((sale.total_amount or 0) - paid_for(sale), 2)
            if balance > 0:
                return False
            set_sale_status(sale, sf_fully_paid, when, actor)
            sf_notify(sale.assigned_to,
                      f"💰 Sale {sale.sale_ref} is now Fully Paid.",
                      when, link=f"/m/sales_force/sales/{sale.id}/",
                      verb="sale.fully_paid", level="success")
            return True

        def prod_step(prod_order, sale, status, when, actor, *, notify_sales=True):
            prod_order.status = status
            prod_order.save(update_fields=["status"])
            _stamp(prod_order, updated_at=when)
            entry = ProdTimeline.objects.create(
                prod_order=prod_order,
                status=status,
                notes=random.choice(PROD_NOTES.get(status.name, [""])),
                created_by=actor,
            )
            _stamp(entry, created_at=when)
            audit(actor, "production.status_updated", when,
                  target=f"order:{prod_order.id}",
                  detail=f"Updated status to '{status.name}' for order {prod_order.id}")
            if notify_sales:
                notify(sale.assigned_to,
                       f"📊 Order {sale.sale_ref} status updated to {status.name}",
                       when, module="production", verb="order.status_changed",
                       link=f"/m/production/order/{prod_order.id}/")

        sales_data = []
        counters = {
            "sales": 0, "payments": 0, "invoices": 0, "charges": 0,
            "prod_orders": 0, "prod_completed": 0, "fully_paid": 0,
            "finished": 0, "sale_notes": 0,
        }

        for customer, customer_when, _creator in customers:
            r = random.random()
            if r < 0.12:
                sale_count = 0
            elif r < 0.48:
                sale_count = 1
            elif r < 0.78:
                sale_count = 2
            elif r < 0.94:
                sale_count = 3
            else:
                sale_count = 4

            for _ in range(sale_count):
                when = _advance(customer_when, 0, 10)
                if when is None:
                    continue

                creator = pick_user()
                product_name, unit_price = random.choice(PRODUCTS)
                quantity = random.randint(1, 3)
                discount_type = random.choice(["percent", "fixed"])
                discount = random.choice([0, 0, 5, 10, 15]) if discount_type == "percent" \
                    else random.choice([0, 0, 2500, 5000, 7500])

                subtotal = unit_price * quantity
                discount_amount = subtotal * discount / 100 if discount_type == "percent" \
                    else discount

                # Extra lines that end up on the invoice — delivery, installation,
                # a finish upgrade. They are part of what the customer must pay,
                # so they belong in total_amount.
                extra_charges = []
                if random.random() < 0.40:
                    for desc, price in random.sample([
                        ("Delivery & unloading — within Western Province", 6500),
                        ("On-site installation and fitting", 12000),
                        ("Finish upgrade — PU matte", 9500),
                        ("Packing and transit protection", 3200),
                        ("Site measurement visit", 4000),
                    ], k=random.randint(1, 2)):
                        extra_charges.append((desc, price, 1))
                charges_total = sum(p * q for _d, p, q in extra_charges)

                total_amount = round(subtotal - discount_amount + charges_total, 2)

                sale = SfSale.objects.create(
                    name=product_name,
                    description=random.choice(SALE_NOTES),
                    total_amount=total_amount,
                    status=sf_pending,
                    customer=customer,
                    assigned_to=creator,
                    created_by=creator,
                    item_type="furniture",
                    unit_price=unit_price,
                    quantity=quantity,
                    discount=discount,
                    discount_type=discount_type,
                )
                sale.sale_ref = f"SALE-{sale.pk:04d}"     # helpers.generate_ref()
                sale.save(update_fields=["sale_ref"])
                _stamp(sale, created_at=when, updated_at=when)
                sales_data.append(sale)
                counters["sales"] += 1

                for desc, price, qty in extra_charges:
                    charge = SfAdditionalCharge.objects.create(
                        sale=sale, description=desc, unit_price=price, quantity=qty
                    )
                    _stamp(charge, created_at=when)
                    counters["charges"] += 1

                audit(creator, "sale.create", when, target=f"sale:{sale.id}",
                      detail=f"Created sale {sale.sale_ref} for customer '{customer.name}'")
                sf_notify(creator, f"📦 New sale {sale.sale_ref} assigned to you", when,
                          link=f"/m/sales_force/sales/{sale.id}/", verb="sale.assigned")

                if random.random() < 0.45:
                    note_when = _advance(when, 0, 1)
                    if note_when:
                        note_actor = pick_user()
                        note = SfSaleNote.objects.create(
                            sale=sale, note=random.choice(SALE_NOTES), created_by=note_actor
                        )
                        _stamp(note, created_at=note_when)
                        counters["sale_notes"] += 1
                        audit(note_actor, "sales_force.note.created", note_when,
                              target=f"Note #{note.id}",
                              detail=f"Note added to Sale #{sale.id}")

                # ── 1. Quotation ───────────────────────────────────────────────
                cursor = when
                if random.random() > 0.90:
                    continue                    # never quoted — a stale enquiry
                cursor = _advance(cursor, 0, 3)
                if cursor is None:
                    continue
                set_sale_status(sale, sf_quotation, cursor, creator)

                # ── 2. Confirmed ───────────────────────────────────────────────
                if random.random() > 0.78:
                    continue                    # quote never came back
                cursor = _advance(cursor, 1, 6)
                if cursor is None:
                    continue
                set_sale_status(sale, sf_confirmed, cursor, creator)

                # ── 3. Proforma deposit invoice — the "payment slip" ───────────
                deposit_pct = random.choice([30.0, 40.0, 50.0, 50.0, 60.0])
                _inv, approved_at = raise_invoice(sale, "proforma", cursor,
                                                  creator, deposit_pct)
                counters["invoices"] += 1

                # ── 4. Deposit payment against that invoice ────────────────────
                pay_seq = 1
                if approved_at is not None:
                    pay_when = _advance(approved_at, 0, 4)
                    if pay_when is not None:
                        deposit = round(total_amount * deposit_pct / 100, 2)
                        if record_payment(sale, deposit, pay_when, creator, pay_seq):
                            counters["payments"] += 1
                            pay_seq += 1
                            cursor = max(cursor, pay_when)
                            if settle_if_clear(sale, pay_when, creator):
                                counters["fully_paid"] += 1

                # ── 5. Design stage (not every job needs one) ──────────────────
                if sf_on_design and random.random() < 0.45:
                    design_when = _advance(cursor, 0, 3)
                    if design_when is not None:
                        set_sale_status(sale, sf_on_design, design_when, creator)
                        cursor = design_when

                # ── 6. Push to production ──────────────────────────────────────
                if random.random() > 0.85:
                    continue                    # confirmed but not started yet
                push_when = _advance(cursor, 1, 5)
                if push_when is None:
                    continue
                set_sale_status(sale, sf_on_production, push_when, creator)
                cursor = push_when

                prod_actor = random.choice(admin_users)
                prod_order = ProdOrder.objects.create(
                    sale=sale, status=prod_received,
                    confirmed_by=prod_actor, confirmed_at=push_when,
                )
                _stamp(prod_order, created_at=push_when, updated_at=push_when)
                counters["prod_orders"] += 1

                entry = ProdTimeline.objects.create(
                    prod_order=prod_order, status=prod_received,
                    notes=random.choice(PROD_NOTES["Received"]), created_by=prod_actor,
                )
                _stamp(entry, created_at=push_when)
                audit(prod_actor, "production.order_confirmed", push_when,
                      target=f"order:{prod_order.id}",
                      detail=f"Confirmed production order for sale {sale.sale_ref}")
                notify(sale.assigned_to,
                       f"✅ Production confirmed your order {sale.sale_ref}",
                       push_when, module="production", verb="order.confirmed",
                       link=f"/m/production/order/{prod_order.id}/")

                # ── 7. In Progress: fill the shop form, issue materials ────────
                if random.random() > 0.88:
                    continue                    # sitting in the received queue
                start_when = _advance(cursor, 1, 4)
                if start_when is None:
                    continue
                prod_step(prod_order, sale, prod_in_progress, start_when, prod_actor)
                cursor = start_when

                for field in form_fields:
                    if not field.is_required and random.random() < 0.35:
                        continue
                    if field.field_type == "select" and field.options:
                        value = random.choice(field.options.split(","))
                    elif field.field_name == "dimensions_mm":
                        value = f"{random.randrange(600, 2400, 50)} x " \
                                f"{random.randrange(400, 1200, 50)} x " \
                                f"{random.randrange(400, 2100, 50)}"
                    elif field.field_name == "fabric_code":
                        value = random.choice(FABRIC_CODES)
                    elif field.field_type == "date":
                        value = str(start_when.date() + timedelta(days=random.randint(7, 21)))
                    elif field.field_type == "textarea":
                        value = random.choice(WORKSHOP_NOTES)
                    else:
                        value = ""
                    if not value:
                        continue
                    data, made = ProdOrderData.objects.get_or_create(
                        prod_order=prod_order, field=field,
                        defaults={"field_value": value, "updated_by": prod_actor},
                    )
                    if made:
                        _stamp(data, updated_at=start_when)
                audit(prod_actor, "production.order_edited", start_when,
                      target=f"order:{prod_order.id}",
                      detail=f"Updated production order {prod_order.id} details")

                consume_for_production(prod_order, sale, start_when, prod_actor)

                # ── 7b. Some jobs stall and come back ──────────────────────────
                if prod_on_hold and random.random() < 0.15:
                    hold_when = _advance(cursor, 1, 4)
                    if hold_when is not None:
                        prod_step(prod_order, sale, prod_on_hold, hold_when, prod_actor)
                        cursor = hold_when
                        resume_when = _advance(cursor, 2, 6)
                        if resume_when is None:
                            continue            # still on hold at the end of the period
                        prod_step(prod_order, sale, prod_in_progress, resume_when, prod_actor)
                        cursor = resume_when

                # ── 7c. Optional progress payment mid-build ────────────────────
                outstanding = round(total_amount - paid_for(sale), 2)
                if outstanding > 0 and random.random() < 0.35:
                    mid_when = _advance(cursor, 0, 5)
                    if mid_when is not None:
                        part = round(outstanding * random.uniform(0.25, 0.5), 2)
                        if record_payment(sale, part, mid_when, creator, pay_seq):
                            counters["payments"] += 1
                            pay_seq += 1
                            if settle_if_clear(sale, mid_when, creator):
                                counters["fully_paid"] += 1

                # ── 8. Quality check ───────────────────────────────────────────
                if prod_quality and random.random() < 0.85:
                    qc_when = _advance(cursor, 4, 12)
                    if qc_when is None:
                        continue                # still on the bench
                    prod_step(prod_order, sale, prod_quality, qc_when, prod_actor)
                    cursor = qc_when
                elif random.random() > 0.5:
                    continue

                # ── 9. Production completed ────────────────────────────────────
                if random.random() > 0.88:
                    continue
                done_when = _advance(cursor, 1, 5)
                if done_when is None:
                    continue
                prod_step(prod_order, sale, prod_completed, done_when, prod_actor)
                cursor = done_when
                counters["prod_completed"] += 1
                audit(prod_actor, "production.status_updated", done_when,
                      target=f"order:{prod_order.id}",
                      detail=f"Updated status from 'Quality Check' to 'Completed' "
                             f"for order {prod_order.id}")

                # ── 10. Final invoice, then the balance ────────────────────────
                # Production being finished is NOT enough to close the sale.
                outstanding = round(total_amount - paid_for(sale), 2)
                if outstanding <= 0:
                    # Already settled during the build; nothing left to collect.
                    final_at = cursor
                else:
                    _final_inv, final_approved = raise_invoice(
                        sale, "final", cursor, creator
                    )
                    counters["invoices"] += 1
                    if final_approved is None:
                        continue                # invoice still awaiting approval
                    balance_when = _advance(final_approved, 0, 5)
                    if balance_when is None:
                        continue                # delivered goods, money not in yet
                    # Sized to the exact remaining balance so float dust can never
                    # leave a sale one cent short of Fully Paid.
                    if not record_payment(sale, outstanding, balance_when,
                                          creator, pay_seq):
                        continue
                    counters["payments"] += 1
                    pay_seq += 1
                    if not settle_if_clear(sale, balance_when, creator):
                        continue                # defensive: never mark Finished unpaid
                    counters["fully_paid"] += 1
                    final_at = balance_when

                # ── 11. Finished — only now, on delivery ───────────────────────
                if sale.status_id != sf_fully_paid.id:
                    continue
                finish_when = _advance(final_at, 1, 4)
                if finish_when is None:
                    continue
                set_sale_status(sale, sf_finished, finish_when, creator)
                counters["finished"] += 1
                for admin in admin_users:
                    sf_notify(admin,
                              f"🏁 Sale {sale.sale_ref} delivered and closed.",
                              finish_when, link=f"/m/sales_force/sales/{sale.id}/",
                              verb="sale.finished", level="success")

        self.stdout.write(
            f"Created {counters['sales']} sales "
            f"({counters['prod_orders']} pushed to production, "
            f"{counters['prod_completed']} built, "
            f"{counters['fully_paid']} fully paid, "
            f"{counters['finished']} finished)"
        )
        self.stdout.write(
            f"Recorded {counters['payments']} payments across "
            f"{counters['invoices']} invoices and {counters['charges']} additional charges"
        )
        stats.update(counters)

        # ── Settle stock movements in date order ───────────────────────────────
        # Every draw production queued, plus periodic stock counts, replayed
        # oldest-first so each line's running balance is correct at every point
        # in its history. A line that crosses its reorder point raises the low
        # stock alert there and then, and the purchase order lands a few days
        # later — which is the only way a restock can appear at a plausible
        # moment rather than being bolted on at the end of the period.
        movements = [
            (when, "usage", item, -used, ref, note, actor)
            for when, item, used, ref, note, actor in stock_draws
        ]

        # Physical stock counts, which every real store runs periodically.
        for item, created_when in random.sample(consumables, k=min(10, len(consumables))):
            adj_when = _advance(created_when, 10, 40)
            if adj_when is None:
                continue
            movements.append((
                adj_when, "adjustment", item, random.choice([-6, -4, -2, 2, 3]),
                "Stock count", "Physical count correction.", random.choice(admin_users),
            ))

        movements.sort(key=lambda m: m[0])
        balance = dict(opening_qty)        # item.pk -> stock on hand at this point
        pending_restock = {}               # item.pk -> when the delivery arrives
        by_pk = {it.pk: it for it, _w in consumables}
        low_seen = set()
        restocks = 0

        def land_restock(pk, due):
            """Check a purchase order in and put the line back to working stock."""
            nonlocal restocks
            r_item = by_pk[pk]
            added = max(10, int(opening_qty.get(pk, 100) * random.uniform(0.55, 1.0)))
            balance[pk] = balance.get(pk, 0) + added
            r_actor = random.choice(admin_users)
            r_trans = InvTransaction.objects.create(
                item=r_item, quantity_change=added, transaction_type="restock",
                quantity_after=balance[pk],
                reference=f"PO-{random.randint(1000, 9999)} / {random.choice(RESTOCK_SUPPLIERS)}",
                notes="Restock delivery received and checked in.",
                location=r_item.location, performed_by=r_actor,
            )
            _stamp(r_trans, created_at=due)
            audit(r_actor, "inventory.transaction.add", due,
                  target=f"item:{r_item.item_id}",
                  detail=f"Restock transaction: {added} units of "
                         f"'{r_item.name}' (new qty: {balance[pk]})")
            restocks += 1
            pending_restock.pop(pk, None)
            low_seen.discard(pk)

        for when, kind, item, change, ref, note, actor in movements:
            # Every purchase order due before this movement has landed by now.
            for pk, due in sorted(pending_restock.items(), key=lambda kv: kv[1]):
                if due <= when:
                    land_restock(pk, due)

            on_hand = balance.get(item.pk, 0)
            if change < 0:
                # Can't issue what isn't on the shelf.
                change = -min(-change, on_hand)
                if change == 0:
                    continue
            elif on_hand + change < 0:
                change = abs(change)
            balance[item.pk] = on_hand + change

            trans = InvTransaction.objects.create(
                item=item, quantity_change=change, transaction_type=kind,
                quantity_after=balance[item.pk], reference=ref, notes=note,
                location=item.location, performed_by=actor,
            )
            _stamp(trans, created_at=when)
            verb = {"usage": "Usage", "adjustment": "Adjustment"}[kind]
            audit(actor, "inventory.transaction.add", when,
                  target=f"item:{item.item_id}",
                  detail=f"{verb} transaction: {abs(change)} units of "
                         f"'{item.name}' (new qty: {balance[item.pk]})")

            # Crossed the reorder point — alert now, order raised, stock in a
            # few days. Only one alert per line until the delivery arrives.
            if (balance[item.pk] <= item.min_quantity
                    and item.pk not in low_seen
                    and item.pk not in pending_restock):
                low_seen.add(item.pk)
                for admin in admin_users:
                    notify(admin,
                           f"⚠ Low stock: {item.name} ({item.item_id}) — "
                           f"{balance[item.pk]} {item.unit} left",
                           when, module="inventory", verb="inventory.low_stock",
                           level="warning", link=f"/m/inventory/items/{item.id}/")
                due = _advance(when, 1, 6)
                if due is not None:
                    pending_restock[item.pk] = due

        # Deliveries still outstanding at the end of the period are checked in
        # at their due date; a line left below its reorder point with no order
        # raised simply shows as low stock today, which is realistic.
        for pk, due in sorted(pending_restock.items(), key=lambda kv: kv[1]):
            land_restock(pk, due)

        # Write the final balances back onto the items themselves.
        for item, _created in consumables:
            if item.pk in balance and balance[item.pk] != item.quantity:
                item.quantity = balance[item.pk]
                item.save(update_fields=["quantity"])
                last = (InvTransaction.objects
                        .filter(item=item).order_by("-created_at").first())
                if last:
                    _stamp(item, updated_at=last.created_at)

        self.stdout.write(
            f"Recorded {len(stock_draws)} material issues and {restocks} restocks"
        )
        stats["restocks"] = restocks

        # ── Items moved between locations ──────────────────────────────────────
        moves = 0
        for item, created_when in inventory_items:
            if random.random() > 0.18:
                continue
            move_when = _advance(created_when, 5, 40)
            if move_when is None:
                continue
            new_location = random.choice([l for l in LOCATION_NAMES if l != item.location])
            actor = pick_user()
            LocationHistory.objects.filter(item=item, is_current=True).update(is_current=False)
            hist = LocationHistory.objects.create(
                item=item,
                old_location=item.location,
                new_location=new_location,
                notes=random.choice([
                    "Moved during workshop reorganisation.",
                    "Relocated closer to the job it's needed for.",
                    "Returned to its proper store.",
                    "",
                ]),
                changed_by=actor,
                is_current=True,
            )
            _stamp(hist, created_at=move_when, updated_at=move_when)
            item.location = new_location
            item.save(update_fields=["location"])
            _stamp(item, updated_at=move_when)
            audit(actor, "inventory.item.edit", move_when,
                  target=f"item:{item.item_id}",
                  detail=f"Updated item '{item.name}' ({item.item_id})")
            moves += 1
        self.stdout.write(f"Recorded {moves} location moves")

        # ── Tool checkouts ─────────────────────────────────────────────────────
        # Walked per item in order, so an item is only ever "checked_out" when it
        # genuinely has an open checkout — the old script randomised the status
        # independently of whether any checkout row existed.
        checkouts = 0
        open_checkouts = 0
        for item, created_when in inventory_items:
            if item.item_type != "portable" or random.random() > 0.55:
                continue
            cursor = created_when
            for _ in range(random.randint(1, 3)):
                out_when = _advance(cursor, 2, 20)
                if out_when is None:
                    break
                holder = random.choice(all_users)
                expected = out_when.date() + timedelta(days=random.randint(1, 7))
                while expected.weekday() == 6:
                    expected += timedelta(days=1)

                checkout = InvCheckout.objects.create(
                    item=item,
                    quantity=1,
                    checked_out_by=holder,
                    purpose=random.choice(CHECKOUT_PURPOSES),
                    destination=random.choice(CHECKOUT_DESTINATIONS),
                    expected_return=expected,
                    authorized_by=random.choice(admin_users),
                    created_by=holder,
                )
                _stamp(checkout, checked_out_at=out_when)
                checkouts += 1
                audit(holder, "inventory.checkout.create", out_when,
                      target=f"checkout:{checkout.id}",
                      detail=f"Checked out '{item.name}' (qty: 1) to user ID {holder.id}")

                back_when = _advance(out_when, 1, 9) if random.random() < 0.75 else None
                if back_when is None:
                    item.status = "checked_out"
                    item.save(update_fields=["status"])
                    _stamp(item, updated_at=out_when)
                    open_checkouts += 1
                    break

                condition = random.choices(
                    ["good", "fair", "poor", "damaged"], weights=[75, 18, 5, 2]
                )[0]
                InvCheckout.objects.filter(pk=checkout.pk).update(
                    actual_return=back_when.date(),
                    returned_condition=condition,
                    return_notes=random.choice([
                        "", "Item in good condition", "Minor wear noted",
                        "Blade needs replacing", "",
                    ]),
                    returned_at=back_when,
                )
                audit(holder, "inventory.checkout.return", back_when,
                      target=f"checkout:{checkout.id}",
                      detail=f"Returned '{item.name}' (condition: {condition})")
                if condition in ("poor", "damaged") and condition != item.condition:
                    item.condition = condition
                    item.save(update_fields=["condition"])
                    _stamp(item, updated_at=back_when)
                cursor = back_when
        self.stdout.write(
            f"Created {checkouts} tool checkouts ({open_checkouts} still out)"
        )
        stats["checkouts"] = checkouts

        # ── Inter-com ──────────────────────────────────────────────────────────
        channel_objs = {}
        first_when = _at(working_days[0])
        for name, slug, description in CHANNELS:
            channel, made = IcChannel.objects.get_or_create(
                slug=slug,
                defaults={
                    "name": name,
                    "description": description,
                    "channel_type": "public",
                    "created_by": admin_users[0],
                },
            )
            if made:
                _stamp(channel, created_at=first_when, updated_at=first_when)
                audit(admin_users[0], "inter_com.channel_created", first_when,
                      target=f"channel:{slug}", detail=f"Created channel '{name}'")
            channel_objs[slug] = channel

        membership = {
            "general":          all_users,
            "production-floor": all_users,
            "sales-team":       [u for u in all_users if u.username in
                                 ("admin01", "admin02", "user01", "user02")],
            "showroom":         [u for u in all_users if u.username in
                                 ("admin02", "user03")],
        }
        for slug, members in membership.items():
            channel = channel_objs[slug]
            for user in members:
                join_when = _at(working_days[random.randint(0, 2)])
                member, made = IcChannelMember.objects.get_or_create(
                    channel=channel, user=user,
                    defaults={"role": "owner" if user == admin_users[0] else "member"},
                )
                if made:
                    _stamp(member, joined_at=join_when)
                    audit(user, "inter_com.channel_joined", join_when,
                          target=f"channel:{slug}",
                          detail=f"Joined channel '{channel.name}'")

        def add_read_receipts(message, readers, when):
            for reader in readers:
                if reader.id == message.sender_id or random.random() > 0.72:
                    continue
                read_when = _advance(when, 0, 1)
                if read_when is None:
                    continue
                receipt, made = IcReadReceipt.objects.get_or_create(
                    message=message, user=reader
                )
                if made:
                    _stamp(receipt, read_at=read_when)

        message_count = 0
        for slug, members in membership.items():
            channel = channel_objs[slug]
            pool = CHANNEL_MESSAGES[slug]
            for day in _pick_days(working_days, random.randint(45, 80)):
                when = _at(day)
                sender = random.choice(members)
                message = IcMessage.objects.create(
                    message_type="channel", channel=channel, sender=sender,
                    content=random.choice(pool),
                )
                _stamp(message, created_at=when, updated_at=when)
                message_count += 1
                audit(sender, "inter_com.channel_message_sent", when,
                      target=f"channel:{slug}",
                      detail=f"Sent a message in '{channel.name}'")
                add_read_receipts(message, members, when)

                # Threaded replies — the parent FK exists but was never used.
                if random.random() < 0.28:
                    reply_cursor = when
                    for _ in range(random.randint(1, 2)):
                        reply_cursor = _advance(reply_cursor, 0, 0)
                        if reply_cursor is None:
                            break
                        replier = random.choice([u for u in members if u != sender] or members)
                        reply = IcMessage.objects.create(
                            message_type="channel", channel=channel, sender=replier,
                            content=random.choice(CHANNEL_REPLIES), parent=message,
                        )
                        _stamp(reply, created_at=reply_cursor, updated_at=reply_cursor)
                        message_count += 1
                        add_read_receipts(reply, members, reply_cursor)

            _stamp(channel, updated_at=_at(working_days[-1]))

        # Announcements in General, from the admins.
        general = channel_objs["general"]
        for text, day in zip(ANNOUNCEMENTS, _pick_days(working_days, len(ANNOUNCEMENTS))):
            when = _at(day)
            sender = random.choice(admin_users)
            announcement = IcMessage.objects.create(
                message_type="announcement", channel=general, sender=sender, content=text,
            )
            _stamp(announcement, created_at=when, updated_at=when)
            message_count += 1
            audit(sender, "inter_com.announcement_posted", when,
                  target=f"channel:general", detail="Posted an announcement")
            add_read_receipts(announcement, all_users, when)
            for user in all_users:
                if user != sender:
                    notify(user, text, when, module="inter_com",
                           verb="announcement.posted", link="/m/inter_com/")

        # Direct conversations.
        for i, sender in enumerate(all_users):
            for recipient in all_users[i + 1:]:
                if random.random() > 0.8:
                    continue
                p1 = sender if sender.id < recipient.id else recipient
                p2 = recipient if sender.id < recipient.id else sender
                conv, made = IcConversation.objects.get_or_create(
                    participant_1=p1, participant_2=p2
                )
                thread_days = _pick_days(working_days, random.randint(6, 20))
                if made:
                    opened = _at(thread_days[0])
                    _stamp(conv, created_at=opened, last_message_at=opened)
                last_when = None
                for day in thread_days:
                    when = _at(day)
                    author = random.choice([p1, p2])
                    message = IcMessage.objects.create(
                        message_type="direct", conversation=conv, sender=author,
                        content=random.choice(DIRECT_MESSAGES),
                    )
                    _stamp(message, created_at=when, updated_at=when)
                    message_count += 1
                    last_when = when if last_when is None or when > last_when else last_when
                    audit(author, "inter_com.message_sent", when,
                          target=f"conversation:{conv.id}",
                          detail="Sent a direct message")
                    add_read_receipts(message, [p1, p2], when)
                if last_when:
                    _stamp(conv, last_message_at=last_when)

        self.stdout.write(f"Created {message_count} inter-com messages")
        stats["messages"] = message_count

        # ── Final summary ──────────────────────────────────────────────────────
        from core.models import AuditLog, Notification
        self.stdout.write(self.style.SUCCESS("\nPopulation complete!"))
        self.stdout.write(f"  Users:                {len(all_users)} ({stats['sessions']} sessions)")
        self.stdout.write(f"  Bank accounts:        {stats['banks']}")
        self.stdout.write(f"  Customers:            {stats['customers']}")
        self.stdout.write(f"  Sales:                {stats['sales']}")
        self.stdout.write(f"    additional charges: {stats['charges']}")
        self.stdout.write(f"    sale notes:         {stats['sale_notes']}")
        self.stdout.write(f"  Invoices:             {stats['invoices']}")
        self.stdout.write(f"  Payments:             {stats['payments']}")
        self.stdout.write(f"  Fully paid sales:     {stats['fully_paid']}")
        self.stdout.write(f"  Finished sales:       {stats['finished']}")
        self.stdout.write(f"  Production orders:    {stats['prod_orders']} "
                          f"({stats['prod_completed']} completed)")
        self.stdout.write(f"  Social leads:         {stats['leads']} "
                          f"({stats['lead_notes']} notes)")
        self.stdout.write(f"  Inventory items:      {stats['items']} "
                          f"({stats['restocks']} restocks, {stats['checkouts']} checkouts)")
        self.stdout.write(f"  Inter-com messages:   {stats['messages']}")
        self.stdout.write(f"  Audit rows:           {AuditLog.objects.count()}")
        self.stdout.write(f"  Notifications:        {Notification.objects.count()}")
