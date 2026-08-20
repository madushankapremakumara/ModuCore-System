"""
modules/social_leads/models.py
Django ORM models for the Social Leads module.
Converted from Flask raw SQL queries to Django models.
Tables are prefixed: social_leads_*
"""
from django.db import models
from core.models import User


class SocialLeadsLead(models.Model):
    """
    Lead model tracking social media leads.
    Maps to social_leads_leads table.
    """
    SOURCE_CHOICES = [
        ('meta_ads', 'Meta Ads'),
        ('instagram', 'Instagram'),
        ('tiktok', 'TikTok'),
        ('google', 'Google Ads'),
        ('whatsapp', 'WhatsApp'),
        ('referral', 'Referral'),
        ('other', 'Other'),
    ]

    STATUS_CHOICES = [
        ('new', 'New'),
        ('contacted', 'Contacted'),
        ('interested', 'Interested'),
        ('follow_up', 'Follow Up'),
        ('converted', 'Converted'),
        ('lost', 'Lost'),
    ]

    # Core lead info
    mobile = models.TextField()
    source = models.CharField(max_length=50, default='other', choices=SOURCE_CHOICES)
    description = models.TextField(blank=True, default='')
    notes = models.TextField(blank=True, default='')
    status = models.CharField(max_length=20, default='new', choices=STATUS_CHOICES)
    follow_up_date = models.DateField(null=True, blank=True)

    # Ownership
    created_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='sl_created_leads'
    )
    assigned_to = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='sl_assigned_leads'
    )
    updated_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='sl_updated_leads'
    )

    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'social_leads_leads'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['assigned_to']),
            models.Index(fields=['status']),
            models.Index(fields=['source']),
            models.Index(fields=['follow_up_date']),
            models.Index(fields=['created_at']),
        ]

    def __str__(self):
        return f"Lead #{self.id} - {self.mobile}"


class SocialLeadsNote(models.Model):
    """
    Note model for per-lead threaded notes.
    Maps to social_leads_notes table.
    """
    lead = models.ForeignKey(
        SocialLeadsLead, on_delete=models.CASCADE,
        related_name='sl_notes'
    )
    user = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='sl_notes'
    )
    text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'social_leads_notes'
        ordering = ['created_at']
        indexes = [
            models.Index(fields=['lead_id']),
        ]

    def __str__(self):
        return f"Note on Lead #{self.lead_id} by {self.user.username if self.user else 'Unknown'}"


class SocialLeadsTeam(models.Model):
    """
    Team model for sales executives visible in dashboards.
    Maps to social_leads_team table.
    """
    user = models.OneToOneField(
        User, on_delete=models.CASCADE,
        related_name='sl_team_member',
        primary_key=True
    )
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'social_leads_team'

    def __str__(self):
        return self.user.username
