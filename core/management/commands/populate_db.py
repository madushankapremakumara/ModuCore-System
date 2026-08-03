"""
python manage.py populate_db

Populates the app database with sample data:
1. Creates two users: one admin, one viewer
2. Creates 30 customers using both admin and viewer user accounts
3. Creates 50 sales using those 30 customers using both admin and viewer
4. Creates 100 leads in social_leads using both admin and viewer accounts
5. Creates 12 categories in inventory module
6. Creates 500 inventory items using those 12 categories using both admin and viewer accounts
"""
import random
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from datetime import timedelta


class Command(BaseCommand):
    help = "Populate the database with sample data for testing."

    def add_arguments(self, parser):
        parser.add_argument(
            '--reset',
            action='store_true',
            help='Clear existing data before populating',
        )

    def handle(self, *args, **options):
        from core.models import User, Role
        from modules.sales_force.models import SfCustomer, SfSale, SfStatus
        from modules.social_leads.models import SocialLeadsLead
        from modules.inventory.models import InvCategory, InvItem

        reset = options.get('reset', False)

        with transaction.atomic():
            # ── Step 1: Create Roles (if not exist) ───────────────────────────
            self.stdout.write("Step 1: Creating roles...")
            admin_role, _ = Role.objects.get_or_create(
                name="admin",
                defaults={"description": "Admin role with full access", "is_system": True}
            )
            viewer_role, _ = Role.objects.get_or_create(
                name="viewer",
                defaults={"description": "Viewer role with read-only access", "is_system": False}
            )
            self.stdout.write(f"  - Admin role: {admin_role.name}")
            self.stdout.write(f"  - Viewer role: {viewer_role.name}")

            # ── Step 2: Create Users ──────────────────────────────────────────
            self.stdout.write("\nStep 2: Creating users...")
            
            # Check if users already exist
            admin_user = User.objects.filter(username="admin_user").first()
            viewer_user = User.objects.filter(username="viewer_user").first()

            if not admin_user:
                admin_user = User.objects.create_user(
                    username="admin_user",
                    email="admin@example.com",
                    password="Admin@1234",
                    role=admin_role,
                    must_change_pw=False,
                )
                self.stdout.write("  Created admin user: admin_user / Admin@1234")
            else:
                self.stdout.write("  Admin user already exists: admin_user")

            if not viewer_user:
                viewer_user = User.objects.create_user(
                    username="viewer_user",
                    email="viewer@example.com",
                    password="Viewer@1234",
                    role=viewer_role,
                    must_change_pw=False,
                )
                self.stdout.write("  Created viewer user: viewer_user / Viewer@1234")
            else:
                self.stdout.write("  Viewer user already exists: viewer_user")

            # ── Reset option ──────────────────────────────────────────────────
            if reset:
                self.stdout.write("\nResetting existing data...")
                InvItem.objects.all().delete()
                InvCategory.objects.all().delete()
                SocialLeadsLead.objects.all().delete()
                SfSale.objects.all().delete()
                SfCustomer.objects.all().delete()
                self.stdout.write("  Cleared inventory items, categories, leads, sales, and customers.")

            # ── Step 3: Create 30 Customers ───────────────────────────────────
            self.stdout.write("\nStep 3: Creating 30 customers...")
            
            # Check if customers already exist
            if SfCustomer.objects.count() >= 30:
                self.stdout.write("  Customers already exist. Skipping customer creation.")
                customers = list(SfCustomer.objects.all()[:30])
            else:
                first_names = ["John", "Jane", "Michael", "Sarah", "David", "Emily", 
                              "Robert", "Lisa", "William", "Emma", "James", "Olivia",
                              "Daniel", "Sophia", "Matthew", "Isabella", "Andrew", "Mia",
                              "Joseph", "Charlotte", "Christopher", "Amelia", "Joshua", "Harper",
                              "Ryan", "Evelyn", "Nicholas", "Abigail", "Tyler", "Elizabeth"]
                
                last_names = ["Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia",
                             "Miller", "Davis", "Rodriguez", "Martinez", "Hernandez", "Lopez",
                             "Gonzalez", "Wilson", "Anderson", "Thomas", "Taylor", "Moore",
                             "Jackson", "Martin", "Lee", "Perez", "Thompson", "White",
                             "Harris", "Sanchez", "Clark", "Ramirez", "Lewis", "Robinson"]
                
                companies = ["Tech Corp", "Global Inc", "Solutions Ltd", "Industries Co",
                            "Enterprises LLC", "Systems Group", "Services Partners",
                            "Holdings International", "Ventures LLC", "Dynamics Corp"]
                
                cities = ["Colombo", "Kandy", "Galle", "Negombo", "Kurunegala",
                         "Anuradhapura", "Jaffna", "Matara", "Trincomalee", "Batticaloa"]

                customers = []
                for i in range(30):
                    # Alternate between admin and viewer for created_by
                    creator = admin_user if i % 2 == 0 else viewer_user
                    
                    first_name = first_names[i % len(first_names)]
                    last_name = last_names[i % len(last_names)]
                    name = f"{first_name} {last_name}"
                    
                    customer = SfCustomer.objects.create(
                        name=name,
                        phone=f"+947{random.randint(1000000, 9999999)}",
                        email=f"{first_name.lower()}.{last_name.lower()}{i}@example.com",
                        company=random.choice(companies),
                        address=f"{random.randint(1, 999)} Main Street, {random.choice(cities)}",
                        notes=f"Customer #{i+1} - Created by {creator.username}",
                        created_by=creator,
                    )
                    customers.append(customer)
                    
            self.stdout.write(f"  Total customers: {SfCustomer.objects.count()}")

            # ── Step 4: Create 50 Sales ───────────────────────────────────────
            self.stdout.write("\nStep 4: Creating 50 sales...")
            
            # Check if sales already exist
            if SfSale.objects.count() >= 50:
                self.stdout.write("  Sales already exist. Skipping sales creation.")
            else:
                # Get or create sale statuses
                status_names = ["Pending", "In Progress", "Completed", "On Hold", "Cancelled"]
                statuses = []
                for idx, status_name in enumerate(status_names):
                    status, _ = SfStatus.objects.get_or_create(
                        name=status_name,
                        defaults={"color": random.choice(["#28a745", "#007bff", "#ffc107", "#dc3545", "#6c757d"]),
                                  "order_index": idx,
                                  "is_system": False}
                    )
                    statuses.append(status)

                product_types = ["Software License", "Consulting Service", "Hardware", 
                               "Support Package", "Training Program", "Custom Development",
                               "Integration Service", "Maintenance Contract", "Cloud Subscription",
                               "Security Audit"]
                
                for i in range(50):
                    # Alternate between admin and viewer for created_by and assigned_to
                    creator = admin_user if i % 2 == 0 else viewer_user
                    assignee = viewer_user if i % 2 == 0 else admin_user
                    
                    customer = random.choice(customers)
                    product = random.choice(product_types)
                    unit_price = round(random.uniform(500, 5000), 2)
                    quantity = random.randint(1, 10)
                    discount = round(random.uniform(0, 20), 2)
                    
                    # Calculate total amount
                    subtotal = unit_price * quantity
                    if discount > 0:
                        discount_amount = subtotal * (discount / 100)
                        total_amount = subtotal - discount_amount
                    else:
                        total_amount = subtotal
                    
                    sale = SfSale.objects.create(
                        sale_ref=f"SAL-{2024001 + i}",
                        name=f"{product} - Order #{i+1}",
                        description=f"Sale for {customer.name} - {product}",
                        total_amount=round(total_amount, 2),
                        status=random.choice(statuses),
                        customer=customer,
                        assigned_to=assignee,
                        created_by=creator,
                        item_type=product,
                        unit_price=unit_price,
                        quantity=quantity,
                        discount=discount,
                        discount_type="percent",
                    )
                    
            self.stdout.write(f"  Total sales: {SfSale.objects.count()}")

            # ── Step 5: Create 100 Social Leads ───────────────────────────────
            self.stdout.write("\nStep 5: Creating 100 social leads...")
            
            # Check if leads already exist
            if SocialLeadsLead.objects.count() >= 100:
                self.stdout.write("  Social leads already exist. Skipping lead creation.")
            else:
                sources = [choice[0] for choice in SocialLeadsLead.SOURCE_CHOICES]
                lead_statuses = [choice[0] for choice in SocialLeadsLead.STATUS_CHOICES]
                
                for i in range(100):
                    # Alternate between admin and viewer for created_by and assigned_to
                    creator = admin_user if i % 2 == 0 else viewer_user
                    assignee = viewer_user if i % 2 == 0 else admin_user
                    
                    follow_up_date = None
                    if random.random() > 0.3:
                        follow_up_date = timezone.now().date() + timedelta(days=random.randint(1, 30))
                    
                    lead = SocialLeadsLead.objects.create(
                        mobile=f"+947{random.randint(1000000, 9999999)}",
                        source=random.choice(sources),
                        description=f"Lead from social media campaign #{i+1}",
                        notes=f"Initial contact made via {random.choice(sources)}. Interested in our services.",
                        status=random.choice(lead_statuses),
                        follow_up_date=follow_up_date,
                        created_by=creator,
                        assigned_to=assignee,
                    )
                    
            self.stdout.write(f"  Total social leads: {SocialLeadsLead.objects.count()}")

            # ── Step 6: Create 12 Inventory Categories ────────────────────────
            self.stdout.write("\nStep 6: Creating 12 inventory categories...")
            
            # Check if categories already exist
            if InvCategory.objects.count() >= 12:
                self.stdout.write("  Categories already exist. Skipping category creation.")
                categories = list(InvCategory.objects.all()[:12])
            else:
                category_data = [
                    ("Furniture", "FRN", "Office furniture and fixtures"),
                    ("Electronics", "ELC", "Electronic devices and equipment"),
                    ("Stationery", "STA", "Office stationery and supplies"),
                    ("IT Equipment", "ITE", "Computers, laptops, and IT accessories"),
                    ("Office Supplies", "OFS", "General office supplies"),
                    ("Storage", "STO", "Storage solutions and organizers"),
                    ("Lighting", "LGT", "Lighting fixtures and bulbs"),
                    ("Safety", "SAF", "Safety equipment and supplies"),
                    ("Cleaning", "CLN", "Cleaning supplies and equipment"),
                    ("Kitchen", "KIT", "Kitchen appliances and supplies"),
                    ("Networking", "NET", "Network equipment and cables"),
                    ("Printing", "PRT", "Printers and printing supplies"),
                ]
                
                categories = []
                for name, prefix, description in category_data:
                    category = InvCategory.objects.create(
                        name=name,
                        prefix=prefix,
                        description=description,
                        created_by=random.choice([admin_user, viewer_user]),
                    )
                    categories.append(category)
                    
            self.stdout.write(f"  Total categories: {InvCategory.objects.count()}")

            # ── Step 7: Create 500 Inventory Items ────────────────────────────
            self.stdout.write("\nStep 7: Creating 500 inventory items...")
            
            # Check if items already exist
            if InvItem.objects.count() >= 500:
                self.stdout.write("  Inventory items already exist. Skipping item creation.")
            else:
                item_types = ["fixed", "portable", "consumable"]
                conditions = ["good", "fair", "poor", "damaged"]
                item_statuses = ["available", "checked_out", "maintenance"]
                
                locations = ["Main Office", "Storage Room A", "Storage Room B", 
                            "Conference Room", "IT Room", "Reception", "Warehouse"]
                
                item_name_templates = {
                    "Furniture": ["Office Chair", "Desk", "Filing Cabinet", "Bookshelf", "Conference Table"],
                    "Electronics": ["Monitor", "Keyboard", "Mouse", "Webcam", "Headphones"],
                    "Stationery": ["Pen Set", "Notebook", "Stapler", "Paper Clips", "Sticky Notes"],
                    "IT Equipment": ["Laptop", "Desktop PC", "Server", "UPS", "External HDD"],
                    "Office Supplies": ["Printer Paper", "Envelopes", "Folders", "Binders", "Labels"],
                    "Storage": ["Shelving Unit", "Storage Box", "Locker", "Cart", "Rack"],
                    "Lighting": ["Desk Lamp", "Ceiling Light", "LED Panel", "Floor Lamp", "Spotlight"],
                    "Safety": ["Fire Extinguisher", "First Aid Kit", "Safety Vest", "Hard Hat", "Emergency Light"],
                    "Cleaning": ["Vacuum Cleaner", "Mop", "Cleaning Solution", "Trash Bin", "Paper Towels"],
                    "Kitchen": ["Microwave", "Coffee Maker", "Refrigerator", "Water Dispenser", "Toaster"],
                    "Networking": ["Router", "Switch", "Ethernet Cable", "Patch Panel", "Access Point"],
                    "Printing": ["Laser Printer", "Inkjet Printer", "Toner Cartridge", "Ink Cartridge", "Print Server"],
                }
                
                for i in range(500):
                    # Alternate between admin and viewer for created_by
                    creator = admin_user if i % 2 == 0 else viewer_user
                    
                    category = categories[i % len(categories)]
                    item_type = random.choice(item_types)
                    
                    # Get appropriate name templates for this category
                    templates = item_name_templates.get(category.name, ["Generic Item"])
                    base_name = random.choice(templates)
                    
                    # Generate unique item_id using the model's method
                    item_id = InvItem.generate_item_id(category.prefix, item_type)
                    
                    # For consumables, vary quantity more
                    if item_type == "consumable":
                        quantity = random.randint(10, 500)
                        min_quantity = random.randint(5, 50)
                        unit = random.choice(["pcs", "boxes", "packs", "rolls"])
                    else:
                        quantity = random.randint(1, 5)
                        min_quantity = 0
                        unit = "pcs"
                    
                    condition = random.choice(conditions) if item_type != "consumable" else "good"
                    status = random.choice(item_statuses) if item_type != "consumable" else "available"
                    
                    purchase_date = None
                    purchase_price = None
                    if random.random() > 0.2:
                        days_ago = random.randint(1, 730)
                        purchase_date = timezone.now().date() - timedelta(days=days_ago)
                        purchase_price = round(random.uniform(10, 5000), 2)
                    
                    item = InvItem.objects.create(
                        item_id=item_id,
                        name=f"{base_name} #{i+1}",
                        category=category,
                        item_type=item_type,
                        description=f"{base_name} in {category.name} category",
                        quantity=quantity,
                        min_quantity=min_quantity,
                        unit=unit,
                        location=random.choice(locations),
                        condition=condition,
                        status=status,
                        purchase_date=purchase_date,
                        purchase_price=purchase_price,
                        notes=f"Inventory item #{i+1} - Created by {creator.username}",
                        created_by=creator,
                    )
                    
            self.stdout.write(f"  Total inventory items: {InvItem.objects.count()}")

            # ── Summary ───────────────────────────────────────────────────────
            self.stdout.write("\n" + "=" * 50)
            self.stdout.write(self.style.SUCCESS("Database population complete!"))
            self.stdout.write("=" * 50)
            self.stdout.write(f"\nSummary:")
            self.stdout.write(f"  Users:       2 (admin_user, viewer_user)")
            self.stdout.write(f"  Customers:   {SfCustomer.objects.count()}")
            self.stdout.write(f"  Sales:       {SfSale.objects.count()}")
            self.stdout.write(f"  Leads:       {SocialLeadsLead.objects.count()}")
            self.stdout.write(f"  Categories:  {InvCategory.objects.count()}")
            self.stdout.write(f"  Items:       {InvItem.objects.count()}")
            self.stdout.write("\nLogin credentials:")
            self.stdout.write(f"  Admin:   admin_user / Admin@1234")
            self.stdout.write(f"  Viewer:  viewer_user / Viewer@1234")
