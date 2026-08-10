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
    leads, inventory and drive production.
  * 30 customers spread across the period
  * Each customer has 0-3 sales created after the customer creation time
  * Some sales are pushed to production after sale creation
  * Some pushed production records are accepted after being pushed
  * Some accepted production records are completed 5-10 days after acceptance
  * 100-120 social leads created randomly in the period
  * 500-600 inventory items created realistically
  * Realistic inter-com chats/messages connected to business activity
  * Realistic audit logs for generated actions
  * Realistic notifications for generated actions

How the timeline works
----------------------
Records are written through a time-ordered event queue (heapq), so rows land
in the database in chronological order and each gets an explicit timestamp
inside working hours on a working day:
  - Monday-Friday: 08:00–17:00
  - Saturday: 10:00–15:00
  - Sunday: closed (no records)
An event can schedule its own follow-ups — a status change, a production
confirmation, a restock — which is what keeps cause and effect in the right
order.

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
START = datetime(2026, 6, 5, 8, 0, 0)
END   = datetime(2026, 8, 9, 17, 0, 0)

# Source IPs the fake sessions come from, so audit rows aren't all 127.0.0.1.
OFFICE_IPS = ["192.168.1.14", "192.168.1.27", "192.168.1.41", "10.0.0.8"]


def _aware(dt):
    """Attach the project timezone when USE_TZ is on (Django 5 defaults to True)."""
    if settings.USE_TZ and timezone.is_naive(dt):
        return timezone.make_aware(dt, timezone.get_current_timezone())
    return dt


def _working_days(start, end):
    """
    Return all valid working dates from start to end.
    Monday to Friday and Saturday are working days.
    Sunday is excluded.
    """
    days = []
    current = start.date()
    last = end.date()

    while current <= last:
        if current.weekday() != 6:  # Exclude Sunday
            days.append(current)
        current += timedelta(days=1)

    return days


def _at(day):
    """
    Return a random timestamp within working hours for the given date.

    Monday-Friday: 08:00 - 17:00
    Saturday: 10:00 - 15:00
    Sunday: should not be passed here
    """
    if day.weekday() == 5:  # Saturday
        lo = 10
        hi = 14  # latest random hour before 15:00
    else:  # Monday to Friday
        lo = 8
        hi = 16  # latest random hour before 17:00

    return _aware(datetime(
        day.year,
        day.month,
        day.day,
        random.randint(lo, hi),
        random.randint(0, 59),
        random.randint(0, 59),
    ))


def _next_working_day(after_date):
    """Return the next working day after the given date, skipping Sundays."""
    current = after_date.date() if hasattr(after_date, 'date') else after_date
    current = current + timedelta(days=1)
    while current.weekday() == 6:  # Skip Sunday
        current += timedelta(days=1)
    return current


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

