"""
modules/sales_force/models.py
All Sales Force tables converted from the Flask _init_tables() raw SQL.
"""
from django.db import models
from core.models import User


CURRENCY = "LKR"   # Change to "$", "€", etc.


class SfStatus(models.Model):
    name        = models.CharField(max_length=100, unique=True)
    color       = models.CharField(max_length=20, default="#6c757d")
    order_index = models.IntegerField(default=0)
    is_system   = models.BooleanField(default=False)

    class Meta:
        ordering = ["order_index"]

    def __str__(self):
        return self.name


class SfCustomer(models.Model):
    name       = models.CharField(max_length=200)
    phone      = models.CharField(max_length=50, blank=True, default="")
    email      = models.EmailField(blank=True, default="")
    company    = models.CharField(max_length=200, blank=True, default="")
    address    = models.TextField(blank=True, default="")
    notes      = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="sf_customers"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


DISCOUNT_TYPE_CHOICES = [("percent", "Percent"), ("fixed", "Fixed")]


class SfSale(models.Model):
    sale_ref             = models.CharField(max_length=30, unique=True, null=True, blank=True)
    name                 = models.CharField(max_length=300)
    description          = models.TextField(blank=True, default="")
    total_amount         = models.FloatField(default=0)
    status               = models.ForeignKey(
        SfStatus, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="sales"
    )
    customer             = models.ForeignKey(
        SfCustomer, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="sales"
    )
    assigned_to          = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="sf_assigned_sales"
    )
    created_by           = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="sf_created_sales"
    )
    item_type            = models.CharField(max_length=200, blank=True, default="")
    unit_price           = models.FloatField(default=0)
    quantity             = models.FloatField(default=1)
    discount             = models.FloatField(default=0)
    discount_type        = models.CharField(
        max_length=10, choices=DISCOUNT_TYPE_CHOICES, default="percent"
    )
    production_module_no = models.CharField(max_length=100, blank=True, default="")
    production_image     = models.CharField(max_length=255, blank=True, default="")
    created_at           = models.DateTimeField(auto_now_add=True)
    updated_at           = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.sale_ref or self.id} — {self.name}"

    def paid_amount(self):
        return self.payments.aggregate(
            total=models.Sum("amount")
        )["total"] or 0.0

    def balance(self):
        return self.total_amount - self.paid_amount()


PAYMENT_METHOD_CHOICES = [
    ("cash",          "Cash"),
    ("bank_transfer", "Bank Transfer"),
    ("cheque",        "Cheque"),
]


class SfPayment(models.Model):
    sale           = models.ForeignKey(SfSale, on_delete=models.CASCADE, related_name="payments")
    amount         = models.FloatField()
    payment_date   = models.DateField()
    payment_method = models.CharField(
        max_length=20, choices=PAYMENT_METHOD_CHOICES, default="cash"
    )
    bank_account   = models.ForeignKey(
        "SfBankAccount", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="payments"
    )
    cheque_no      = models.CharField(max_length=100, blank=True, default="")
    reference      = models.CharField(max_length=200, blank=True, default="")
    notes          = models.TextField(blank=True, default="")
    recorded_by    = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="sf_payments"
    )
    created_at     = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-payment_date", "-id"]


class SfSaleNote(models.Model):
    sale       = models.ForeignKey(SfSale, on_delete=models.CASCADE, related_name="notes")
    note       = models.TextField()
    created_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="sf_notes"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class SfAdditionalCharge(models.Model):
    sale        = models.ForeignKey(
        SfSale, on_delete=models.CASCADE, related_name="charges"
    )
    description = models.CharField(max_length=300, blank=True, default="")
    unit_price  = models.FloatField(default=0)
    quantity    = models.FloatField(default=1)
    created_at  = models.DateTimeField(auto_now_add=True)

    def amount(self):
        return round(self.unit_price * self.quantity, 2)


INVOICE_STATUS_CHOICES = [
    ("pending",  "Pending"),
    ("approved", "Approved"),
    ("rejected", "Rejected"),
]

INVOICE_TYPE_CHOICES = [
    ("final",    "Final"),
    ("proforma", "Proforma"),
]


class SfInvoice(models.Model):
    sale             = models.ForeignKey(SfSale, on_delete=models.CASCADE, related_name="invoices")
    invoice_no       = models.CharField(max_length=50, null=True, blank=True)
    invoice_type     = models.CharField(
        max_length=10, choices=INVOICE_TYPE_CHOICES, default="final"
    )
    deposit_pct      = models.FloatField(default=50)
    deposit_amount   = models.FloatField(default=0)
    requested_by     = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="sf_requested_invoices"
    )
    requested_at     = models.DateTimeField(auto_now_add=True)
    status           = models.CharField(
        max_length=10, choices=INVOICE_STATUS_CHOICES, default="pending"
    )
    approved_by      = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="sf_approved_invoices"
    )
    approved_at      = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-requested_at"]


class SfNotification(models.Model):
    user       = models.ForeignKey(User, on_delete=models.CASCADE, related_name="sf_notifications")
    message    = models.TextField()
    link       = models.CharField(max_length=300, blank=True, default="")
    is_read    = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class SfBankAccount(models.Model):
    bank_name    = models.CharField(max_length=150)
    account_name = models.CharField(max_length=150, blank=True, default="")
    account_no   = models.CharField(max_length=100, blank=True, default="")
    branch       = models.CharField(max_length=150, blank=True, default="")
    is_active    = models.BooleanField(default=True)
    added_by     = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="sf_bank_accounts"
    )
    created_at   = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["bank_name"]

    def __str__(self):
        return self.bank_name


class SfLeaderboardMember(models.Model):
    user     = models.OneToOneField(User, on_delete=models.CASCADE, related_name="sf_leaderboard")
    added_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="sf_added_to_leaderboard"
    )
    added_at = models.DateTimeField(auto_now_add=True)


class SfInvoiceSettings(models.Model):
    """
    Singleton model for storing invoice template settings.
    Only one record should exist in the database.
    """
    company_name   = models.CharField(max_length=200, blank=True, default="")
    address        = models.TextField(blank=True, default="")
    contact_number = models.CharField(max_length=50, blank=True, default="")
    email          = models.EmailField(blank=True, default="")
    whatsapp_number = models.CharField(max_length=50, blank=True, default="")
    website_url    = models.URLField(blank=True, default="")
    logo           = models.ImageField(upload_to="invoice_logos/", blank=True, null=True)
    updated_at     = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Invoice Settings"
        verbose_name_plural = "Invoice Settings"

    def __str__(self):
        return f"Invoice Settings - {self.company_name or 'Not configured'}"

    @classmethod
    def get_settings(cls):
        """Get the singleton settings instance, creating one if it doesn't exist."""
        instance, _ = cls.objects.get_or_create(id=1)
        return instance
