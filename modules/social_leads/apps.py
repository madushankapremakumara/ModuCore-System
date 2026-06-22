from django.apps import AppConfig


class SocialLeadsConfig(AppConfig):
    name = "modules.social_leads"
    label = "social_leads"
    default_auto_field = "django.db.models.BigAutoField"

    MODULE_META = {
        "slug": "social_leads",
        "name": "Social Leads",
        "description": "Manage and track leads from Meta Ads, Instagram, TikTok, and other social media campaigns.",
        "version": "1.0.0",
        "icon": "users",
        "menu_order": 50,
    }