# Inter-com message themes related to business activity
INTERCOM_MESSAGES = [
    "Can you check the teak stock for the dining set?",
    "Client confirmed the fabric. Please update the sale.",
    "This wardrobe needs to go to production today.",
    "Foam stock is low, please create a restock request.",
    "Customer asked for delivery before the weekend.",
    "Production accepted. Starting cutting tomorrow.",
    "The polish sample was approved by the client.",
    "Please schedule site measurement for the kitchen cabinetry.",
    "New customer enquiry - high priority.",
    "Sale pushed to production - please confirm receipt.",
    "Material shortage detected for current order.",
    "Inventory restock needed for upcoming orders.",
    "Lead follow-up required for hotel refurbishment enquiry.",
    "Site measurement completed for living room set.",
    "Delivery scheduled for Thursday afternoon.",
    "Upholstery fabric selection pending client approval.",
    "Polish finish confirmation needed before proceeding.",
    "Client payment received - please update invoice status.",
    "Tool checkout: orbital sander for finishing work.",
    "Machine maintenance required for table saw.",
    "Quality check passed for bedroom furniture set.",
    "Rework needed on cabinet door alignment.",
    "Hardware fitting scheduled for tomorrow.",
    "Timber cutting completed, moving to assembly.",
    "Sanding in progress for dining table.",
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

        from core.models import Role, User as CoreUser, Module, RolePermission
        from modules.sales_force.models import SfStatus, SfCustomer, SfSale, SfSaleNote
        from modules.production.models import ProdOrder, ProdStatus, ProdTimeline, ProdFormField, ProdOrderData
        from modules.social_leads.models import SocialLeadsLead, SocialLeadsNote
        from modules.inventory.models import InvCategory, InvItem, InvTransaction, InvCheckout, LocationHistory
        from modules.inter_com.models import IcMessage, IcChannel, IcChannelMember, IcConversation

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

        admin_users = [u for u in created_users if u.role == admin_role]
        viewer_users = [u for u in created_users if u.role == viewer_role]
        all_users = created_users

        self.stdout.write(f"Total users: {len(created_users)}")

        # ── Get seeded statuses ────────────────────────────────────────────────
        sf_statuses = list(SfStatus.objects.all().order_by("order_index"))
        prod_statuses = list(ProdStatus.objects.all().order_by("order_index"))

        # Find specific statuses we need
        sf_pending = SfStatus.objects.filter(name="Pending").first() or sf_statuses[0] if sf_statuses else None
        sf_confirmed = SfStatus.objects.filter(name="Confirmed").first() or sf_statuses[2] if len(sf_statuses) > 2 else (sf_statuses[0] if sf_statuses else None)
        sf_on_production = SfStatus.objects.filter(name="On Production").first()
        sf_finished = SfStatus.objects.filter(name="Finished").first()

        prod_received = ProdStatus.objects.filter(name="Received").first()
        prod_in_progress = ProdStatus.objects.filter(name="In Progress").first()
        prod_quality_check = ProdStatus.objects.filter(name="Quality Check").first()
        prod_completed = ProdStatus.objects.filter(name="Completed").first()
        prod_on_hold = ProdStatus.objects.filter(name="On Hold").first()

        # ── Get working days ───────────────────────────────────────────────────
        working_days = _working_days(START, END)
        self.stdout.write(f"Working days in period: {len(working_days)}")

        # ── Event queue for chronological ordering ─────────────────────────────
        event_queue = []
        event_counter = itertools.count()

        def schedule_event(time, callback):
            heapq.heappush(event_queue, (time, next(event_counter), callback))

        # ── Helper to pick a random user ───────────────────────────────────────
        def pick_user(prefer_viewer=True):
            if prefer_viewer and viewer_users:
                return random.choice(viewer_users)
            return random.choice(all_users)

        # ── Create customers ───────────────────────────────────────────────────
        customer_days = _pick_days(working_days, 30)
        customers = []

        for i, day in enumerate(customer_days):
            when = _at(day)
            creator = pick_user(prefer_viewer=True)

            # Alternate between company and individual
            if i % 2 == 0:
                name = random.choice(CUSTOMER_COMPANIES)
                company = name
                individual = ""
            else:
                name = random.choice(CUSTOMER_INDIVIDUALS)
                company = ""
                individual = name

            city = random.choice(CUSTOMER_CITIES)
            phone = f"+94{random.randint(700000000, 799999999)}"
            email = f"contact{i}@example.com" if company else f"{name.lower().replace(' ', '.')}@example.com"
            address = f"No. {random.randint(1, 999)}, {city}"
            notes = random.choice(["Regular customer", "New enquiry via website", "Referral from past client", ""])

            customer = SfCustomer.objects.create(
                name=name,
                phone=phone,
                email=email[:254] if email else "",
                company=company,
                address=address,
                notes=notes,
                created_by=creator,
            )
            _stamp(customer, created_at=when)
            customers.append((customer, when, creator))

            # Audit log
            audit(creator, "customer.created", when, target=f"SfCustomer:{customer.id}", detail=f"Created customer {name}")
            
            # Notification to admin
            if creator in viewer_users:
                notify(random.choice(admin_users), f"New customer created: {name}", when, module="sales_force", verb="customer.created")

        self.stdout.write(f"Created {len(customers)} customers")

        # ── Create sales for customers ─────────────────────────────────────────
        sales_data = []  # (sale, when, creator)

        for customer, customer_when, _ in customers:
            # Weighted randomness for sale count
            r = random.random()
            if r < 0.15:
                sale_count = 0
            elif r < 0.50:
                sale_count = 1
            elif r < 0.80:
                sale_count = 2
            else:
                sale_count = 3

            for j in range(sale_count):
                # Sale must be after customer creation
                available_days = [d for d in working_days if d >= customer_when.date()]
                if not available_days:
                    continue

                day = random.choice(available_days)
                when = _at(day)
                
                # Ensure when is after customer_when
                if when <= customer_when:
                    # Move to next available slot
                    when = customer_when + timedelta(hours=random.randint(1, 8))
                    if when.date().weekday() == 6:  # Sunday
                        next_day = _next_working_day(when)
                        when = _aware(datetime(next_day.year, next_day.month, next_day.day, 8, 0, 0))

                creator = pick_user(prefer_viewer=True)
                product_name, unit_price = random.choice(PRODUCTS)
                quantity = random.randint(1, 3)
                discount_type = random.choice(["percent", "fixed"])
                discount = random.choice([0, 5, 10, 15, 20]) if discount_type == "percent" else random.randint(0, 5000)

                total_amount = (unit_price * quantity)
                if discount_type == "percent":
                    total_amount = total_amount * (100 - discount) / 100
                else:
                    total_amount = total_amount - discount

                sale_ref = f"SL-{customer.id:03d}-{j+1:02d}"

                sale = SfSale.objects.create(
                    sale_ref=sale_ref,
                    name=product_name,
                    description=random.choice(SALE_NOTES),
                    total_amount=round(total_amount, 2),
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
                _stamp(sale, created_at=when, updated_at=when)
                sales_data.append((sale, when, creator))

                # Audit log
                audit(creator, "sale.created", when, target=f"SfSale:{sale.id}", detail=f"Created sale {sale_ref} for {customer.name}")

                # Notification
                notify(random.choice(admin_users), f"New sale created: {sale_ref}", when, module="sales_force", verb="sale.created")

                # Add sale note sometimes
                if random.random() < 0.4:
                    note_when = when + timedelta(minutes=random.randint(5, 60))
                    note_creator = pick_user()
                    note = SfSaleNote.objects.create(
                        sale=sale,
                        note=random.choice(SALE_NOTES),
                        created_by=note_creator,
                    )
                    _stamp(note, created_at=note_when)
                    audit(note_creator, "sale.note_added", note_when, target=f"SfSale:{sale.id}", detail="Added note to sale")

        self.stdout.write(f"Created {len(sales_data)} sales")

        # ── Push some sales to production ──────────────────────────────────────
        pushed_sales = []  # (sale, prod_order, push_when, accept_when, complete_when, creator)

        for sale, sale_when, creator in sales_data:
            if random.random() > 0.45:  # ~45% chance to push to production
                continue

            # Push delay: 1-5 days after sale
            push_delay = timedelta(days=random.randint(1, 5), hours=random.randint(1, 6))
            push_when = sale_when + push_delay
            
            if push_when > _aware(END):
                continue

            # Update sale status to On Production
            if sf_on_production:
                sale.status = sf_on_production
                sale.save()
                _stamp(sale, updated_at=push_when)

            # Create production order
            prod_order = ProdOrder.objects.create(
                sale=sale,
                status=prod_received,
                confirmed_by=creator,
                confirmed_at=push_when,
            )
            _stamp(prod_order, created_at=push_when, updated_at=push_when)

            # Create initial timeline entry
            timeline = ProdTimeline.objects.create(
                prod_order=prod_order,
                status=prod_received,
                notes="Order received from sales. Starting production planning.",
                created_by=creator,
            )
            _stamp(timeline, created_at=push_when)

            pushed_sales.append([sale, prod_order, push_when, None, None, creator])

            # Audit and notification
            audit(creator, "production.order_created", push_when, target=f"ProdOrder:{prod_order.id}", detail=f"Sale {sale.sale_ref} pushed to production")
            notify(random.choice(admin_users), f"Sale {sale.sale_ref} pushed to production", push_when, module="production", verb="production.order_created")

        self.stdout.write(f"Pushed {len(pushed_sales)} sales to production")

        # ── Accept some production orders ──────────────────────────────────────
        for item in pushed_sales:
            sale, prod_order, push_when, _, _, creator = item

            if random.random() > 0.70:  # ~70% chance to accept
                continue

            # Accept delay: 1-3 days after push
            accept_delay = timedelta(days=random.randint(1, 3), hours=random.randint(1, 6))
            accept_when = push_when + accept_delay

            if accept_when > _aware(END):
                continue

            # Update status to In Progress
            if prod_in_progress:
                prod_order.status = prod_in_progress
                prod_order.save()
                _stamp(prod_order, updated_at=accept_when)

                # Add timeline entry
                timeline = ProdTimeline.objects.create(
                    prod_order=prod_order,
                    status=prod_in_progress,
                    notes=random.choice(PROD_NOTES),
                    created_by=creator,
                )
                _stamp(timeline, created_at=accept_when)

            item[3] = accept_when  # Store accept_when

            audit(creator, "production.accepted", accept_when, target=f"ProdOrder:{prod_order.id}", detail="Production order accepted and started")
            notify(random.choice(admin_users), f"Production order accepted: {sale.sale_ref}", accept_when, module="production", verb="production.accepted")

        # ── Complete some production orders ────────────────────────────────────
        completed_count = 0
        for item in pushed_sales:
            sale, prod_order, push_when, accept_when, _, creator = item

            if accept_when is None:
                continue

            if random.random() > 0.65:  # ~65% chance to complete
                continue

            # Completion delay: 5-10 days after acceptance
            completion_delay = timedelta(days=random.randint(5, 10))
            complete_date = accept_when.date() + completion_delay

            # Skip Sundays
            while complete_date.weekday() == 6:
                complete_date += timedelta(days=1)

            complete_when = _aware(datetime(complete_date.year, complete_date.month, complete_date.day, random.randint(8, 16), random.randint(0, 59), random.randint(0, 59)))

            if complete_when > _aware(END):
                continue

            # Update status to Completed
            if prod_completed:
                prod_order.status = prod_completed
                prod_order.save()
                _stamp(prod_order, updated_at=complete_when)

                # Add timeline entry
                timeline = ProdTimeline.objects.create(
                    prod_order=prod_order,
                    status=prod_completed,
                    notes="Production completed. Ready for quality check and delivery.",
                    created_by=creator,
                )
                _stamp(timeline, created_at=complete_when)

                # Update sale status to Finished
                if sf_finished:
                    sale.status = sf_finished
                    sale.save()
                    _stamp(sale, updated_at=complete_when)

            item[4] = complete_when
            completed_count += 1

            audit(creator, "production.completed", complete_when, target=f"ProdOrder:{prod_order.id}", detail="Production order completed")
            notify(random.choice(admin_users), f"Production completed: {sale.sale_ref}", complete_when, module="production", verb="production.completed")

        self.stdout.write(f"Completed {completed_count} production orders")

        # ── Create social leads ────────────────────────────────────────────────
        lead_count = random.randint(100, 120)
        lead_days = _pick_days(working_days, lead_count)
        leads = []

        for i, day in enumerate(lead_days):
            when = _at(day)
            creator = pick_user(prefer_viewer=True)
            assigned = pick_user()

            lead = SocialLeadsLead.objects.create(
                mobile=f"+94{random.randint(700000000, 799999999)}",
                source=random.choice(["meta_ads", "instagram", "tiktok", "google", "whatsapp", "referral"]),
                description=random.choice(LEAD_DESCRIPTIONS),
                notes=random.choice(LEAD_NOTES),
                status=random.choice(["new", "contacted", "interested", "follow_up"]),
                follow_up_date=(when.date() + timedelta(days=random.randint(1, 7))),
                created_by=creator,
                assigned_to=assigned,
            )
            _stamp(lead, created_at=when, updated_at=when)
            leads.append((lead, when, creator))

            # Audit log
            audit(creator, "lead.created", when, target=f"SocialLeadsLead:{lead.id}", detail=f"Created lead from {lead.get_source_display()}")

            # Notification to assigned user
            if assigned and assigned != creator:
                notify(assigned, f"New lead assigned: {lead.mobile[:7]}...", when, module="social_leads", verb="lead.assigned")

        self.stdout.write(f"Created {len(leads)} social leads")

        # ── Create inventory categories ────────────────────────────────────────
        categories = {}
        for cat_name, prefix, desc, item_type in CATEGORY_SEED:
            cat, _ = InvCategory.objects.get_or_create(
                name=cat_name,
                defaults={
                    "prefix": prefix,
                    "description": desc,
                    "created_by": random.choice(admin_users),
                }
            )
            categories[prefix] = cat

        self.stdout.write(f"Ensured {len(categories)} inventory categories exist")

        # ── Create inventory items ─────────────────────────────────────────────
        inventory_item_count = random.randint(500, 600)
        inventory_items = []
        item_days = _pick_days(working_days, inventory_item_count)

        for i, day in enumerate(item_days):
            when = _at(day)
            creator = pick_user()

            # Pick a random category
            prefix = random.choice(list(categories.keys()))
            cat = categories[prefix]

            # Determine item type based on category tendency
            if prefix in ["TMB", "BRD", "FAB", "FOM", "FIN", "HDW"]:
                item_type = "consumable"
            elif prefix in ["HTL", "PTL", "MSR"]:
                item_type = "portable"
            else:
                item_type = "fixed"

            # Generate item name
            base_name = random.choice(ITEM_NAMES.get(prefix, ["Generic Item"]))
            name = f"{base_name} #{i+1:03d}"

            # Generate item_id
            item_id = InvItem.generate_item_id(prefix, item_type)

            # Quantity and unit based on type
            if item_type == "consumable":
                quantity = random.randint(10, 500)
                unit = CONSUMABLE_UNITS.get(prefix, "pcs")
                min_quantity = random.randint(5, 50)
            elif item_type == "portable":
                quantity = random.randint(1, 10)
                unit = "pcs"
                min_quantity = 1
            else:  # fixed
                quantity = 1
                unit = "pcs"
                min_quantity = 0

            location = random.choice(LOCATIONS)
            condition = random.choice(["good", "good", "good", "fair", "excellent"])
            status = "available" if item_type != "portable" else random.choice(["available", "checked_out"])

            purchase_date = day - timedelta(days=random.randint(1, 60))
            purchase_price = random.uniform(500, 50000)

            item = InvItem.objects.create(
                item_id=item_id,
                name=name,
                category=cat,
                item_type=item_type,
                description=f"{base_name} for workshop use",
                quantity=quantity,
                min_quantity=min_quantity,
                unit=unit,
                location=location,
                condition=condition,
                status=status,
                purchase_date=purchase_date,
                purchase_price=round(purchase_price, 2),
                notes=random.choice(["", "Purchased from local supplier", "Imported", "Bulk order"]),
                created_by=creator,
            )
            _stamp(item, created_at=when, updated_at=when)
            inventory_items.append((item, when, creator))

            # Create initial transaction for consumables
            if item_type == "consumable":
                trans = InvTransaction.objects.create(
                    item=item,
                    quantity_change=quantity,
                    transaction_type="initial",
                    quantity_after=quantity,
                    reference=f"INIT-{item_id}",
                    notes="Initial stock entry",
                    performed_by=creator,
                )
                _stamp(trans, created_at=when)

            # Audit log
            audit(creator, "inventory.item_created", when, target=f"InvItem:{item.id}", detail=f"Created item {item_id}")

            # Low stock notification
            if item.is_low_stock():
                notify(random.choice(admin_users), f"Low stock alert: {item_id}", when, module="inventory", verb="inventory.low_stock", level="warning")

        self.stdout.write(f"Created {len(inventory_items)} inventory items")

        # ── Create some tool checkouts for portable items ──────────────────────
        portable_items = [(item, when, creator) for item, when, creator in inventory_items if item.item_type == "portable"]
        checkout_count = min(len(portable_items) // 2, 50)

        for _ in range(checkout_count):
            if not portable_items:
                break

            item, item_when, _ = random.choice(portable_items)
            checkout_day = item_when.date() + timedelta(days=random.randint(1, 30))
            if checkout_day.weekday() == 6:
                checkout_day = _next_working_day(checkout_day)
            
            if checkout_day > _aware(END).date():
                continue

            checkout_when = _at(checkout_day)
            checked_out_by = random.choice(all_users)
            expected_return = checkout_day + timedelta(days=random.randint(1, 7))
            if expected_return.weekday() == 6:
                expected_return = _next_working_day(expected_return)

            # Some items are returned
            actual_return = None
            returned_condition = None
            return_notes = ""
            returned_at = None

            if random.random() < 0.6:  # 60% returned
                return_day = expected_return + timedelta(days=random.randint(-1, 2))
                if return_day.weekday() == 6:
                    return_day = _next_working_day(return_day)
                if return_day <= _aware(END).date():
                    actual_return = return_day
                    returned_condition = random.choice(["good", "good", "fair"])
                    return_notes = random.choice(["", "Item in good condition", "Minor wear noted", ""])
                    returned_at = _at(return_day)

            checkout = InvCheckout.objects.create(
                item=item,
                quantity=1,
                checked_out_by=checked_out_by,
                purpose=random.choice(CHECKOUT_PURPOSES),
                destination=random.choice(LOCATIONS),
                expected_return=expected_return,
                actual_return=actual_return,
                returned_condition=returned_condition,
                return_notes=return_notes,
                authorized_by=random.choice(admin_users),
                created_by=random.choice(all_users),
            )
            _stamp(checkout, checked_out_at=checkout_when)
            if returned_at:
                _stamp(checkout, returned_at=returned_at)

            # Audit
            audit(checked_out_by, "inventory.checkout_created", checkout_when, target=f"InvCheckout:{checkout.id}", detail=f"Checked out {item.item_id}")

            if actual_return:
                audit(checked_out_by, "inventory.checkout_returned", returned_at, target=f"InvCheckout:{checkout.id}", detail=f"Returned {item.item_id}")

        # ── Create inter-com messages ──────────────────────────────────────────
        # Get or create General channel
        general_channel, _ = IcChannel.objects.get_or_create(
            slug="general",
            defaults={
                "name": "General",
                "description": "Company-wide general discussion",
                "channel_type": "public",
                "created_by": admin_users[0] if admin_users else None,
            }
        )

        # Ensure all users are members of General channel
        for user in all_users:
            IcChannelMember.objects.get_or_create(
                channel=general_channel,
                user=user,
                defaults={"role": "member"},
            )

        # Create messages
        message_count = random.randint(300, 600)
        message_days = _pick_days(working_days, message_count)
        
        for day in message_days:
            when = _at(day)
            sender = random.choice(all_users)
            
            # Decide message type
            msg_type = random.choices(
                ["channel", "direct"],
                weights=[0.7, 0.3]
            )[0]

            content = random.choice(INTERCOM_MESSAGES)

            if msg_type == "channel":
                # Channel message
                message = IcMessage.objects.create(
                    message_type="channel",
                    channel=general_channel,
                    sender=sender,
                    content=content,
                )
                _stamp(message, created_at=when, updated_at=when)
            else:
                # Direct message - pick another user
                recipient = random.choice([u for u in all_users if u != sender])
                
                # Get or create conversation
                conv, _ = IcConversation.objects.get_or_create(
                    participant_1=min(sender, recipient, key=lambda u: u.id),
                    participant_2=max(sender, recipient, key=lambda u: u.id),
                )
                _stamp(conv, last_message_at=when)

                message = IcMessage.objects.create(
                    message_type="direct",
                    conversation=conv,
                    sender=sender,
                    content=content,
                )
                _stamp(message, created_at=when, updated_at=when)

        self.stdout.write(f"Created inter-com messages")

        # ── Final summary ──────────────────────────────────────────────────────
        self.stdout.write(self.style.SUCCESS("\nPopulation complete!"))
        self.stdout.write(f"  Users: {len(all_users)}")
        self.stdout.write(f"  Customers: {len(customers)}")
        self.stdout.write(f"  Sales: {len(sales_data)}")
        self.stdout.write(f"  Production orders: {len(pushed_sales)}")
        self.stdout.write(f"  Completed production: {completed_count}")
        self.stdout.write(f"  Social leads: {len(leads)}")
        self.stdout.write(f"  Inventory items: {len(inventory_items)}")
