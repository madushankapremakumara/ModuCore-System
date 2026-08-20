"""
modules/inter_com/migrations/0001_initial.py
Initial migration — creates all Inter-Com tables.
"""
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        # ── IcMessageType ──────────────────────────────────────────────────────
        migrations.CreateModel(
            name="IcMessageType",
            fields=[
                ("id",          models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name",        models.CharField(max_length=50, unique=True)),
                ("description", models.TextField(blank=True, default="")),
            ],
            options={"ordering": ["id"]},
        ),

        # ── IcChannel ─────────────────────────────────────────────────────────
        migrations.CreateModel(
            name="IcChannel",
            fields=[
                ("id",           models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name",         models.CharField(max_length=200)),
                ("slug",         models.SlugField(max_length=200, unique=True)),
                ("description",  models.TextField(blank=True, default="")),
                ("channel_type", models.CharField(
                    max_length=20,
                    choices=[("public", "Public"), ("private", "Private"), ("restricted", "Restricted")],
                    default="public",
                )),
                ("created_at",   models.DateTimeField(auto_now_add=True)),
                ("updated_at",   models.DateTimeField(auto_now=True)),
                ("created_by",   models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                    related_name="ic_created_channels", to=settings.AUTH_USER_MODEL,
                )),
            ],
            options={"ordering": ["-updated_at"]},
        ),

        # ── IcChannelMember ───────────────────────────────────────────────────
        migrations.CreateModel(
            name="IcChannelMember",
            fields=[
                ("id",        models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("role",      models.CharField(
                    max_length=10,
                    choices=[("owner", "Owner"), ("admin", "Admin"), ("member", "Member")],
                    default="member",
                )),
                ("joined_at", models.DateTimeField(auto_now_add=True)),
                ("channel",   models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="members", to="inter_com.icchannel",
                )),
                ("user",      models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="ic_channel_memberships", to=settings.AUTH_USER_MODEL,
                )),
            ],
            options={"ordering": ["joined_at"]},
        ),
        migrations.AddConstraint(
            model_name="icchannelmember",
            constraint=models.UniqueConstraint(fields=["channel", "user"], name="unique_ic_channel_member"),
        ),

        # ── IcConversation ────────────────────────────────────────────────────
        migrations.CreateModel(
            name="IcConversation",
            fields=[
                ("id",              models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at",      models.DateTimeField(auto_now_add=True)),
                ("last_message_at", models.DateTimeField(blank=True, null=True)),
                ("participant_1",   models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="ic_conversations_as_p1", to=settings.AUTH_USER_MODEL,
                )),
                ("participant_2",   models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="ic_conversations_as_p2", to=settings.AUTH_USER_MODEL,
                )),
            ],
            options={"ordering": ["-last_message_at"]},
        ),
        migrations.AddConstraint(
            model_name="icconversation",
            constraint=models.UniqueConstraint(fields=["participant_1", "participant_2"], name="unique_ic_conversation"),
        ),

        # ── IcMessage ─────────────────────────────────────────────────────────
        migrations.CreateModel(
            name="IcMessage",
            fields=[
                ("id",           models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("message_type", models.CharField(
                    max_length=20,
                    choices=[("direct", "Direct"), ("channel", "Channel"), ("announcement", "Announcement")],
                    default="direct",
                )),
                ("content",      models.TextField()),
                ("is_edited",    models.BooleanField(default=False)),
                ("is_deleted",   models.BooleanField(default=False)),
                ("created_at",   models.DateTimeField(auto_now_add=True)),
                ("updated_at",   models.DateTimeField(auto_now=True)),
                ("channel",      models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.CASCADE,
                    related_name="messages", to="inter_com.icchannel",
                )),
                ("conversation", models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.CASCADE,
                    related_name="messages", to="inter_com.icconversation",
                )),
                ("parent",       models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                    related_name="replies", to="inter_com.icmessage",
                )),
                ("sender",       models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="ic_sent_messages", to=settings.AUTH_USER_MODEL,
                )),
            ],
            options={"ordering": ["created_at"]},
        ),

        # ── IcAttachment ──────────────────────────────────────────────────────
        migrations.CreateModel(
            name="IcAttachment",
            fields=[
                ("id",            models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("filename",      models.CharField(max_length=255)),
                ("original_name", models.CharField(max_length=255)),
                ("file_size",     models.PositiveIntegerField(blank=True, null=True)),
                ("mime_type",     models.CharField(blank=True, default="", max_length=100)),
                ("uploaded_at",   models.DateTimeField(auto_now_add=True)),
                ("message",       models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="attachments", to="inter_com.icmessage",
                )),
                ("uploaded_by",   models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                    related_name="ic_attachments", to=settings.AUTH_USER_MODEL,
                )),
            ],
            options={"ordering": ["-uploaded_at"]},
        ),

        # ── IcReadReceipt ─────────────────────────────────────────────────────
        migrations.CreateModel(
            name="IcReadReceipt",
            fields=[
                ("id",      models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("read_at", models.DateTimeField(auto_now_add=True)),
                ("message", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="read_receipts", to="inter_com.icmessage",
                )),
                ("user",    models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="ic_read_receipts", to=settings.AUTH_USER_MODEL,
                )),
            ],
            options={"ordering": ["-read_at"]},
        ),
        migrations.AddConstraint(
            model_name="icreadreceipt",
            constraint=models.UniqueConstraint(fields=["message", "user"], name="unique_ic_read_receipt"),
        ),

        # ── IcUserPreference ──────────────────────────────────────────────────
        migrations.CreateModel(
            name="IcUserPreference",
            fields=[
                ("id",                    models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("email_notifications",   models.BooleanField(default=True)),
                ("desktop_notifications", models.BooleanField(default=True)),
                ("sound_enabled",         models.BooleanField(default=True)),
                ("theme",                 models.CharField(
                    max_length=10,
                    choices=[("light", "Light"), ("dark", "Dark")],
                    default="light",
                )),
                ("updated_at",            models.DateTimeField(auto_now=True)),
                ("user",                  models.OneToOneField(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="ic_preferences", to=settings.AUTH_USER_MODEL,
                )),
            ],
        ),
    ]
